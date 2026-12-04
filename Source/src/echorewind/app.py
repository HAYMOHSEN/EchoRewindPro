"""Application start-up.

Command line (all optional):
  --background   start hidden in the notification area (used by 'Start with Windows')
  --rewind       open the Rewind panel right away
  --selftest     check the installation (runtime, Qt, audio, speech engine) and write a report
  --debug        verbose logging
"""

from __future__ import annotations

import logging
import sys

from . import APP_ID, APP_NAME, __version__

log = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    from .diagnostics import install_exception_hooks, setup_logging

    setup_logging(debug="--debug" in argv)
    if "--selftest" in argv:
        from .selftest import run_selftest
        return run_selftest(argv)

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication, QMessageBox

    from . import i18n
    from .paths import data_dir
    from .settings import Settings
    from .winsys.single_instance import SingleInstance
    from .winsys.winutil import set_app_user_model_id

    set_app_user_model_id("Jotech.EchoRewindPro")
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv[:1])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Jotech")
    app.setQuitOnLastWindowClosed(False)

    command = "rewind" if "--rewind" in argv else ("background" if "--background" in argv else "show")
    instance = SingleInstance()
    if instance.send_to_running(command):
        log.info("Another instance is running; handed over '%s'", command)
        return 0
    instance.listen()

    settings = Settings(data_dir()).load()
    i18n.set_language(settings["ui_language"])
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_rtl() else Qt.LayoutDirection.LeftToRight)

    from .ui import icons, theme
    theme.apply(app, settings["theme"])
    app.setWindowIcon(icons.app_icon())

    from .ui.controller import AppController
    from .ui.main_window import MainWindow
    from .ui.onboarding import Onboarding
    from .ui.overlay import Overlay
    from .ui.rewind_panel import RewindPanel
    from .ui.tray import Tray

    controller = AppController(app, settings)
    quitting = {"done": False}

    def quit_app() -> None:
        if quitting["done"]:
            return
        quitting["done"] = True
        try:
            if controller.main_window is not None:
                settings.set("window_geometry",
                             bytes(controller.main_window.saveGeometry().toBase64()).decode("ascii"))
        except Exception:
            pass
        if controller.tray is not None:
            controller.tray.hide()
        controller.shutdown()
        app.quit()

    def show_window() -> None:
        controller.main_window.show_and_raise()

    def show_tour() -> None:
        Onboarding(controller, controller.main_window).exec()

    errors_shown = {"n": 0}

    def on_error(text: str) -> None:
        if errors_shown["n"] >= 3:
            return
        errors_shown["n"] += 1
        box = QMessageBox(controller.main_window)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(APP_NAME)
        box.setText(i18n.t("err.unexpected"))
        box.setDetailedText(text[-4000:])
        box.exec()

    install_exception_hooks(on_error)

    controller.main_window = MainWindow(controller, quit_app, show_tour)
    controller.main_window.register_session()
    controller.rewind_panel = RewindPanel(controller)
    controller.overlay = Overlay(controller)
    controller.tray = Tray(controller, show_window, quit_app)
    controller.tray.show()

    def on_instance_message(cmd: str) -> None:
        if cmd == "rewind":
            controller.open_rewind()
        elif cmd == "show":
            show_window()

    instance.message.connect(on_instance_message)
    app.aboutToQuit.connect(controller.shutdown)
    controller.start()

    # Problems found while loading data are reported once, gently.
    if controller.store.recovery_note:
        key = "err.db_reset" if controller.store.recovery_note == "reset" else "err.db_restored"
        controller.notice.emit(i18n.t(key), "warn")
    if settings.load_problem == "settings_reset":
        controller.notice.emit(i18n.t("err.settings_reset"), "warn")

    background = command == "background"
    if not background:
        controller.main_window.show()
    if not settings["onboarding_done"] and not background:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(300, show_tour)
    if command == "rewind":
        controller.open_rewind()

    code = app.exec()
    controller.shutdown()
    return code


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
