from stronghold_stats.ui import app, environment


def test_missing_webview2_explains_instead_of_starting(tmp_path, monkeypatch):
    shown, opened, started = [], [], []
    monkeypatch.setattr(environment, "webview2_version", lambda: "")
    monkeypatch.setattr(environment, "message_box", lambda text, flags=0: shown.append(text) or environment.IDYES)
    monkeypatch.setattr(environment.webbrowser, "open", opened.append)
    monkeypatch.setattr(app, "_run_window", lambda *a: started.append(a))
    app.launch_window(tmp_path / "x.db", tmp_path / "snaps")
    assert not started and "WebView2" in shown[0] and opened == [environment.WEBVIEW2_DOWNLOAD_URL]


def test_window_crash_is_logged_and_shown(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(environment, "webview2_version", lambda: "1.0")
    monkeypatch.setattr(environment, "message_box", lambda text, flags=0: shown.append(text))

    def boom(*a):
        raise RuntimeError("webview exploded")

    monkeypatch.setattr(app, "_run_window", boom)
    app.launch_window(tmp_path / "x.db", tmp_path / "snaps")
    log = (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")
    assert "webview exploded" in log and "app.log" in shown[0]
