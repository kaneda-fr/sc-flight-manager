"""`python -m scfm.dev`: ask a running `scfm --dev` what is happening. JSON lines on stdout.

  python -m scfm.dev connect HOST[:PORT]    ask for the token once, save both
      [--token=TOKEN]                       do not ask; the shell may keep it in its history
  python -m scfm.dev info | snapshot | schema | actions | recordings
  python -m scfm.dev recent [--kind K] [--grep TEXT] [--limit N]
  python -m scfm.dev tail [--kind K] [--grep TEXT] [--hz N]
  python -m scfm.dev perf [--limit N]       performance samples, one every 2 s, newest last
  python -m scfm.dev pull NAME              download a recording into ~/.cache/scfm/remote/
  python -m scfm.dev bases                  the bases' layouts, from the game's files
  python -m scfm.dev files TEXT [--limit N] names of the game's files that hold TEXT
  python -m scfm.dev file NAME              one of them, unpacked (both into remote/game/)
  python -m scfm.dev screenshots            pictures taken in the game, newest first
  python -m scfm.dev screenshot NAME        one of them, into remote/screenshots/

K is frame, gamelog, app or state (several: comma separated). --host HOST[:PORT] replaces the
saved one; the saved token is only ever sent to the saved host. --pc NAME, on connect and then on
any command, keeps another PC apart: its own saved connection, its own folder of recordings."""
from __future__ import annotations

import argparse
import getpass
import http.client
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

from scfm.dev.server import PORT
from scfm.gamedata.files import PICTURE
from scfm.telemetry.session import NAME_RE


SLOW = 180.0        # s: the PC searches a very large file


class ClientError(Exception):
    pass


def config_path(pc: str | None = None) -> Path:
    return Path.home() / ".config" / "scfm" / (f"dev-{pc}.json" if pc else "dev.json")


def remote_dir(pc: str | None = None) -> Path:
    return Path.home() / ".cache" / "scfm" / "remote" / (pc or "")


def parse_host(text: str) -> tuple[str, int]:
    """HOST, HOST:PORT, [IPv6]:PORT or a bare IPv6 address."""
    host, port = text, ""
    if text.startswith("["):
        host, _, rest = text[1:].partition("]")
        port = rest.removeprefix(":")
    elif text.count(":") == 1:
        host, port = text.split(":")
    try:
        number = int(port) if port else PORT
    except ValueError:
        raise ClientError(f"bad port in {text!r}") from None
    if not host or not 0 < number < 65536:
        raise ClientError(f"bad host {text!r}")
    return host, number


def _saved(pc: str | None) -> dict | None:
    try:
        return json.loads(config_path(pc).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(host: str, port: int, token: str, pc: str | None = None) -> None:
    path = config_path(pc)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"host": host, "port": port, "token": token}, fh)
    try:
        os.chmod(path, 0o600)       # it may have existed with another mode
    except OSError:
        pass


def credentials(host_arg: str | None, pc: str | None = None) -> tuple[str, int, str]:
    saved = _saved(pc)
    if host_arg is None:
        if not saved:
            raise ClientError(f"no host saved: run `python -m scfm.dev connect HOST{f' --pc {pc}' if pc else ''}` first, "
                              "or pass --host")
        return saved["host"], saved["port"], saved["token"]
    host, port = parse_host(host_arg)
    if saved and (saved["host"], saved["port"]) == (host, port):
        return host, port, saved["token"]
    return host, port, getpass.getpass("Token: ").strip()


class Api:
    """GET only, straight to the host: no proxy and no redirect can take the token elsewhere."""

    def __init__(self, host: str, port: int, token: str) -> None:
        self.host, self.port, self.token = host, port, token

    def open(self, path: str, query: dict | None = None, timeout: float = 30.0):
        query = {k: v for k, v in (query or {}).items() if v is not None}
        url = path + (f"?{urlencode(query)}" if query else "")
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            conn.request("GET", url, headers={"Authorization": f"Bearer {self.token}"})
            resp = conn.getresponse()
            if resp.status != 200:
                text = resp.read(500).decode("utf-8", "replace")
                raise ClientError(f"{resp.status} {resp.reason}: {text}")
        except UnicodeEncodeError:
            raise ClientError("the token has characters a token never has") from None
        return resp

    def get(self, path: str, query: dict | None = None, timeout: float = 30.0):
        with self.open(path, query, timeout) as resp:
            return json.loads(resp.read())


def _print(value) -> None:
    print(json.dumps(value), flush=True)


def download(resp, target: Path) -> Path:
    """The answer's body into `target`, which appears only once it is whole."""
    expected = int(resp.headers["Content-Length"])
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".part", delete=False) as out:
        try:
            got = 0
            while chunk := resp.read(1 << 20):
                out.write(chunk)
                got += len(chunk)
            if got != expected:
                raise ClientError(f"download cut short: {got} of {expected} bytes")
        except BaseException:
            out.close()
            os.unlink(out.name)
            raise
    os.replace(out.name, target)
    return target


def pull(api: Api, name: str, pc: str | None = None) -> Path:
    with api.open(f"/dev/recordings/{name}") as resp:
        return download(resp, remote_dir(pc) / name)


def local_name(name: str) -> Path:
    """Where a game file goes under remote/game/: its own name, never outside."""
    parts = name.replace("\\", "/").split("/")
    if not all(re.fullmatch(r"[\w .()\[\]+&,'@#$~=-]{1,200}", x) and x.strip(". ") for x in parts):
        raise ClientError(f"{name!r} is not the name of a game file")
    return Path(*parts)


def keep(name: Path, data: bytes, pc: str | None) -> Path:
    target = remote_dir(pc) / "game" / name
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    part.write_bytes(data)
    os.replace(part, target)
    return target


def run(args) -> None:
    command, pc = args.command, getattr(args, "pc", None)
    if pc is not None and not re.fullmatch(r"[A-Za-z0-9-]{1,32}", pc):
        raise ClientError(f"{pc!r} is not a name for a PC: letters, digits and - only")
    if command == "pull" and not NAME_RE.fullmatch(args.name):
        raise ClientError(f"{args.name!r} is not a recording name")
    if command == "screenshot" and not PICTURE.fullmatch(args.name):
        raise ClientError(f"{args.name!r} is not a screenshot's name")
    if command == "connect":
        host, port = parse_host(args.target)
        token = (args.token if args.token is not None else getpass.getpass("Token: ")).strip()
        Api(host, port, token).get("/dev/info")          # nothing is saved if this fails
        save(host, port, token, pc)
        _print({"connected": f"{host}:{port}", "saved": str(config_path(pc))})
        return
    api = Api(*credentials(getattr(args, "host", None), pc))
    if command in ("info", "snapshot", "actions"):
        _print(api.get(f"/dev/{command}"))
    elif command == "schema":
        answer = api.get("/dev/schema")
        for line in answer["checks"] or [answer]:
            _print(line)
    elif command in ("recordings", "screenshots"):
        for entry in api.get(f"/dev/{command}")["files"]:
            _print(entry)
    elif command == "perf":
        for sample in api.get("/dev/perf", {"limit": args.limit})["samples"]:
            _print(sample)
    elif command == "recent":
        query = {"kind": args.kind, "grep": args.grep, "limit": args.limit}
        for record in api.get("/dev/recent", query)["items"]:
            _print(record)
    elif command == "tail":
        query = {"kind": args.kind, "grep": args.grep, "hz": args.hz}
        with api.open("/dev/stream", query) as resp:
            for raw in resp:
                if raw.startswith(b"data: "):
                    print(raw[6:].decode("utf-8").rstrip("\n"), flush=True)
        print("stream ended", file=sys.stderr)
    elif command == "pull":
        path = pull(api, args.name, pc)
        _print({"saved": str(path), "size": path.stat().st_size})
    elif command == "files":
        for entry in api.get("/dev/game/files", {"find": args.text, "limit": args.limit}, SLOW)["files"]:
            _print(entry)
    elif command == "file":
        name = local_name(args.name)
        with api.open("/dev/game/file", {"name": args.name}, SLOW) as resp:
            path = download(resp, remote_dir(pc) / "game" / name)
        _print({"saved": str(path), "size": path.stat().st_size})
    elif command == "screenshot":
        with api.open("/dev/screenshot", {"name": args.name}) as resp:
            path = download(resp, remote_dir(pc) / "screenshots" / args.name)
        _print({"saved": str(path), "size": path.stat().st_size})
    elif command == "bases":
        got = api.get("/dev/game/bases", timeout=SLOW)
        if got["error"]:
            raise ClientError(f"the PC has no base layouts: {got['error']}")
        path = keep(Path("bases.json"), json.dumps(got).encode(), pc)
        _print({"saved": str(path), "bases": len(got["bases"]), "seconds": got["seconds"]})


def main(argv=None) -> int:
    host = argparse.ArgumentParser(add_help=False)
    host.add_argument("--host", default=argparse.SUPPRESS, metavar="HOST[:PORT]")
    named = argparse.ArgumentParser(add_help=False)
    named.add_argument("--pc", default=argparse.SUPPRESS, metavar="NAME")
    host = argparse.ArgumentParser(add_help=False, parents=[named, host])
    p = argparse.ArgumentParser(prog="python -m scfm.dev", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter,
                                parents=[host])
    sub = p.add_subparsers(dest="command", required=True)
    connect = sub.add_parser("connect", parents=[named])
    connect.add_argument("target", metavar="HOST[:PORT]")
    connect.add_argument("--token", help="as --token=TOKEN; without it, asked for and not shown")
    for name in ("info", "snapshot", "schema", "actions", "recordings", "bases", "screenshots"):
        sub.add_parser(name, parents=[host])
    sub.add_parser("perf", parents=[host]).add_argument("--limit", type=int)
    for name in ("recent", "tail"):
        s = sub.add_parser(name, parents=[host])
        s.add_argument("--kind")
        s.add_argument("--grep")
        s.add_argument("--limit" if name == "recent" else "--hz",
                       type=int if name == "recent" else float)
    sub.add_parser("pull", parents=[host]).add_argument("name", metavar="NAME")
    files = sub.add_parser("files", parents=[host])
    files.add_argument("text", metavar="TEXT")
    files.add_argument("--limit", type=int)
    sub.add_parser("screenshot", parents=[host]).add_argument("name", metavar="NAME")
    sub.add_parser("file", parents=[host]).add_argument("name", metavar="NAME")
    args = p.parse_args(argv)
    try:
        run(args)
    except KeyboardInterrupt:
        return 0
    except BrokenPipeError:             # piped into `head`
        sys.stdout = open(os.devnull, "w")
        return 0
    except (ClientError, OSError, ValueError, http.client.HTTPException) as e:
        print(f"scfm.dev: {e}", file=sys.stderr)
        return 1
    return 0
