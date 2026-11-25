import io
from types import SimpleNamespace

import pytest

import start


def test_launcher_does_not_accept_another_server_on_same_port(monkeypatch):
    process = SimpleNamespace(pid=123, returncode=1)
    polls = iter([None, None, 1])
    process.poll = lambda: next(polls)
    monkeypatch.setattr(start.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b'{"status":"OPERATIONAL","process_id":456}'))
    monkeypatch.setattr(start.time, "sleep", lambda _: None)
    with pytest.raises(RuntimeError, match="exited"):
        start.wait_for_server(process, "127.0.0.1", 8000)


def test_launcher_accepts_its_own_ready_process(monkeypatch):
    process = SimpleNamespace(pid=123, poll=lambda: None)
    monkeypatch.setattr(start.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b'{"status":"OPERATIONAL","process_id":123}'))
    assert start.wait_for_server(process, "127.0.0.1", 8000) == "http://127.0.0.1:8000"


def test_launcher_identifies_windows_venv_child_by_launch_id(monkeypatch):
    process = SimpleNamespace(pid=123, poll=lambda: None)
    monkeypatch.setattr(start.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(b'{"status":"OPERATIONAL","process_id":456,"startup_id":"own-launch"}'))
    assert start.wait_for_server(process, "127.0.0.1", 8000, startup_id="own-launch") == "http://127.0.0.1:8000"
