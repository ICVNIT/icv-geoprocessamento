import sys
import threading
from unittest.mock import Mock

import pytest

from icv_geo.dashboard.desktop import Desktop


def launcher(tmp_path):
    app = Desktop.__new__(Desktop)
    app.root = Mock()
    app.updates = Mock()
    app.directory = tmp_path / "old"
    app.directory.mkdir()
    app.preference = tmp_path / "acervo.json"
    app.server = Mock(url="http://127.0.0.1:12345")
    app.stopping = None
    app.autostart = None
    app.next_directory = None
    app.lock_file = Mock()
    for field in ["status", "path_label", "start_button", "choose_button", "open_button", "stop_button"]:
        setattr(app, field, Mock())
    return app


def test_switch_waits_for_processing_releases_lock_and_restarts(tmp_path, monkeypatch):
    app = launcher(tmp_path)
    new = tmp_path / "new"
    new.mkdir()
    (new / "catalog.sqlite").touch()
    release = threading.Event()
    app.server.stop.side_effect = lambda: release.wait(5)
    old_lock = app.lock_file
    app.start = Mock()
    monkeypatch.setattr("icv_geo.dashboard.desktop.filedialog.askdirectory", lambda **_: str(new))
    app.choose()
    assert app.next_directory == new
    assert app.directory.name == "old"
    app.wait_stop()
    app.start.assert_not_called()
    old_lock.close.assert_not_called()
    release.set()
    app.stopping.join(timeout=2)
    app.wait_stop()
    old_lock.close.assert_called_once()
    assert app.directory == new and app.stopping is None
    app.start.assert_called_once()
    app.root.destroy.assert_not_called()
    app.choose_button.configure.assert_called_with(state="normal", text="Selecionar acervo existente…")


def test_cancel_selection_keeps_current_server(tmp_path, monkeypatch):
    app = launcher(tmp_path)
    old_server = app.server
    app.autostart = "timer"
    monkeypatch.setattr("icv_geo.dashboard.desktop.filedialog.askdirectory", lambda **_: "")
    app.choose()
    assert app.server is old_server and app.stopping is None
    old_server.stop.assert_not_called()
    app.root.after_cancel.assert_called_once_with("timer")


def test_invalid_selection_keeps_current_server(tmp_path, monkeypatch):
    app = launcher(tmp_path)
    old_server = app.server
    monkeypatch.setattr("icv_geo.dashboard.desktop.filedialog.askdirectory", lambda **_: str(tmp_path))
    error = Mock()
    monkeypatch.setattr("icv_geo.dashboard.desktop.messagebox.showerror", error)
    app.choose()
    assert app.server is old_server
    error.assert_called_once()
    old_server.stop.assert_not_called()


@pytest.mark.skipif(sys.platform != "win32", reason="Trava de arquivo Windows")
def test_running_launcher_keeps_switch_enabled(tmp_path, monkeypatch):
    app = launcher(tmp_path)
    app.server = None
    app.lock_file = None
    server = Mock(url="http://127.0.0.1:12345")
    factory = Mock(return_value=server)
    monkeypatch.setattr("icv_geo.dashboard.desktop.LocalServer", factory)
    monkeypatch.setattr("icv_geo.dashboard.desktop.webbrowser.open", lambda _: None)
    app.start()
    app.choose_button.configure.assert_called_with(state="normal", text="Trocar acervo…")
    factory.assert_called_once_with(app.directory, app.updates)
    assert app.server is server
    app.lock_file.close()
