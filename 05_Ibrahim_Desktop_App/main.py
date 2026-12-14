"""SMART EYE 2.0 — desktop application entry point.

    python main.py
"""

from __future__ import annotations

import logging
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gui import webengine

webengine.prepare()  # must happen before QApplication is created

from config.paths import AppPaths, app_paths, migrate_legacy_config  # noqa: E402
from config.settings import PROJECT_ROOT, load_settings  # noqa: E402
from config.theme import app_font, build_stylesheet, load_fonts  # noqa: E402
from core.app_state import AppState  # noqa: E402
from gui.main_window import MainWindow  # noqa: E402
from hologram.calibration import CalibrationStore  # noqa: E402
from hologram.link import HologramLink  # noqa: E402
from core.instance import ControlServer, InstanceLock, send_command  # noqa: E402
from core.logging_setup import setup_logging  # noqa: E402
from integration.mock_service import MockAnalysisService, ensure_demo_image  # noqa: E402

EXIT_ALREADY_RUNNING = 3


def prepare_data_folders() -> AppPaths:
    """Create the per-user writable folders and copy settings saved by older versions."""
    paths = app_paths().ensure()
    migrate_legacy_config(paths)
    return paths


def create_window(app: QApplication) -> MainWindow:
    """Build the full application (also used by tests and the screenshot tool)."""
    settings = load_settings()
    load_fonts()
    app.setFont(app_font(10))
    app.setStyleSheet(build_stylesheet())
    contract = settings.load_model_contract()
    service = MockAnalysisService(contract)
    if settings.inference_mode.value == "backend" and settings.backend_base_url:
        from integration.backend_service import BackendService

        service = BackendService(contract, settings.backend_base_url)   # real model through the team API
    elif settings.inference_mode.value == "backend":
        logging.getLogger("smart_eye").warning("INFERENCE_MODE=backend but BACKEND_BASE_URL is empty; using MOCK data")
    ensure_demo_image()
    state = AppState(settings, contract, service)
    cfg = app_paths().config  # SMART_EYE_CONFIG_DIR still overrides it
    cfg.mkdir(parents=True, exist_ok=True)
    state.hologram_link = HologramLink(
        state, CalibrationStore(cfg / "hologram_calibration.json"), pairing_path=cfg / "hologram_pairing.json",
        http_port=int(os.getenv("HOLOGRAM_HTTP_PORT", "8765")), ws_port=int(os.getenv("HOLOGRAM_WS_PORT", "8766")),
    )
    return MainWindow(state)


def main() -> int:
    settings = load_settings()
    try:
        paths = prepare_data_folders()
    except OSError as exc:  # data folder not writable: still start, logs fall back to %TEMP%
        paths = app_paths()
        print(f"Warning: cannot create the data folder {paths.root}: {exc}", file=sys.stderr)
    log_file = setup_logging(settings.log_level, paths)
    log = logging.getLogger("smart_eye")
    log.info("SMART EYE 2.0 starting · project=%s · data=%s · log=%s", PROJECT_ROOT, paths.root, log_file)

    lock = InstanceLock(paths)
    try:
        got_lock = lock.acquire()
    except OSError as exc:
        log.warning("Single-instance lock unavailable (%s); continuing without it", exc)
        got_lock = True
    if not got_lock:
        reply = send_command(paths, "activate")
        log.warning("Another SMART EYE 2.0 is already running (%s); not starting a second copy.", reply)
        print("SMART EYE 2.0 is already running. The open window was brought to the front.", file=sys.stderr)
        return EXIT_ALREADY_RUNNING

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("SMART EYE 2.0")
    win = create_window(app)

    def activate() -> None:
        win.showNormal() if win.isMinimized() else win.show()
        win.raise_()
        win.activateWindow()

    def graceful_quit() -> None:
        log.info("Graceful shutdown: stopping speech, closing the tablet link and the hologram server")
        win.close()  # MainWindow.closeEvent -> HologramPage.shutdown()
        app.quit()

    control = ControlServer(paths, activate, graceful_quit)
    control.listen()
    install_signal_handlers(app, graceful_quit)

    win.show()
    code = app.exec()
    control.close()
    dispose_window(win)
    lock.release()
    log.info("SMART EYE 2.0 stopped (exit code %s)", code)
    logging.shutdown()
    return code


def install_signal_handlers(app: QApplication, quit_fn) -> None:  # noqa: ANN001
    """Ctrl+C in a console, or a polite terminate, closes the app the normal way."""
    import signal

    from PySide6.QtCore import QTimer

    def handler(_sig, _frame) -> None:  # noqa: ANN001
        QTimer.singleShot(0, quit_fn)

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            try:
                signal.signal(sig, handler)
            except (ValueError, OSError):
                pass
    # let the Python interpreter run signal handlers while Qt's event loop is busy
    timer = QTimer(app)
    timer.timeout.connect(lambda: None)
    timer.start(500)


def dispose_window(win: MainWindow) -> None:
    """Delete the window (and its web views) while Qt is still alive — avoids WebEngine exit crashes."""
    from PySide6.QtCore import QCoreApplication, QEvent

    win.pages["hologram"].shutdown()
    win.close()
    win.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


if __name__ == "__main__":
    raise SystemExit(main())
