from stronghold_stats.ui import app, environment


def test_missing_webview2_explains_instead_of_starting(tmp_path, monkeypatch):
    shown, opened, started = [], [], []
    monkeypatch.setattr(environment, "claim_single_instance", lambda data: True)
    monkeypatch.setattr(environment, "webview2_version", lambda: "")
    monkeypatch.setattr(environment, "message_box", lambda text, flags=0: shown.append(text) or environment.IDYES)
    monkeypatch.setattr(environment.webbrowser, "open", opened.append)
    monkeypatch.setattr(app, "_run_window", lambda *a: started.append(a))
    app.launch_window(tmp_path / "x.db", tmp_path / "snaps")
    assert not started and "WebView2" in shown[0] and opened == [environment.WEBVIEW2_DOWNLOAD_URL]


def test_window_crash_is_logged_and_shown(tmp_path, monkeypatch):
    shown = []
    monkeypatch.setattr(environment, "claim_single_instance", lambda data: True)
    monkeypatch.setattr(environment, "webview2_version", lambda: "1.0")
    monkeypatch.setattr(environment, "message_box", lambda text, flags=0: shown.append(text))

    def boom(*a):
        raise RuntimeError("webview exploded")

    monkeypatch.setattr(app, "_run_window", boom)
    app.launch_window(tmp_path / "x.db", tmp_path / "snaps")
    log = (tmp_path / "logs" / "app.log").read_text(encoding="utf-8")
    assert "webview exploded" in log and "app.log" in shown[0]


def test_second_launch_asks_the_first_to_show(tmp_path, monkeypatch):
    started = []
    monkeypatch.setattr(environment, "claim_single_instance", lambda data: False)
    monkeypatch.setattr(app, "_run_window", lambda *a: started.append(a))
    app.launch_window(tmp_path / "x.db", tmp_path / "snaps")
    assert not started


def test_single_instance_mutex(tmp_path):
    import sys
    if sys.platform != "win32":
        return
    import subprocess
    name = f"Local\\StrongholdReviewTest{tmp_path.name}"
    code = ("import sys; sys.path.insert(0, 'src'); from pathlib import Path; "
            "from stronghold_stats.ui import environment as e; "
            f"print(e.claim_single_instance(Path(r'{tmp_path}'), r'{name}'))")
    first = environment.claim_single_instance(tmp_path, name)  # this test process holds it now
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip()
    assert first is True and out == "False"
    assert (tmp_path / environment.SHOW_REQUEST).exists()
