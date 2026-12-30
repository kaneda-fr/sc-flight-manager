"""Dev mode D3: the client, against a real dev port on 127.0.0.1."""
import asyncio
import json
import os
import threading

import pytest

from scfm.dev import client
from scfm.dev.server import serve_dev
from scfm.dev.tap import DevTap
from scfm.dev.token import load_or_create_token
from scfm.telemetry.redact import Redactor
from scfm.ui.server import StatusHub
from tests.test_dev_port import record


@pytest.fixture
def game_options():
    """What the port is given to read the game's files; none here."""
    return {}


@pytest.fixture
def server(tmp_path, game_options):
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    hub, tap = StatusHub(), DevTap(Redactor())
    token_file = tmp_path / "dev-token"
    token = load_or_create_token(token_file)
    (tmp_path / "recordings").mkdir()
    record(tmp_path / "recordings" / "20261223-090000.jsonl.gz")

    def run(coro):
        return asyncio.run_coroutine_threadsafe(coro, loop).result(10)

    runner, port = run(serve_dev(tap, hub, token_file, tmp_path / "recordings", port=0,
                                 host="127.0.0.1", mode="mock", **game_options))
    try:
        yield type("S", (), {"port": port, "token": token, "tap": tap, "hub": hub, "loop": loop,
                             "dir": tmp_path / "recordings"})
    finally:
        loop.call_soon_threadsafe(tap.close)
        run(runner.cleanup())
        loop.call_soon_threadsafe(loop.stop)
        thread.join(5)


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setenv("USERPROFILE", str(path))
    return path


def cli(capsys, *argv):
    code = client.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_connect_saves_host_and_token_then_commands_print_json_lines(server, home, capsys, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt="": server.token)
    code, out, err = cli(capsys, "connect", f"127.0.0.1:{server.port}")
    assert code == 0 and server.token not in out + err
    saved = home / ".config" / "scfm" / "dev.json"
    assert json.loads(saved.read_text())["token"] == server.token
    if os.name == "posix":
        assert saved.stat().st_mode & 0o777 == 0o600

    server.loop.call_soon_threadsafe(server.tap.gamelog, ["first", "second"])
    code, out, _ = cli(capsys, "info")
    assert code == 0 and json.loads(out)["mode"] == "mock"
    code, out, _ = cli(capsys, "recent", "--kind", "gamelog", "--limit", "5")
    assert [json.loads(line)["gamelog"] for line in out.splitlines()] == ["first", "second"]
    server.tap.perf.sample({"pc_cpu_percent": 12}, 2.0)
    code, out, _ = cli(capsys, "perf", "--limit", "1")
    assert code == 0 and json.loads(out)["pc"]["cpu_percent"] == 12
    code, out, _ = cli(capsys, "recordings")
    assert json.loads(out)["name"] == "20261223-090000.jsonl.gz"
    for command in ("snapshot", "schema", "actions"):
        code, out, err = cli(capsys, command)
        assert code == 0, err
        [json.loads(line) for line in out.splitlines()]

    code, out, _ = cli(capsys, "pull", "20261223-090000.jsonl.gz")
    pulled = home / ".cache" / "scfm" / "remote" / "20261223-090000.jsonl.gz"
    assert code == 0 and json.loads(out)["saved"] == str(pulled)
    assert pulled.read_bytes() == (server.dir / pulled.name).read_bytes()
    assert os.listdir(pulled.parent) == [pulled.name]


def test_the_token_can_be_given_on_the_command_line(server, home, capsys, monkeypatch):
    def ask(prompt=""):
        raise AssertionError("asked for the token")
    monkeypatch.setattr("getpass.getpass", ask)
    target = f"127.0.0.1:{server.port}"
    code, out, err = cli(capsys, "connect", target, "--token=-wrong")       # a token may start with -
    assert code != 0 and "401" in err and not (home / ".config" / "scfm" / "dev.json").exists()
    code, out, err = cli(capsys, "connect", target, f"--token={server.token}")
    assert code == 0 and server.token not in out + err
    assert client.credentials(None)[2] == server.token


def test_tail_prints_the_stream(server, home, capsys, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt="": server.token)

    def feed():
        for _ in range(100):
            if server.tap.streams:
                server.loop.call_soon_threadsafe(server.tap.gamelog, ["live line"])
                server.loop.call_soon_threadsafe(server.tap.close)
                return
            threading.Event().wait(0.02)

    threading.Thread(target=feed, daemon=True).start()
    code, out, err = cli(capsys, "--host", f"127.0.0.1:{server.port}", "tail", "--kind", "gamelog")
    assert code == 0, err
    assert json.loads(out.splitlines()[0])["gamelog"] == "live line"


def test_errors_go_to_stderr_with_a_non_zero_exit(server, home, capsys, monkeypatch):
    code, out, err = cli(capsys, "info")                 # nothing saved
    assert code != 0 and not out and "connect" in err
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "wrong")
    code, out, err = cli(capsys, "connect", f"127.0.0.1:{server.port}")
    assert code != 0 and "401" in err and not (home / ".config" / "scfm" / "dev.json").exists()
    code, out, err = cli(capsys, "--host", "127.0.0.1:1", "info")
    assert code != 0 and not out and err


@pytest.mark.parametrize("name", ["../x", "/etc/passwd", "notes.txt", "20261223-090000.jsonl.gz/.."])
def test_pull_refuses_names_that_are_not_recordings(home, capsys, name):
    code, _, err = cli(capsys, "--host", "127.0.0.1:1", "pull", name)
    assert code != 0 and "not a recording name" in err


def test_the_saved_token_is_never_sent_to_another_host(home, capsys, monkeypatch):
    client.save("192.168.1.9", 9242, "saved-secret")
    asked = []
    monkeypatch.setattr("getpass.getpass", lambda prompt="": asked.append(1) or "typed")
    assert client.credentials("192.168.1.10") == ("192.168.1.10", 9242, "typed") and asked
    assert client.credentials(None) == ("192.168.1.9", 9242, "saved-secret")
    assert client.credentials("192.168.1.9:9242")[2] == "saved-secret"


@pytest.mark.parametrize("text, want", [
    ("pc", ("pc", 9242)), ("10.0.0.2:100", ("10.0.0.2", 100)), ("[fd00::2]:8", ("fd00::2", 8)),
    ("fd00::2", ("fd00::2", 9242))])
def test_host_and_port(text, want):
    assert client.parse_host(text) == want


def test_a_second_pc_is_saved_under_its_name_and_leaves_the_first_alone(server, home, capsys, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt="": server.token)
    client.save("192.0.2.1", 9242, "first")
    code, out, err = cli(capsys, "connect", f"127.0.0.1:{server.port}", "--pc", "second")
    assert code == 0 and server.token not in out + err
    assert client.credentials(None) == ("192.0.2.1", 9242, "first")
    if os.name == "posix":
        assert (home / ".config" / "scfm" / "dev-second.json").stat().st_mode & 0o777 == 0o600
    code, out, err = cli(capsys, "info", "--pc", "second")
    assert code == 0 and json.loads(out)["mode"] == "mock", err
    code, out, _ = cli(capsys, "--pc", "second", "pull", "20261223-090000.jsonl.gz")
    assert code == 0 and (home / ".cache" / "scfm" / "remote" / "second" / "20261223-090000.jsonl.gz").exists()
    code, out, err = cli(capsys, "info", "--pc", "third")
    assert code != 0 and "--pc third" in err
    code, out, err = cli(capsys, "info", "--pc", "../x")
    assert code != 0 and "name" in err
