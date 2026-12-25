"""Tests für den Start der NiceGUI-Watchdog-Oberfläche."""

from unittest.mock import MagicMock, patch

from mcp_university.crawler.watcher_gui import run_watchdog_gui


def test_run_watchdog_gui_uses_explicit_root_mode() -> None:
    """Testet den CLI-kompatiblen NiceGUI-Root-Modus."""
    watcher = MagicMock()

    with (
        patch("mcp_university.crawler.watcher_gui.threading.Thread") as thread_class,
        patch("mcp_university.crawler.watcher_gui.app.on_shutdown"),
        patch("mcp_university.crawler.watcher_gui.ui.run") as ui_run,
        patch("mcp_university.crawler.watcher_gui.WatchdogGUI") as gui_class,
    ):
        run_watchdog_gui(watcher, host="127.0.0.1", port=8099, open_browser=False)
        thread_class.return_value.start.assert_called_once_with()
        root = ui_run.call_args.kwargs["root"]
        assert callable(root)
        root()
        gui_class.assert_called_once_with(watcher)
        gui_class.return_value.build.assert_called_once_with()
        assert ui_run.call_args.kwargs["host"] == "127.0.0.1"
        assert ui_run.call_args.kwargs["port"] == 8099
        assert ui_run.call_args.kwargs["show"] is False
