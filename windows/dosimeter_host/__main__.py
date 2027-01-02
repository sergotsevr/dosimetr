"""Точка входа: аргументы командной строки, журнал, запуск API и GUI."""

from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import sys
import threading

from . import __version__
from .api import ApiServer
from .monitor import DEFAULT_BAUDRATE, DosimeterMonitor
from .widget_model import (
    DEFAULT_WIDGET_DANGER_UR_H,
    DEFAULT_WIDGET_WARN_UR_H,
    normalize_api_url,
    validate_thresholds,
)

logger = logging.getLogger("dosimeter_host")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="DosimeterHost",
        description="Показывает показания USB-дозиметра и отдаёт их по локальному HTTP API.",
    )
    parser.add_argument("--serial", metavar="COMx", default=None, help="COM-порт дозиметра; без параметра — автопоиск USB-адаптера")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUDRATE, help=f"скорость порта (по умолчанию {DEFAULT_BAUDRATE})")
    parser.add_argument("--host", default="127.0.0.1", help="адрес HTTP API (по умолчанию 127.0.0.1; 0.0.0.0 — доступ из локальной сети)")
    parser.add_argument("--port", type=int, default=None, help="порт HTTP API; по умолчанию 8765 или следующий свободный до 8775")
    parser.add_argument("--api-only", action="store_true", help="работать без окна (для автозапуска и отладки); остановка — Ctrl+C")
    parser.add_argument("--widget", action="store_true", help="запустить виджет радиационного фона; он читает API уже запущенного DosimeterHost")
    parser.add_argument("--widget-style", choices=("classic", "fallout"), default="classic", help="для --widget: стиль виджета — classic (обычный) или fallout (фосфорный CRT); по умолчанию classic")
    parser.add_argument("--api-url", metavar="URL", default=None, help="для --widget: адрес API, например http://127.0.0.1:8765; по умолчанию автопоиск портов 8765–8775")
    parser.add_argument("--warn-level", type=float, default=DEFAULT_WIDGET_WARN_UR_H, metavar="UR_H", help=f"для --widget: порог повышенного фона в мкР/ч (по умолчанию {DEFAULT_WIDGET_WARN_UR_H:g})")
    parser.add_argument("--danger-level", type=float, default=DEFAULT_WIDGET_DANGER_UR_H, metavar="UR_H", help=f"для --widget: порог высокого фона в мкР/ч (по умолчанию {DEFAULT_WIDGET_DANGER_UR_H:g})")
    parser.add_argument("--log-level", choices=("DEBUG", "INFO", "WARNING", "ERROR"), default="INFO", help="подробность журнала")
    parser.add_argument("--version", action="version", version=f"DosimeterHost {__version__}")
    return parser


def _log_file_path(filename: str = "dosimeter-host.log") -> Path | None:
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
        # Последний вариант: рядом с текущим каталогом. В frozen-сборке
        # tempfile.gettempdir() может вернуть каталог приложения, поэтому
        # переменные окружения проверяются явно и раньше.
        candidates.append(Path.cwd() / "DosimeterHost")
    else:
        state = os.environ.get("XDG_STATE_HOME")
        candidates.append(Path(state) / "dosimeter-host" if state else Path.home() / ".local" / "state" / "dosimeter-host")
        temp = os.environ.get("TMPDIR") or "/tmp"
        candidates.append(Path(temp) / "dosimeter-host")
    for folder in candidates:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / filename
            # Проверяем возможность записи до создания обработчика.
            with path.open("a", encoding="utf-8"):
                pass
            return path
        except OSError:
            continue
    return None


def setup_logging(level: str, filename: str = "dosimeter-host.log") -> Path | None:
    handlers: list[logging.Handler] = []
    log_path = _log_file_path(filename)
    if log_path is not None:
        try:
            handlers.append(
                RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
            )
        except OSError:
            log_path = None
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    if not handlers:
        handlers.append(logging.NullHandler())
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    return log_path


def _bind_api(monitor: DosimeterMonitor, host: str, port: int | None) -> ApiServer:
    if port is not None:
        return ApiServer(monitor, host, port)
    last_error: OSError | None = None
    for candidate in range(8765, 8776):
        try:
            return ApiServer(monitor, host, candidate)
        except OSError as exc:
            last_error = exc
    if last_error is not None:
        raise last_error
    raise OSError("Нет доступного порта для HTTP API")


def _show_fatal(message: str, api_only: bool) -> None:
    if api_only:
        if sys.stderr is not None:
            print(message, file=sys.stderr)
        return
    try:
        from tkinter import messagebox

        messagebox.showerror("Дозиметр — ошибка запуска", message)
    except Exception:
        pass


def _wait_forever() -> None:
    stop = threading.Event()
    previous: dict[int, object] = {}

    def _handle(_signum: int, _frame: object) -> None:
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            previous[sig] = signal.getsignal(sig)
            signal.signal(sig, _handle)
        except (ValueError, OSError):
            pass
    try:
        while not stop.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        for sig, handler in previous.items():
            try:
                signal.signal(sig, handler)  # type: ignore[arg-type]
            except (ValueError, OSError):
                pass


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.widget:
        try:
            validate_thresholds(args.warn_level, args.danger_level)
            if args.api_url is not None:
                normalize_api_url(args.api_url)
        except ValueError as exc:
            parser.error(str(exc))
    if args.widget:
        log_filename = "dosimeter-widget-fallout.log" if args.widget_style == "fallout" else "dosimeter-widget.log"
    else:
        log_filename = "dosimeter-host.log"
    log_path = setup_logging(args.log_level, log_filename)
    logger.info(
        "Запуск DosimeterHost %s (widget=%s, widget_style=%r, serial=%r, host=%s, port=%r, api_only=%s, api_url=%r, warn=%s, danger=%s)",
        __version__,
        args.widget,
        args.widget_style,
        args.serial,
        args.host,
        args.port,
        args.api_only,
        args.api_url,
        args.warn_level,
        args.danger_level,
    )
    logger.info("Журнал: %s", log_path or "файл журнала недоступен")

    if args.widget:
        from .widget import run_widget

        try:
            return run_widget(
                api_url=args.api_url,
                warn=args.warn_level,
                danger=args.danger_level,
                style=args.widget_style,
            )
        finally:
            logger.info("Виджет DosimeterHost завершён")

    monitor = DosimeterMonitor(requested_port=args.serial, baudrate=args.baud)
    try:
        api = _bind_api(monitor, args.host, args.port)
        api.start()
    except OSError as exc:
        logger.exception("Не удалось запустить HTTP API")
        range_text = str(args.port) if args.port is not None else "8765–8775"
        message = (
            f"Не удалось запустить HTTP API на {args.host}:{range_text}: {exc}.\n\n"
            "Освободите порт или укажите другой через --port (например, --port 9000)."
        )
        if log_path is not None:
            message += f"\n\nЖурнал: {log_path}"
        _show_fatal(message, args.api_only)
        return 2

    if args.api_only and sys.stdout is not None:
        try:
            print(f"Dosimeter API: {api.base_url}", flush=True)
        except OSError:
            pass

    monitor.start()
    try:
        if args.api_only:
            _wait_forever()
            return 0
        from .gui import run_gui

        return run_gui(monitor, api)
    finally:
        try:
            monitor.stop()
        except Exception:
            logger.exception("Ошибка остановки монитора")
        try:
            api.stop()
        except Exception:
            logger.exception("Ошибка остановки API")
        logger.info("DosimeterHost завершён")


if __name__ == "__main__":
    raise SystemExit(main())
