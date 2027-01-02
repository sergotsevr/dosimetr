"""Компактный виджет рабочего стола «Радиационный фон».

Окно без рамки, всегда поверх остальных, перетаскивается мышью. Данные берутся
из HTTP API уже запущенного DosimeterHost; COM-порт виджет не открывает.
"""

from __future__ import annotations

from collections import deque
import ctypes
import json
import logging
import math
import os
from pathlib import Path
import queue
import subprocess
import sys
import time
import tkinter as tk
from tkinter import font as tkfont
import webbrowser

from . import __version__
from .widget_model import (
    DEFAULT_WIDGET_DANGER_UR_H,
    DEFAULT_WIDGET_WARN_UR_H,
    WidgetPoller,
    WidgetState,
    WidgetViewModel,
    build_widget_view,
    normalize_api_url,
    validate_thresholds,
)

logger = logging.getLogger(__name__)

WIDGET_TITLE = "Радиационный фон"
WIDGET_MUTEX_NAME = "Local\\DosimeterHost.Widget.1"
WIDGET_STYLE_CLASSIC = "classic"
WIDGET_STYLE_FALLOUT = "fallout"
FALLOUT_MUTEX_NAME = "Local\\DosimeterHost.Widget.Fallout.1"

CHROMA = "#010203"  # ключевой цвет прозрачности за скруглёнными углами
CARD = "#111A2C"
CARD_BORDER = "#2A3B55"
TEXT = "#F4F7FB"
MUTED = "#9AAEC8"
FAINT = "#667C99"
ACCENT = "#FBBF24"
ACCENT_HOVER = "#FCD34D"
HERO = "#FDE68A"
BLUE = "#93C5FD"
WARN = "#FDE68A"

BOTTOM_TONES = {"muted": MUTED, "warn": WARN, "accent": ACCENT}

BASE_W = 352.0
BASE_H = 176.0
MAX_HISTORY = 60


def _rounded_points(x1: float, y1: float, x2: float, y2: float, radius: float) -> list[float]:
    """Точки для сглаженного полигона со скруглёнными углами (Canvas smooth)."""

    r = max(0.0, min(radius, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    if r <= 0:
        return [x1, y1, x2, y1, x2, y2, x1, y2]
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


# ------------------------------------------------------------------ запуск процессов
def _launch_command(*args: str) -> tuple[list[str], Path]:
    if getattr(sys, "frozen", False):
        return [sys.executable, *args], Path(sys.executable).resolve().parent
    project_root = Path(__file__).resolve().parent.parent
    return [sys.executable, str(project_root / "run_dosimeter.py"), *args], project_root


def _popen_detached(command: list[str], cwd: Path) -> subprocess.Popen:
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen(command, cwd=str(cwd), creationflags=flags, close_fds=True)


def launch_widget_process(style: str = WIDGET_STYLE_CLASSIC) -> subprocess.Popen:
    """Запустить виджет отдельным процессом (кнопки в основном окне)."""

    if style not in (WIDGET_STYLE_CLASSIC, WIDGET_STYLE_FALLOUT):
        raise ValueError(f"Неизвестный стиль виджета: {style}")
    extra = [] if style == WIDGET_STYLE_CLASSIC else ["--widget-style", style]
    command, cwd = _launch_command("--widget", *extra)
    return _popen_detached(command, cwd)


def launch_host_process() -> subprocess.Popen:
    """Запустить основное приложение DosimeterHost (кнопка «Запустить» в виджете)."""

    command, cwd = _launch_command()
    return _popen_detached(command, cwd)


# ------------------------------------------------------------------ один экземпляр
def _acquire_single_instance(mutex_name: str = WIDGET_MUTEX_NAME) -> tuple[object | None, object | None, bool]:
    """Не дать запустить два виджета. Возвращает (kernel32, mutex, acquired)."""

    if os.name != "nt":
        return None, None, True
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = ctypes.c_int
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        if not handle:
            return kernel32, None, True
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return kernel32, None, False
        return kernel32, handle, True
    except Exception:
        logger.warning("Не удалось проверить единственный экземпляр виджета", exc_info=True)
        return None, None, True


def _release_single_instance(kernel32: object | None, handle: object | None) -> None:
    if os.name == "nt" and kernel32 is not None and handle is not None:
        try:
            kernel32.CloseHandle(handle)  # type: ignore[attr-defined]
        except Exception:
            logger.debug("Не удалось закрыть mutex виджета", exc_info=True)


# ------------------------------------------------------------------ настройки позиции
def _widget_settings_path(filename: str = "widget.json") -> Path | None:
    candidates: list[Path] = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.append(Path(local) / "DosimeterHost")
        profile = os.environ.get("USERPROFILE")
        if profile:
            candidates.append(Path(profile) / "AppData" / "Local" / "DosimeterHost")
        for variable in ("TEMP", "TMP"):
            value = os.environ.get(variable)
            if value:
                candidates.append(Path(value) / "DosimeterHost")
        candidates.append(Path.cwd() / "DosimeterHost")
    else:
        config = os.environ.get("XDG_CONFIG_HOME")
        candidates.append(Path(config) / "dosimeter-host" if config else Path.home() / ".config" / "dosimeter-host")
    for folder in candidates:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / filename
            # Проверяем запись заранее: иначе позиция не сохранится, а ошибка
            # проявится только при перетаскивании.
            with path.open("a", encoding="utf-8"):
                pass
            return path
        except OSError:
            continue
    return None


class DesktopWidget:
    """Окно виджета на базе Canvas: скруглённая карточка, без рамки Windows."""

    BASE_W = 352.0
    BASE_H = 176.0
    WINDOW_TITLE = WIDGET_TITLE
    FALLBACK_BG = CARD
    SETTINGS_FILENAME = "widget.json"
    STYLE = WIDGET_STYLE_CLASSIC

    def __init__(
        self,
        root: tk.Tk,
        *,
        api_url: str | None = None,
        warn: float = DEFAULT_WIDGET_WARN_UR_H,
        danger: float = DEFAULT_WIDGET_DANGER_UR_H,
    ) -> None:
        self.root = root
        self._warn, self._danger = validate_thresholds(warn, danger)
        self._explicit_url = normalize_api_url(api_url) if api_url else None
        self._launch_allowed = self._explicit_url is None
        self._scale = max(0.75, min(2.5, float(self.root.winfo_fpixels("1i")) / 96.0))
        self._width = int(round(self.BASE_W * self._scale))
        self._height = int(round(self.BASE_H * self._scale))

        self._settings_path = _widget_settings_path(self.SETTINGS_FILENAME)
        self._settings = self._load_settings()
        self._topmost = bool(self._settings.get("topmost", True))

        self._state = WidgetState(False, None, None, None, time.monotonic(), None)
        self._history: deque[float] = deque(maxlen=MAX_HISTORY)
        self._last_history_key: tuple[str, str, int | None] | None = None
        self._drag_offset: tuple[int, int] | None = None
        self._hover_kind: str | None = None
        self._after_id: str | None = None
        self._closing = False
        self._shutdown_done = False
        self._launch_cooldown_until = 0.0
        self._poller = WidgetPoller(api_url=self._explicit_url, warn=self._warn, danger=self._danger)

        self._setup_window()
        self._build_canvas()
        self._build_menu()
        self.root.protocol("WM_DELETE_WINDOW", self._request_close)
        self.root.report_callback_exception = self._report_tk_exception
        self._poller.start()
        self._after_id = self.root.after(100, self._tick)

    # ------------------------------------------------------------------ окно
    def _setup_window(self) -> None:
        self.root.title(self.WINDOW_TITLE)
        self.root.overrideredirect(True)
        self.root.resizable(False, False)
        self.root.configure(bg=CHROMA)
        self._transparent = True
        try:
            self.root.wm_attributes("-transparentcolor", CHROMA)
        except tk.TclError:
            # На платформах без -transparentcolor углы будут квадратными.
            self._transparent = False
            self.root.configure(bg=self.FALLBACK_BG)
        if self._topmost:
            self.root.attributes("-topmost", True)
        x, y = self._initial_position()
        self.root.geometry(f"{self._width}x{self._height}+{x}+{y}")

    def _initial_position(self) -> tuple[int, int]:
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        saved_x = self._settings.get("x")
        saved_y = self._settings.get("y")
        if isinstance(saved_x, int) and not isinstance(saved_x, bool) and isinstance(saved_y, int) and not isinstance(saved_y, bool):
            x = min(max(0, saved_x), max(0, screen_w - self._width))
            y = min(max(0, saved_y), max(0, screen_h - self._height))
            return x, y
        # По умолчанию — нижний правый угол, с отступом от края и панели задач.
        return max(0, screen_w - self._width - 28), max(0, screen_h - self._height - 72)

    def _load_settings(self) -> dict[str, object]:
        if self._settings_path is None or not self._settings_path.exists():
            return {}
        try:
            raw = self._settings_path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            logger.debug("Не удалось прочитать настройки виджета", exc_info=True)
        return {}

    def _save_settings(self) -> None:
        if self._settings_path is None:
            return
        try:
            x, y = self.root.winfo_x(), self.root.winfo_y()
        except tk.TclError:
            return
        data = {"x": int(x), "y": int(y), "topmost": bool(self._topmost)}
        try:
            self._settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            logger.debug("Не удалось сохранить позицию виджета", exc_info=True)

    # ------------------------------------------------------------------ отрисовка
    def _build_canvas(self) -> None:
        s = self._scale
        w, h = self._width, self._height
        bg = CHROMA if self._transparent else self.FALLBACK_BG
        self.canvas = tk.Canvas(
            self.root, width=w, height=h, bg=bg, highlightthickness=0, bd=0, cursor="arrow"
        )
        self.canvas.pack(fill="both", expand=True)
        c = self.canvas

        # Карточка.
        card_points = _rounded_points(1 * s, 1 * s, w - 1 * s, h - 1 * s, 18 * s)
        c.create_polygon(card_points, smooth=True, splinesteps=32, fill=CARD, outline="", tags=("card",))
        c.create_polygon(
            card_points, smooth=True, splinesteps=32, fill="", outline=CARD_BORDER,
            width=max(1, round(s)), tags=("card",)
        )

        # Значок радиации (три лопасти + центральная точка).
        icon_x, icon_y, radius = 30 * s, 27 * s, 11 * s
        for start in (60, 180, 300):
            c.create_arc(
                icon_x - radius, icon_y - radius, icon_x + radius, icon_y + radius,
                start=start, extent=60, style="pieslice", fill=ACCENT, outline="", tags=("icon",)
            )
        inner = radius * 0.43
        c.create_oval(
            icon_x - inner, icon_y - inner, icon_x + inner, icon_y + inner,
            fill=CARD, outline="", tags=("icon",)
        )
        hub = radius * 0.23
        c.create_oval(icon_x - hub, icon_y - hub, icon_x + hub, icon_y + hub, fill=ACCENT, outline="", tags=("icon",))

        c.create_text(
            48 * s, 27 * s, text="РАДИАЦИОННЫЙ ФОН", anchor="w",
            font=("Segoe UI", 8, "bold"), fill=MUTED, tags=("title",)
        )

        # Кнопка закрытия: прямоугольная зона попадания цвета карточки + крестик.
        c.create_rectangle(
            w - 38 * s, 16 * s, w - 6 * s, 38 * s, fill=CARD, outline="", tags=("close",)
        )
        self._close_item = c.create_text(
            w - 22 * s, 27 * s, text="×", anchor="center", font=("Segoe UI", 14),
            fill=FAINT, tags=("close",)
        )

        self._value_font = tkfont.Font(self.root, family="Segoe UI", size=38, weight="bold")
        self._value_item = c.create_text(
            18 * s, 105 * s, text="—", anchor="sw", font=self._value_font,
            fill=HERO, tags=("value",)
        )
        self._unit_item = c.create_text(
            0, 103 * s, text="мкР/ч", anchor="sw", font=("Segoe UI", 11),
            fill=MUTED, tags=("unit",)
        )

        # Строка уровня фона.
        self._pill_bg = c.create_polygon(
            _rounded_points(18 * s, 118 * s, 90 * s, 144 * s, 13 * s), smooth=True, splinesteps=16,
            fill="#1C2940", outline="", tags=("pill",)
        )
        self._pill_text = c.create_text(
            30 * s, 131 * s, text="", anchor="w", font=("Segoe UI", 8, "bold"),
            fill=MUTED, tags=("pill_text",)
        )
        self._updated_item = c.create_text(
            w - 18 * s, 131 * s, text="", anchor="e", font=("Segoe UI", 9),
            fill=FAINT, tags=("updated",)
        )

        self._bottom_item = c.create_text(
            18 * s, 160 * s, text="", anchor="w", font=("Segoe UI", 9),
            fill=MUTED, tags=("bottom",)
        )
        self._launch_hit = c.create_rectangle(
            w - 112 * s, 146 * s, w - 6 * s, 172 * s, fill=CARD, outline="", tags=("launch",)
        )
        self._launch_item = c.create_text(
            w - 18 * s, 160 * s, text="Запустить →", anchor="e", font=("Segoe UI", 9, "bold"),
            fill=ACCENT, tags=("launch",)
        )

        # События мыши.
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_motion)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Button-3>", self._show_context_menu)
        c.tag_bind("close", "<Button-1>", self._request_close)
        c.tag_bind("close", "<Enter>", lambda _e: self._set_hover("close", True))
        c.tag_bind("close", "<Leave>", lambda _e: self._set_hover("close", False))
        c.tag_bind("launch", "<Button-1>", self._on_launch_click)
        c.tag_bind("launch", "<Enter>", lambda _e: self._set_hover("launch", True))
        c.tag_bind("launch", "<Leave>", lambda _e: self._set_hover("launch", False))

    def _build_menu(self) -> None:
        self._topmost_var = tk.BooleanVar(self.root, value=self._topmost)
        self._menu = tk.Menu(
            self.root, tearoff=0, bg=CARD, fg=TEXT, activebackground="#243653", activeforeground=TEXT,
            bd=0, relief="flat"
        )
        self._menu.add_checkbutton(label="Поверх всех окон", variable=self._topmost_var, command=self._toggle_topmost)
        self._menu.add_command(label="Открыть API в браузере", command=self._open_api)
        self._menu.add_separator()
        self._menu.add_command(label="Закрыть виджет", command=self._request_close)

    # ------------------------------------------------------------------ данные
    def _consume_state(self, state: WidgetState) -> None:
        reading = state.reading
        if not state.api_available or reading is None or not reading.sensor_online:
            self._history.clear()
            self._last_history_key = None
            return
        key = (reading.source, reading.received_at, reading.sequence)
        if key != self._last_history_key:
            self._history.append(reading.dose_rate_dynamic_ur_h)
            self._last_history_key = key

    def _tick(self) -> None:
        self._after_id = None
        if self._closing:
            return
        try:
            while True:
                try:
                    state = self._poller.queue.get_nowait()
                except queue.Empty:
                    break
                self._state = state
                self._consume_state(state)
            self._render()
        except Exception:
            logger.exception("Ошибка обновления виджета")
        if not self._closing:
            self._after_id = self.root.after(200, self._tick)

    def _render(self) -> None:
        if self._closing:
            return
        s = self._scale
        now = time.monotonic()
        vm = build_widget_view(
            self._state, now_monotonic=now, warn=self._warn, danger=self._danger, allow_launch=self._launch_allowed
        )
        c = self.canvas
        c.itemconfigure(self._value_item, text=vm.value_text, fill=MUTED if vm.value_dim else HERO)
        length = len(vm.value_text)
        font_size = 38 if length <= 4 else 30 if length <= 6 else 24
        if int(self._value_font.cget("size")) != font_size:
            self._value_font.configure(size=font_size)
        self._place_value()

        c.itemconfigure(self._pill_text, text=vm.pill_text, fill=vm.pill_fg)
        c.itemconfigure(self._pill_bg, fill=vm.pill_bg)
        self._layout_pill()
        c.itemconfigure(self._updated_item, text=vm.updated_text)
        c.itemconfigure(self._bottom_item, text=vm.bottom_text, fill=BOTTOM_TONES.get(vm.bottom_tone, MUTED))

        show_launch = vm.launch_visible and self._launch_allowed
        if show_launch:
            cooling = now < self._launch_cooldown_until
            c.itemconfigure(
                self._launch_item, text="Запуск…" if cooling else "Запустить →",
                fill=MUTED if cooling else (ACCENT_HOVER if self._hover_kind == "launch" else ACCENT),
                state="normal"
            )
            c.itemconfigure(self._launch_hit, state="normal")
        else:
            c.itemconfigure(self._launch_item, state="hidden")
            c.itemconfigure(self._launch_hit, state="hidden")

        self._draw_sparkline(vm.has_live_reading and not vm.value_dim, s)

    def _place_value(self) -> None:
        bbox = self.canvas.bbox(self._value_item)
        if bbox:
            self.canvas.coords(self._unit_item, bbox[2] + 9 * self._scale, 103 * self._scale)

    def _layout_pill(self) -> None:
        s = self._scale
        w = self._width
        self.canvas.coords(self._pill_text, 30 * s, 131 * s)
        bbox = self.canvas.bbox(self._pill_text)
        if not bbox:
            return
        x1 = 18 * s
        x2 = min(w - 14 * s, max(x1 + 68 * s, bbox[2] + 12 * s))
        self.canvas.coords(self._pill_bg, _rounded_points(x1, 118 * s, x2, 144 * s, 13 * s))

    def _draw_sparkline(self, show: bool, s: float) -> None:
        c = self.canvas
        c.delete("spark")
        if not show or not self._history:
            return
        w = self._width
        x1, x2 = w - 112 * s, w - 18 * s
        # Если крупное значение с единицей заходит на область графика — прячем график.
        unit_bbox = c.bbox(self._unit_item)
        if unit_bbox and unit_bbox[2] > x1 - 6 * s:
            return
        y1, y2 = 50 * s, 91 * s
        values = list(self._history)
        if len(values) == 1:
            c.create_oval(
                x2 - 2.6 * s, (y1 + y2) / 2 - 2.6 * s, x2 + 2.6 * s, (y1 + y2) / 2 + 2.6 * s,
                fill=BLUE, outline="", tags=("spark",)
            )
            return
        vmin, vmax = min(values), max(values)
        pad = (y2 - y1) * 0.16
        span = vmax - vmin
        points: list[float] = []
        count = len(values)
        for i, value in enumerate(values):
            x = x1 + (x2 - x1) * i / (count - 1)
            if span <= 1e-9:
                y = (y1 + y2) / 2
            else:
                y = (y2 - pad) - (value - vmin) / span * ((y2 - y1) - 2 * pad)
            points.extend((x, y))
        c.create_line(
            *points, fill=BLUE, width=max(1.5, 1.6 * s), smooth=False,
            capstyle="round", joinstyle="round", tags=("spark",)
        )
        c.create_oval(
            points[-2] - 2.4 * s, points[-1] - 2.4 * s, points[-2] + 2.4 * s, points[-1] + 2.4 * s,
            fill=BLUE, outline="", tags=("spark",)
        )

    # ------------------------------------------------------------------ события
    def _tags_at(self, event: tk.Event) -> set[str]:
        try:
            current = self.canvas.find_withtag("current")
            if current:
                return set(self.canvas.gettags(current[0]))
        except (tk.TclError, IndexError):
            pass
        return set()

    def _set_hover(self, kind: str, active: bool) -> None:
        if self._closing:
            return
        self._hover_kind = kind if active else (None if self._hover_kind == kind else self._hover_kind)
        if kind == "close":
            self.canvas.itemconfigure(self._close_item, fill=TEXT if active else FAINT)
        elif kind == "launch" and self.canvas.itemcget(self._launch_item, "state") != "hidden":
            if time.monotonic() >= self._launch_cooldown_until:
                self.canvas.itemconfigure(self._launch_item, fill=ACCENT_HOVER if active else ACCENT)
        if self._drag_offset is None:
            self.canvas.configure(cursor="hand2" if active else "arrow")

    def _on_press(self, event: tk.Event) -> None:
        if self._closing:
            return
        if self._tags_at(event) & {"close", "launch"}:
            return
        self._drag_offset = (int(event.x_root) - self.root.winfo_x(), int(event.y_root) - self.root.winfo_y())
        self.canvas.configure(cursor="fleur")

    def _on_motion(self, event: tk.Event) -> None:
        if self._closing or self._drag_offset is None:
            return
        x = int(event.x_root) - self._drag_offset[0]
        y = int(event.y_root) - self._drag_offset[1]
        screen_w, screen_h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = max(0, min(x, max(0, screen_w - self._width)))
        y = max(0, min(y, max(0, screen_h - self._height)))
        self.root.geometry(f"+{x}+{y}")

    def _on_release(self, _event: tk.Event) -> None:
        if self._drag_offset is not None:
            self._drag_offset = None
            self.canvas.configure(cursor="arrow")
            self._save_settings()

    def _toggle_topmost(self) -> None:
        self._topmost = bool(self._topmost_var.get())
        try:
            self.root.attributes("-topmost", self._topmost)
        except tk.TclError:
            logger.debug("Не удалось изменить режим поверх окон", exc_info=True)
        self._save_settings()

    def _show_context_menu(self, event: tk.Event) -> None:
        if self._closing:
            return
        try:
            self._menu.entryconfigure(
                "Открыть API в браузере", state="normal" if self._state.api_available and self._state.api_base else "disabled"
            )
        except tk.TclError:
            pass
        try:
            self._menu.tk_popup(int(event.x_root), int(event.y_root))
        finally:
            try:
                self._menu.grab_release()
            except tk.TclError:
                pass

    def _open_api(self) -> None:
        base = self._state.api_base
        if not base:
            return
        try:
            webbrowser.open(base.rstrip("/") + "/api/v1/readings")
        except Exception:
            logger.warning("Не удалось открыть браузер", exc_info=True)

    def _on_launch_click(self, _event: tk.Event | None = None) -> str:
        if not self._launch_allowed or self._closing:
            return "break"
        now = time.monotonic()
        if now < self._launch_cooldown_until:
            return "break"
        self._launch_cooldown_until = now + 4.0
        try:
            launch_host_process()
            logger.info("Из виджета запущен DosimeterHost")
        except Exception:
            logger.exception("Не удалось запустить DosimeterHost из виджета")
            self._launch_cooldown_until = 0.0
        try:
            self._render()
        except tk.TclError:
            pass
        return "break"

    # ------------------------------------------------------------------ завершение
    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._closing = True
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._save_settings()
        self._poller.stop()

    def _request_close(self, _event: tk.Event | None = None) -> str:
        if self._closing:
            return "break"
        self.shutdown()
        try:
            self.root.after(1, self.root.destroy)
        except tk.TclError:
            pass
        return "break"

    def _report_tk_exception(self, exc_type: type[BaseException], value: BaseException, tb: object) -> None:
        logger.error("Необработанная ошибка интерфейса виджета", exc_info=(exc_type, value, tb))  # type: ignore[arg-type]


# ------------------------------------------------------------------ Fallout / Pip-Boy-стиль
FALLOUT_SCREEN = "#030A05"
FALLOUT_BEZEL = "#06130B"
FALLOUT_EDGE = "#2C7F49"
FALLOUT_EDGE_DIM = "#154426"

FALLOUT_PALETTES: dict[str, dict[str, str]] = {
    "green": {
        "bright": "#7DFF9F",
        "dim": "#42B86A",
        "glow": "#175B31",
        "scan": "#092112",
        "unlit": "#15351F",
    },
    "amber": {
        "bright": "#FFD36A",
        "dim": "#C18F35",
        "glow": "#5C3E10",
        "scan": "#211808",
        "unlit": "#3A2A0E",
    },
    "red": {
        "bright": "#FF7A7A",
        "dim": "#C14A4A",
        "glow": "#5E1919",
        "scan": "#211010",
        "unlit": "#3A1515",
    },
}


def fallout_palette_for_pill(pill_fg: str) -> dict[str, str]:
    """Выбрать цвет фосфора по семантическому цвету статуса из модели.

    Обычный фон — зелёный фосфор; повышенный/нет связи с датчиком — янтарный;
    высокий фон/нет связи с приложением — красный. Приглушённые состояния
    (пауза, остановка мониторинга) остаются зелёными.
    """

    if pill_fg == "#FCD34D":
        return FALLOUT_PALETTES["amber"]
    if pill_fg == "#FDA4AF":
        return FALLOUT_PALETTES["red"]
    return FALLOUT_PALETTES["green"]


def _chamfer_points(x1: float, y1: float, x2: float, y2: float, cut: float) -> list[float]:
    """Восьмиугольник с косыми углами (рамка старого терминала)."""

    c = max(0.0, min(cut, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
        x1 + c, y1,
        x2 - c, y1,
        x2, y1 + c,
        x2, y2 - c,
        x2 - c, y2,
        x1 + c, y2,
        x1, y2 - c,
        x1, y1 + c,
    ]


class FalloutWidget(DesktopWidget):
    """Второй стиль: монохромный фосфорный CRT-терминал в духе Fallout / Pip-Boy.

    Это оригинальная отрисовка средствами Tk Canvas: без растровых ресурсов,
    логотипов и шрифтов из игры. Используется тот же API, пороги, история и
    управление, что и у обычного виджета.
    """

    BASE_W = 404.0
    BASE_H = 244.0
    WINDOW_TITLE = "Радиационный фон — Fallout"
    FALLBACK_BG = FALLOUT_SCREEN
    SETTINGS_FILENAME = "widget-fallout.json"
    STYLE = WIDGET_STYLE_FALLOUT

    # ------------------------------------------------------------------ сборка CRT
    def _build_canvas(self) -> None:
        s = self._scale
        w, h = self._width, self._height
        bg = CHROMA if self._transparent else FALLOUT_SCREEN
        self._palette = FALLOUT_PALETTES["green"]
        palette = self._palette
        self.canvas = tk.Canvas(
            self.root, width=w, height=h, bg=bg, highlightthickness=0, bd=0, cursor="arrow"
        )
        self.canvas.pack(fill="both", expand=True)
        c = self.canvas

        # Корпус и внутренний экран.
        c.create_polygon(
            _chamfer_points(1 * s, 1 * s, w - 1 * s, h - 1 * s, 16 * s),
            fill=FALLOUT_BEZEL, outline=FALLOUT_EDGE, width=max(1, round(2 * s)), tags=("bezel",)
        )
        c.create_polygon(
            _chamfer_points(10 * s, 10 * s, w - 10 * s, h - 10 * s, 10 * s),
            fill=FALLOUT_SCREEN, outline=FALLOUT_EDGE_DIM, width=max(1, round(1.5 * s)), tags=("screen",)
        )

        # Скан-линии. В зонах кнопок закрытия/запуска оставляем чистый фон,
        # чтобы прямоугольные зоны попадания не «вырезали» полосы.
        spacing = max(2, int(round(3 * s)))
        left, right = int(round(18 * s)), w - int(round(18 * s))
        top, bottom = int(round(14 * s)), h - int(round(14 * s))
        for y in range(top, bottom, spacing):
            x_end = right
            if y < int(round(44 * s)):
                x_end = min(x_end, w - int(round(42 * s)))
            if int(round(136 * s)) <= y <= int(round(162 * s)):
                x_end = min(x_end, w - int(round(128 * s)))
            if x_end > left + 4:
                c.create_line(left, y, x_end, y, fill=palette["scan"], width=1, tags=("scanline",))

        # Значок радиации.
        icon_x, icon_y, radius = 28 * s, 29 * s, 10.5 * s
        for start in (60, 180, 300):
            c.create_arc(
                icon_x - radius, icon_y - radius, icon_x + radius, icon_y + radius,
                start=start, extent=60, style="pieslice", fill=palette["bright"], outline="",
                tags=("icon", "bright_fill")
            )
        inner = radius * 0.43
        c.create_oval(
            icon_x - inner, icon_y - inner, icon_x + inner, icon_y + inner,
            fill=FALLOUT_SCREEN, outline="", tags=("icon",)
        )
        hub = radius * 0.23
        c.create_oval(
            icon_x - hub, icon_y - hub, icon_x + hub, icon_y + hub,
            fill=palette["bright"], outline="", tags=("icon", "bright_fill")
        )
        c.create_text(
            46 * s, 29 * s, text="РАДИАЦИОННЫЙ ФОН", anchor="w",
            font=("Consolas", 9, "bold"), fill=palette["dim"], tags=("dim_text",)
        )
        c.create_text(
            w - 44 * s, 29 * s, text="RAD", anchor="e",
            font=("Consolas", 8, "bold"), fill=palette["dim"], tags=("dim_text",)
        )
        self._close_hit = c.create_rectangle(
            w - 38 * s, 13 * s, w - 6 * s, 40 * s, fill=FALLOUT_SCREEN, outline="", tags=("close",)
        )
        self._close_item = c.create_text(
            w - 22 * s, 28 * s, text="×", anchor="center", font=("Consolas", 14, "bold"),
            fill=palette["dim"], tags=("close",)
        )
        c.create_line(
            18 * s, 47 * s, w - 18 * s, 47 * s, fill=palette["dim"],
            width=max(1, round(s)), tags=("dim_text",)
        )

        # Крупное значение с «свечением» (тёмная копия со сдвигом).
        self._value_font = tkfont.Font(self.root, family="Consolas", size=48, weight="bold")
        self._value_glow_item = c.create_text(
            24 * s, 113 * s, text="—", anchor="sw", font=self._value_font,
            fill=palette["glow"], tags=("glow_text",)
        )
        self._value_item = c.create_text(
            22 * s, 111 * s, text="—", anchor="sw", font=self._value_font,
            fill=palette["bright"], tags=("value", "bright_fill")
        )
        self._unit_item = c.create_text(
            0, 109 * s, text="мкР/ч", anchor="sw", font=("Consolas", 12, "bold"),
            fill=palette["bright"], tags=("unit", "bright_fill")
        )

        # Сегментная шкала «УРОВЕНЬ».
        panel_left = w - 160 * s
        c.create_text(
            panel_left, 60 * s, text="УРОВЕНЬ", anchor="nw",
            font=("Consolas", 8, "bold"), fill=palette["dim"], tags=("dim_text",)
        )
        self._gauge_segments: list[int] = []
        seg_w, gap, seg_count = 7.5 * s, 2 * s, 14
        for i in range(seg_count):
            x1 = panel_left + i * (seg_w + gap)
            self._gauge_segments.append(
                c.create_rectangle(
                    x1, 82 * s, x1 + seg_w, 98 * s,
                    fill=palette["unlit"], outline=FALLOUT_EDGE_DIM, width=max(1, round(s)), tags=("gauge",)
                )
            )
        c.create_text(
            panel_left, 104 * s, text="0", anchor="nw",
            font=("Consolas", 7), fill=palette["dim"], tags=("dim_text",)
        )
        self._gauge_max_item = c.create_text(
            w - 22 * s, 104 * s, text=f"{self._danger:g}", anchor="ne",
            font=("Consolas", 7), fill=palette["dim"], tags=("dim_text",)
        )

        # Статус, подпись и ссылка запуска.
        self._status_item = c.create_text(
            22 * s, 130 * s, text="", anchor="w", font=("Consolas", 10, "bold"),
            fill=palette["bright"], tags=("status",)
        )
        self._updated_item = c.create_text(
            w - 22 * s, 130 * s, text="", anchor="e", font=("Consolas", 8),
            fill=palette["dim"], tags=("updated", "dim_text")
        )
        self._bottom_item = c.create_text(
            22 * s, 151 * s, text="", anchor="w", font=("Consolas", 9),
            fill=palette["dim"], tags=("bottom",)
        )
        self._launch_hit = c.create_rectangle(
            w - 124 * s, 137 * s, w - 6 * s, 161 * s, fill=FALLOUT_SCREEN, outline="", tags=("launch",)
        )
        self._launch_item = c.create_text(
            w - 22 * s, 151 * s, text="ЗАПУСТИТЬ >", anchor="e", font=("Consolas", 9, "bold"),
            fill=palette["bright"], tags=("launch",)
        )
        c.create_line(
            18 * s, 166 * s, w - 18 * s, 166 * s, fill=palette["dim"],
            width=max(1, round(s)), tags=("dim_text",)
        )

        # Осциллограмма и нижняя строка терминала.
        c.create_text(
            22 * s, 186 * s, text="ТРЕНД", anchor="w",
            font=("Consolas", 7, "bold"), fill=palette["dim"], tags=("dim_text",)
        )
        c.create_line(
            78 * s, 208 * s, w - 22 * s, 208 * s, fill=FALLOUT_EDGE_DIM,
            width=max(1, round(s)), tags=("trend_axis",)
        )
        c.create_text(
            22 * s, 224 * s, text="КАНАЛ: HTTP API // ЛОКАЛЬНО", anchor="w",
            font=("Consolas", 7), fill=palette["dim"], tags=("dim_text",)
        )
        c.create_text(
            w - 22 * s, 224 * s, text=f"v{__version__}", anchor="e",
            font=("Consolas", 7), fill=palette["dim"], tags=("dim_text",)
        )

        # Общие события мыши.
        c.bind("<ButtonPress-1>", self._on_press)
        c.bind("<B1-Motion>", self._on_motion)
        c.bind("<ButtonRelease-1>", self._on_release)
        c.bind("<Button-3>", self._show_context_menu)
        c.tag_bind("close", "<Button-1>", self._request_close)
        c.tag_bind("close", "<Enter>", lambda _e: self._set_hover("close", True))
        c.tag_bind("close", "<Leave>", lambda _e: self._set_hover("close", False))
        c.tag_bind("launch", "<Button-1>", self._on_launch_click)
        c.tag_bind("launch", "<Enter>", lambda _e: self._set_hover("launch", True))
        c.tag_bind("launch", "<Leave>", lambda _e: self._set_hover("launch", False))

    # ------------------------------------------------------------------ обновление CRT
    def _render(self) -> None:
        if self._closing:
            return
        s = self._scale
        now = time.monotonic()
        vm = build_widget_view(
            self._state, now_monotonic=now, warn=self._warn, danger=self._danger, allow_launch=self._launch_allowed
        )
        palette = fallout_palette_for_pill(vm.pill_fg)
        self._palette = palette
        c = self.canvas

        # Цвет фосфора для всех элементов, которые меняют оттенок уровнем.
        c.itemconfigure("bright_fill", fill=palette["bright"])
        c.itemconfigure("dim_text", fill=palette["dim"])
        c.itemconfigure("glow_text", fill=palette["glow"])
        c.itemconfigure("scanline", fill=palette["scan"])

        c.itemconfigure(self._value_item, text=vm.value_text, fill=palette["bright"] if not vm.value_dim else palette["dim"])
        c.itemconfigure(self._value_glow_item, text=vm.value_text, fill=palette["glow"] if not vm.value_dim else FALLOUT_SCREEN)
        length = len(vm.value_text)
        font_size = 48 if length <= 4 else 38 if length <= 6 else 30
        if int(self._value_font.cget("size")) != font_size:
            self._value_font.configure(size=font_size)
        self._place_value()
        c.itemconfigure(self._unit_item, fill=palette["bright"] if not vm.value_dim else palette["dim"])

        # Сегментная шкала: 14 делений от 0 до порога высокого фона.
        filled = 0
        reading = self._state.reading
        if self._state.api_available and reading is not None and self._danger > 0:
            ratio = max(0.0, min(1.0, reading.dose_rate_dynamic_ur_h / self._danger))
            # Округляем вверх: любое ненулевое показание должно зажигать хотя бы
            # одно деление, иначе типичный фон 3–15 мкР/ч выглядит как ноль.
            filled = int(math.ceil(ratio * len(self._gauge_segments))) if reading.dose_rate_dynamic_ur_h > 0 else 0
        for index, segment in enumerate(self._gauge_segments):
            c.itemconfigure(segment, fill=palette["bright"] if index < filled else palette["unlit"])
        c.itemconfigure(self._gauge_max_item, text=f"{self._danger:g}")

        c.itemconfigure(self._status_item, text="> " + vm.pill_text, fill=palette["bright"])
        c.itemconfigure(self._updated_item, text=vm.updated_text)
        bottom_fill = FALLOUT_PALETTES["amber"]["bright"] if vm.bottom_tone == "warn" else palette["dim"]
        c.itemconfigure(self._bottom_item, text=vm.bottom_text, fill=bottom_fill)
        c.itemconfigure(self._close_item, fill=palette["bright"] if self._hover_kind == "close" else palette["dim"])

        show_launch = vm.launch_visible and self._launch_allowed
        if show_launch:
            cooling = now < self._launch_cooldown_until
            launch_fill = palette["dim"] if cooling else ("#F4FFE8" if self._hover_kind == "launch" else palette["bright"])
            c.itemconfigure(
                self._launch_item, text="ЗАПУСК…" if cooling else "ЗАПУСТИТЬ >", fill=launch_fill, state="normal"
            )
            c.itemconfigure(self._launch_hit, state="normal")
        else:
            c.itemconfigure(self._launch_item, state="hidden")
            c.itemconfigure(self._launch_hit, state="hidden")

        self._draw_trend(vm.has_live_reading and not vm.value_dim, s, palette)

    def _place_value(self) -> None:
        bbox = self.canvas.bbox(self._value_item)
        if bbox:
            self.canvas.coords(self._unit_item, bbox[2] + 8 * self._scale, 109 * self._scale)

    def _draw_trend(self, show: bool, s: float, palette: dict[str, str]) -> None:
        c = self.canvas
        c.delete("spark")
        if not show or not self._history:
            return
        x1, x2 = 78 * s, self._width - 22 * s
        y1, y2 = 171 * s, 207 * s
        values = list(self._history)
        if len(values) == 1:
            y = (y1 + y2) / 2
            c.create_oval(x2 - 2.5 * s, y - 2.5 * s, x2 + 2.5 * s, y + 2.5 * s, fill=palette["bright"], outline="", tags=("spark",))
            return
        vmin, vmax = min(values), max(values)
        span = vmax - vmin
        pad = (y2 - y1) * 0.14
        points: list[float] = []
        count = len(values)
        for i, value in enumerate(values):
            x = x1 + (x2 - x1) * i / (count - 1)
            if span <= 1e-9:
                y = (y1 + y2) / 2
            else:
                y = (y2 - pad) - (value - vmin) / span * ((y2 - y1) - 2 * pad)
            points.extend((x, y))
        c.create_line(
            *points, fill=palette["bright"], width=max(1.5, 1.7 * s), smooth=False,
            capstyle="round", joinstyle="round", tags=("spark",)
        )
        c.create_oval(
            points[-2] - 2.4 * s, points[-1] - 2.4 * s, points[-2] + 2.4 * s, points[-1] + 2.4 * s,
            fill=palette["bright"], outline="", tags=("spark",)
        )

    def _set_hover(self, kind: str, active: bool) -> None:
        if self._closing:
            return
        self._hover_kind = kind if active else (None if self._hover_kind == kind else self._hover_kind)
        if kind == "close":
            self.canvas.itemconfigure(
                self._close_item, fill=self._palette["bright"] if active else self._palette["dim"]
            )
        if self._drag_offset is None:
            self.canvas.configure(cursor="hand2" if active else "arrow")


WIDGET_STYLE_CLASSES: dict[str, type[DesktopWidget]] = {
    WIDGET_STYLE_CLASSIC: DesktopWidget,
    WIDGET_STYLE_FALLOUT: FalloutWidget,
}
WIDGET_STYLE_MUTEXES: dict[str, str] = {
    WIDGET_STYLE_CLASSIC: WIDGET_MUTEX_NAME,
    WIDGET_STYLE_FALLOUT: FALLOUT_MUTEX_NAME,
}
WIDGET_STYLE_LABELS: dict[str, str] = {
    WIDGET_STYLE_CLASSIC: "классический",
    WIDGET_STYLE_FALLOUT: "Fallout / Pip-Boy CRT",
}


def run_widget(
    *,
    api_url: str | None = None,
    warn: float = DEFAULT_WIDGET_WARN_UR_H,
    danger: float = DEFAULT_WIDGET_DANGER_UR_H,
    style: str = WIDGET_STYLE_CLASSIC,
) -> int:
    """Точка входа режима ``DosimeterHost.exe --widget [--widget-style ...]``."""

    if style not in WIDGET_STYLE_CLASSES:
        raise ValueError(f"Неизвестный стиль виджета: {style}")
    explicit_url = normalize_api_url(api_url) if api_url else None
    validate_thresholds(warn, danger)

    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DosimeterHost.Widget." + style)
        except Exception:
            pass

    kernel32, mutex, first = _acquire_single_instance(WIDGET_STYLE_MUTEXES[style])
    if not first:
        logger.info("Виджет стиля %s уже запущен; повторный экземпляр не создаётся", style)
        return 0

    root: tk.Tk | None = None
    widget: DesktopWidget | None = None
    try:
        root = tk.Tk()
        widget = WIDGET_STYLE_CLASSES[style](root, api_url=explicit_url, warn=warn, danger=danger)
        logger.info(
            "Виджет запущен (style=%s, api_url=%r, warn=%s, danger=%s, version=%s)",
            style, explicit_url, warn, danger, __version__
        )
        root.mainloop()
        return 0
    finally:
        if widget is not None:
            widget.shutdown()
        if root is not None:
            try:
                root.destroy()
            except tk.TclError:
                pass
        _release_single_instance(kernel32, mutex)
