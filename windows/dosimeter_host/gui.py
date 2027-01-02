"""Окно Windows-приложения: показания дозиметра, подключение и адрес API."""

from __future__ import annotations

import ctypes
import logging
import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser

from . import __version__
from .api import ApiServer
from .monitor import DosimeterMonitor, Snapshot
from .ports import PortInfo, list_serial_ports
from .presentation import ViewModel, build_view_model

logger = logging.getLogger(__name__)

# ---- палитра ---------------------------------------------------------------
BG = "#0A1020"
PANEL = "#111A2C"
PANEL_ALT = "#18243A"
PANEL_HOVER = "#243653"
BORDER = "#22324A"
TEXT = "#F4F7FB"
MUTED = "#9AAEC8"
FAINT = "#667C99"
ACCENT = "#FBBF24"
ACCENT_HOVER = "#FCD34D"
ACCENT_TEXT = "#131B2B"
GOOD = "#34D399"
WARN = "#FCD34D"
BAD = "#FDA4AF"
BLUE = "#93C5FD"
HERO_VALUE = "#FDE68A"

AUTO_LABEL = "Автопоиск"

BADGE_COLORS: dict[str, tuple[str, str]] = {
    "ok": ("#123B2E", "#6EE7B7"),
    "busy": ("#3B2F0B", "#FCD34D"),
    "warn": ("#3F2E0D", "#FBBF24"),
    "error": ("#401C25", "#FDA4AF"),
    "muted": ("#1C2940", "#A8B8CE"),
}

ALERT_COLORS: dict[str, str] = {
    "none": MUTED,
    "ok": "#86EFAC",
    "info": MUTED,
    "warn": "#FDE68A",
    "error": "#FDA4AF",
}


def _resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base.joinpath(*parts)


class DosimeterApp:
    def __init__(self, root: tk.Tk, monitor: DosimeterMonitor, api: ApiServer) -> None:
        self.root = root
        self._monitor = monitor
        self._api = api
        self._after_id: str | None = None
        self._closing = False
        self._copy_after: str | None = None
        self._ports: list[PortInfo] = []
        self._selected_port: str | None = monitor.requested_port
        self._toggle_style: tuple[str, str, str, str] | None = None

        self._setup_window()
        self._setup_style()
        self._build()
        self._refresh_ports(initial=True)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.report_callback_exception = self._report_tk_exception
        self._after_id = self.root.after(60, self._tick)

    # ------------------------------------------------------------------ окно
    def _setup_window(self) -> None:
        self.root.title("Дозиметр — USB-монитор")
        self.root.configure(bg=BG)
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = min(1000, max(840, screen_w - 80))
        height = min(740, max(640, screen_h - 120))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2 - 10)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(840, 640)
        icon_path = _resource_path("assets", "dosimeter.ico")
        if icon_path.exists():
            try:
                self.root.iconbitmap(default=str(icon_path))
            except tk.TclError:
                logger.debug("Не удалось установить иконку окна", exc_info=True)

    def _setup_style(self) -> None:
        self.root.option_add("*TCombobox*Listbox.background", PANEL_ALT)
        self.root.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#31456A")
        self.root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
        self.root.option_add("*TCombobox*Listbox.font", "{Segoe UI} 10")
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            logger.debug("Тема clam недоступна", exc_info=True)
        style.configure(
            "Dosimeter.TCombobox",
            fieldbackground=PANEL_ALT,
            background=PANEL_ALT,
            foreground=TEXT,
            arrowcolor=MUTED,
            bordercolor=BORDER,
            lightcolor=BORDER,
            darkcolor=BORDER,
            padding=7,
            relief="flat",
            font=("Segoe UI", 10),
        )
        style.map(
            "Dosimeter.TCombobox",
            fieldbackground=[("readonly", PANEL_ALT)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", PANEL_ALT)],
            selectforeground=[("readonly", TEXT)],
            background=[("active", PANEL_HOVER)],
            arrowcolor=[("active", TEXT)],
        )

    def _card(self, parent: tk.Misc) -> tk.Frame:
        return tk.Frame(
            parent,
            bg=PANEL,
            bd=0,
            highlightthickness=1,
            highlightbackground=BORDER,
            highlightcolor=BORDER,
        )

    def _button(
        self,
        parent: tk.Misc,
        text: str,
        command: object,
        *,
        primary: bool = False,
        compact: bool = False,
    ) -> tk.Button:
        bg = ACCENT if primary else PANEL_ALT
        fg = ACCENT_TEXT if primary else TEXT
        active_bg = ACCENT_HOVER if primary else PANEL_HOVER
        return tk.Button(
            parent,
            text=text,
            command=command,  # type: ignore[arg-type]
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            highlightthickness=0,
            font=("Segoe UI", 9 if compact else 10, "bold"),
            padx=10 if compact else 16,
            pady=6 if compact else 9,
            cursor="hand2",
            takefocus=False,
        )

    # ------------------------------------------------------------------ сборка UI
    def _build(self) -> None:
        outer = tk.Frame(self.root, bg=BG)
        outer.pack(fill="both", expand=True, padx=24, pady=20)

        # Заголовок и индикатор состояния.
        header = tk.Frame(outer, bg=BG)
        header.pack(fill="x")
        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left", anchor="w")
        tk.Label(titles, text="Дозиметр", font=("Segoe UI", 24, "bold"), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(
            titles,
            text=f"RadSens · USB-монитор · v{__version__}",
            font=("Segoe UI", 10),
            fg=MUTED,
            bg=BG,
        ).pack(anchor="w", pady=(1, 0))
        self.badge = tk.Label(
            header,
            text="●  НЕ ПОДКЛЮЧЕНО",
            font=("Segoe UI", 8, "bold"),
            fg=BAD,
            bg="#401C25",
            padx=12,
            pady=6,
        )
        self.badge.pack(side="right", anchor="center")
        self.fallout_btn = self._button(header, "Fallout", lambda: self._launch_widget("fallout"), compact=True)
        self.fallout_btn.pack(side="right", anchor="center", padx=(0, 10))
        self.widget_btn = self._button(header, "Виджет фона", lambda: self._launch_widget("classic"), compact=True)
        self.widget_btn.pack(side="right", anchor="center", padx=(0, 8))

        # Панель подключения.
        conn = self._card(outer)
        conn.pack(fill="x", pady=(14, 0))
        conn_inner = tk.Frame(conn, bg=PANEL)
        conn_inner.pack(fill="x", padx=18, pady=10)
        conn_inner.grid_columnconfigure(0, weight=1)
        left = tk.Frame(conn_inner, bg=PANEL)
        left.grid(row=0, column=0, sticky="w")
        tk.Label(
            left,
            text="ПОДКЛЮЧЕНИЕ ПО USB",
            font=("Segoe UI", 8, "bold"),
            fg=MUTED,
            bg=PANEL,
        ).pack(anchor="w")
        port_row = tk.Frame(left, bg=PANEL)
        port_row.pack(anchor="w", pady=(5, 0))
        self.port_combo = ttk.Combobox(
            port_row,
            width=12,
            state="readonly",
            style="Dosimeter.TCombobox",
            exportselection=False,
        )
        self.port_combo.pack(side="left")
        self.port_combo.bind("<<ComboboxSelected>>", self._on_port_selected)
        self.port_desc = tk.Label(
            port_row,
            text="",
            font=("Segoe UI", 9),
            fg=FAINT,
            bg=PANEL,
            width=26,
            anchor="w",
        )
        self.port_desc.pack(side="left", padx=(10, 0))
        self.refresh_btn = self._button(port_row, "Обновить", self._on_refresh_clicked, compact=True)
        self.refresh_btn.pack(side="left", padx=(8, 0))
        self.toggle_btn = self._button(conn_inner, "Отключиться", self._on_toggle_clicked)
        self.toggle_btn.grid(row=0, column=1, sticky="e", padx=(14, 0))

        # Главная карточка с динамической мощностью дозы.
        hero = self._card(outer)
        hero.pack(fill="both", expand=True, pady=(14, 0))
        hero_body = tk.Frame(hero, bg=PANEL)
        hero_body.pack(fill="both", expand=True)
        tk.Frame(hero_body, bg=ACCENT, width=3).pack(side="left", fill="y")
        hero_content = tk.Frame(hero_body, bg=PANEL)
        hero_content.pack(side="left", fill="both", expand=True, padx=22, pady=15)

        hero_top = tk.Frame(hero_content, bg=PANEL)
        hero_top.pack(fill="x")
        tk.Label(
            hero_top,
            text="МОЩНОСТЬ ДОЗЫ · ДИНАМИЧЕСКАЯ",
            font=("Segoe UI", 8, "bold"),
            fg=MUTED,
            bg=PANEL,
        ).pack(side="left")
        self.source_label = tk.Label(hero_top, text="", font=("Segoe UI", 9), fg=FAINT, bg=PANEL)
        self.source_label.pack(side="right")

        value_row = tk.Frame(hero_content, bg=PANEL)
        value_row.pack(anchor="w", pady=(2, 2))
        self.main_value = tk.Label(
            value_row,
            text="—",
            font=("Segoe UI", 60, "bold"),
            fg=FAINT,
            bg=PANEL,
            padx=0,
            pady=0,
        )
        self.main_value.pack(side="left", anchor="s")
        tk.Label(value_row, text="мкР/ч", font=("Segoe UI", 16), fg=MUTED, bg=PANEL).pack(
            side="left", anchor="s", padx=(12, 0), pady=(0, 17)
        )

        hero_bottom = tk.Frame(hero_content, bg=PANEL)
        hero_bottom.pack(fill="x", pady=(2, 0))
        self.alert_label = tk.Label(
            hero_bottom,
            text="",
            font=("Segoe UI", 10),
            fg=MUTED,
            bg=PANEL,
            anchor="w",
            justify="left",
            wraplength=600,
        )
        self.alert_label.pack(side="left", fill="x", expand=True)
        self.updated_label = tk.Label(hero_bottom, text="", font=("Segoe UI", 9), fg=FAINT, bg=PANEL)
        self.updated_label.pack(side="right", anchor="ne", padx=(12, 0))
        hero_bottom.bind("<Configure>", self._on_hero_bottom_configure)

        # Три дополнительные карточки.
        metrics = tk.Frame(outer, bg=BG)
        metrics.pack(fill="x", pady=(14, 0))
        for column in range(3):
            metrics.grid_columnconfigure(column, weight=1, uniform="metrics")
        self.metric_values: list[tk.Label] = []
        self.metric_captions: list[tk.Label] = []
        for i, title in enumerate(("СТАТИЧЕСКАЯ ДОЗА", "ИМПУЛЬСЫ", "СКОРОСТЬ СЧЁТА")):
            card = self._card(metrics)
            card.grid(
                row=0,
                column=i,
                sticky="ew",
                padx=(0 if i == 0 else 6, 0 if i == 2 else 6),
            )
            inner = tk.Frame(card, bg=PANEL)
            inner.pack(fill="both", expand=True, padx=18, pady=11)
            tk.Label(inner, text=title, font=("Segoe UI", 8, "bold"), fg=MUTED, bg=PANEL).pack(anchor="w")
            value = tk.Label(inner, text="—", font=("Segoe UI", 20, "bold"), fg=TEXT, bg=PANEL)
            value.pack(anchor="w", pady=(3, 0))
            caption = tk.Label(inner, text="", font=("Segoe UI", 9), fg=FAINT, bg=PANEL)
            caption.pack(anchor="w", pady=(2, 0))
            self.metric_values.append(value)
            self.metric_captions.append(caption)

        # Карточка HTTP API.
        api_card = self._card(outer)
        api_card.pack(fill="x", pady=(14, 0))
        api_inner = tk.Frame(api_card, bg=PANEL)
        api_inner.pack(fill="x", padx=18, pady=11)
        api_buttons = tk.Frame(api_inner, bg=PANEL)
        api_buttons.pack(side="right", anchor="center", padx=(14, 0))
        open_btn = self._button(api_buttons, "Открыть", self._open_api, compact=True)
        open_btn.pack(side="left", padx=(8, 0))
        copy_btn = self._button(api_buttons, "Копировать URL", self._copy_url, compact=True)
        copy_btn.pack(side="left")

        api_left = tk.Frame(api_inner, bg=PANEL)
        api_left.pack(side="left", fill="x", expand=True)
        api_head = tk.Frame(api_left, bg=PANEL)
        api_head.pack(anchor="w")
        tk.Label(api_head, text="HTTP API", font=("Segoe UI", 8, "bold"), fg=MUTED, bg=PANEL).pack(side="left")
        tk.Label(api_head, text="●  РАБОТАЕТ", font=("Segoe UI", 8, "bold"), fg=GOOD, bg=PANEL).pack(
            side="left", padx=(10, 0)
        )
        is_local = self._api.host in ("127.0.0.1", "localhost")
        scope = "только чтение · локально" if is_local else "только чтение · доступен в сети"
        tk.Label(api_head, text=scope, font=("Segoe UI", 8), fg=FAINT, bg=PANEL).pack(
            side="left", padx=(8, 0)
        )
        self.api_url_label = tk.Label(
            api_left,
            text=self._api.readings_url,
            font=("Consolas", 11),
            fg=BLUE,
            bg=PANEL,
            anchor="w",
        )
        self.api_url_label.pack(anchor="w", pady=(4, 0))
        self.api_endpoints_text = "GET /api/v1/readings  ·  GET /api/v1/health"
        self.api_endpoints_label = tk.Label(
            api_left,
            text=self.api_endpoints_text,
            font=("Segoe UI", 8),
            fg=FAINT,
            bg=PANEL,
            anchor="w",
        )
        self.api_endpoints_label.pack(anchor="w", pady=(3, 0))

    # ------------------------------------------------------------------ порты и кнопки
    def _refresh_ports(self, initial: bool = False) -> None:
        if initial and self._selected_port is None:
            self._selected_port = self._monitor.requested_port
        try:
            ports = list_serial_ports()
        except Exception as exc:
            logger.warning("Не удалось получить список COM-портов: %s", exc)
            ports = []
        self._ports = ports
        labels = [AUTO_LABEL] + [p.device for p in ports]
        if self._selected_port is not None and self._selected_port not in labels:
            labels.append(self._selected_port)
        self.port_combo.configure(values=labels)
        self.port_combo.set(self._selected_port or AUTO_LABEL)
        self._update_port_description()

    def _update_port_description(self) -> None:
        if self._selected_port is None:
            description = "автопоиск USB-адаптера"
            color = FAINT
        else:
            match = next((p for p in self._ports if p.device.casefold() == self._selected_port.casefold()), None)
            if match is None:
                description = "порт не найден"
                color = BAD
            else:
                description = match.description or "последовательный порт"
                color = FAINT
        self.port_desc.configure(text=description, fg=color)

    def _on_refresh_clicked(self) -> None:
        self._refresh_ports()

    def _on_port_selected(self, _event: object | None = None) -> None:
        value = self.port_combo.get()
        self._selected_port = None if value == AUTO_LABEL else value
        self._update_port_description()
        if self._monitor.enabled:
            self._monitor.connect(self._selected_port)

    def _on_toggle_clicked(self) -> None:
        if self._monitor.enabled:
            self._monitor.disconnect()
        else:
            self._monitor.connect(self._selected_port)

    def _copy_url(self) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self._api.readings_url)
            self.root.update_idletasks()
        except tk.TclError:
            logger.warning("Не удалось скопировать URL в буфер обмена", exc_info=True)
            return
        self.api_endpoints_label.configure(text="URL скопирован в буфер обмена", fg=GOOD)
        if self._copy_after is not None:
            try:
                self.root.after_cancel(self._copy_after)
            except tk.TclError:
                pass
        self._copy_after = self.root.after(1600, self._restore_api_hint)

    def _restore_api_hint(self) -> None:
        self._copy_after = None
        if not self._closing:
            self.api_endpoints_label.configure(text=self.api_endpoints_text, fg=FAINT)

    def _open_api(self) -> None:
        try:
            webbrowser.open(self._api.readings_url)
        except Exception:
            logger.warning("Не удалось открыть браузер", exc_info=True)

    def _launch_widget(self, style: str = "classic") -> None:
        """Открыть компактный виджет фона, который читает API этого приложения."""

        try:
            from .widget import launch_widget_process

            launch_widget_process(style)
            logger.info("Запущен виджет радиационного фона (стиль %s)", style)
        except Exception as exc:
            logger.exception("Не удалось запустить виджет")
            messagebox.showerror("Дозиметр", f"Не удалось запустить виджет:\n{exc}")

    # ------------------------------------------------------------------ обновление
    def _on_hero_bottom_configure(self, event: tk.Event) -> None:
        wrap = max(240, int(event.width) - 170)
        try:
            current = int(self.alert_label.cget("wraplength"))
        except (tk.TclError, ValueError):
            current = -1
        if current != wrap:
            self.alert_label.configure(wraplength=wrap)

    def _apply_view(self, vm: ViewModel) -> None:
        badge_bg, badge_fg = BADGE_COLORS.get(vm.badge_tone, BADGE_COLORS["muted"])
        self.badge.configure(text=f"●  {vm.badge_text}", bg=badge_bg, fg=badge_fg)
        self.main_value.configure(text=vm.main_value, fg=MUTED if vm.main_dim else HERO_VALUE)
        self.source_label.configure(text=vm.source_text)
        self.alert_label.configure(text=vm.alert_text, fg=ALERT_COLORS.get(vm.alert_tone, MUTED))
        self.updated_label.configure(text=vm.updated_text)
        for value_label, value, caption_label, caption in (
            (self.metric_values[0], vm.static_value, self.metric_captions[0], vm.static_caption),
            (self.metric_values[1], vm.pulses_value, self.metric_captions[1], vm.pulses_caption),
            (self.metric_values[2], vm.cps_value, self.metric_captions[2], vm.cps_caption),
        ):
            value_label.configure(text=value)
            caption_label.configure(text=caption)

    def _apply_controls(self, snapshot: Snapshot) -> None:
        enabled = snapshot.phase != "paused"
        desired = (
            "Отключиться" if enabled else "Подключиться",
            PANEL_ALT if enabled else ACCENT,
            TEXT if enabled else ACCENT_TEXT,
            PANEL_HOVER if enabled else ACCENT_HOVER,
        )
        if desired != self._toggle_style:
            self._toggle_style = desired
            text, bg, fg, active_bg = desired
            self.toggle_btn.configure(text=text, bg=bg, fg=fg, activebackground=active_bg, activeforeground=fg)

    def _tick(self) -> None:
        self._after_id = None
        if self._closing:
            return
        try:
            snapshot = self._monitor.snapshot()
            view_model = build_view_model(snapshot)
            self._apply_view(view_model)
            self._apply_controls(snapshot)
        except Exception:
            logger.exception("Ошибка обновления интерфейса")
        if not self._closing:
            self._after_id = self.root.after(200, self._tick)

    def _report_tk_exception(self, exc_type: type[BaseException], value: BaseException, tb: object) -> None:
        logger.error("Необработанная ошибка интерфейса", exc_info=(exc_type, value, tb))  # type: ignore[arg-type]
        try:
            messagebox.showerror(
                "Дозиметр",
                f"Внутренняя ошибка интерфейса:\n{value}\n\nПодробности записаны в журнал приложения.",
            )
        except Exception:
            pass

    def _on_close(self) -> None:
        if self._closing:
            return
        self._closing = True
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if self._copy_after is not None:
            try:
                self.root.after_cancel(self._copy_after)
            except tk.TclError:
                pass
            self._copy_after = None
        try:
            self.root.withdraw()
        except tk.TclError:
            pass
        try:
            self._monitor.stop()
        except Exception:
            logger.exception("Ошибка остановки монитора")
        try:
            self._api.stop()
        except Exception:
            logger.exception("Ошибка остановки API")
        try:
            self.root.destroy()
        except tk.TclError:
            pass


def run_gui(monitor: DosimeterMonitor, api: ApiServer) -> int:
    if os.name == "nt":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DosimeterHost")
        except Exception:
            pass

    root = tk.Tk()
    app = DosimeterApp(root, monitor, api)
    try:
        root.mainloop()
    finally:
        # Идемпотентная страховка на случай нештатного завершения mainloop.
        try:
            monitor.stop()
        except Exception:
            logger.exception("Ошибка остановки монитора")
        try:
            api.stop()
        except Exception:
            logger.exception("Ошибка остановки API")
        del app
    return 0
