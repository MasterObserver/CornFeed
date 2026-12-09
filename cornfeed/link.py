"""Talking to FilmCraft.

Three ways in, tried in this order:

1. **Agent link** (the open window). FilmCraft publishes ``agent-connection.json`` in its data folder
   while *Settings › AI Integrations › Let AI agents use this window* is on: the loopback port and
   the owner-only token file. Corn Feed signs in with the challenge handshake, so the token never
   crosses the wire, and checks the app's proof before sending anything.
2. **Control port**: ``filmcraft --control <port>`` with ``FILMCRAFT_CONTROL_TOKEN`` (or ``_FILE``) set,
   for scripted sessions.
3. **Headless**: ``filmcraft-cli mcp --headless`` as a child process, for batch work and tests without a
   window (an in-process FilmCraft session speaking MCP over stdio).

Every edit goes through FilmCraft's registered commands (``engine.execute``), so it is undoable and
is exactly what the app's own panels do.
"""

import hashlib
import hmac
import itertools
import json
import os
import secrets
import socket
import subprocess
import threading

from . import paths

CONNECTION_FILE = "agent-connection.json"
LABEL_SERVER = b"photocraft-control-v1 server"
LABEL_CLIENT = b"photocraft-control-v1 client"
MAX_LINE = 64 << 20


class LinkError(Exception):
    pass


class NotConnected(LinkError):
    pass


def proof(token, label, client_nonce, server_nonce):
    mac = hmac.new(token.strip().lower().encode(), digestmod=hashlib.sha256)
    for part in (label, b"\n", client_nonce.lower().encode(), b"\n", server_nonce.lower().encode()):
        mac.update(part)
    return mac.hexdigest()


def read_connection(data_dir=None):
    d = data_dir or paths.filmcraft_data_dir()
    p = os.path.join(d, CONNECTION_FILE)
    try:
        with open(p, "r", encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(c, dict) or not isinstance(c.get("port"), int):
        return None
    tf = c.get("tokenFile")
    if tf and not os.path.isabs(tf):
        tf = os.path.join(d, tf)
    c["tokenFile"] = tf
    c["path"] = p
    return c


class Backend:
    kind = "none"
    live = False

    def execute(self, command, params=None):
        raise NotImplementedError

    def call(self, method, params=None):
        raise NotConnected("this FilmCraft session has no window")

    def close(self):
        pass

    def describe(self):
        return {"kind": self.kind, "live": self.live}


class SocketBackend(Backend):
    """JSON lines over loopback TCP with challenge authentication."""

    live = True

    def __init__(self, port, token, kind="agent-link", app=None, timeout=30.0):
        self.port = int(port)
        self.kind = kind
        self.app = app
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        try:
            self.sock = socket.create_connection(("127.0.0.1", self.port), timeout=timeout)
        except OSError as e:
            raise NotConnected("FilmCraft is not answering on port %d (%s)" % (self.port, e))
        self.file = self.sock.makefile("rwb")
        self._auth(token)

    def _send(self, method, params):
        rid = next(self._ids)
        line = json.dumps({"id": rid, "method": method, "params": params or {}}, allow_nan=False) + "\n"
        self.file.write(line.encode())
        self.file.flush()
        while True:
            raw = self.file.readline(MAX_LINE)
            if not raw:
                raise NotConnected("FilmCraft closed the connection")
            try:
                reply = json.loads(raw)
            except ValueError:
                raise LinkError("FilmCraft sent something that is not JSON (is another program on port %d?)" % self.port)
            if reply.get("id") == rid:
                return reply

    def _auth(self, token):
        if not token:
            raise NotConnected("no token for FilmCraft's control port")
        cn = secrets.token_hex(32)
        r = self._send("auth.challenge", {"clientNonce": cn})
        if r.get("ok"):
            res = r.get("result") or {}
            sn, sp = str(res.get("serverNonce", "")), str(res.get("serverProof", ""))
            if not hmac.compare_digest(proof(token, LABEL_SERVER, cn, sn), sp.lower()):
                self.close()
                raise LinkError("the program on port %d could not prove it is FilmCraft; not sending anything" % self.port)
            r = self._send("auth", {"proof": proof(token, LABEL_CLIENT, cn, sn)})
        else:
            # an older control server: one-frame token authentication
            r = self._send("auth", {"token": token})
        if not r.get("ok"):
            self.close()
            raise LinkError("FilmCraft refused the sign-in: %s" % r.get("error"))

    def call(self, method, params=None):
        with self._lock:
            r = self._send(method, params)
        if not r.get("ok"):
            raise LinkError(str(r.get("error") or "%s failed" % method))
        return r.get("result")

    def execute(self, command, params=None):
        return self.call("engine.execute", {"command": command, "params": params or {}})

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

    def describe(self):
        return {"kind": self.kind, "live": True, "port": self.port, "app": self.app}


class McpBackend(Backend):
    """``filmcraft-cli mcp --headless``: an in-process FilmCraft session over MCP stdio."""

    kind = "headless"

    def __init__(self, cli=None, args=("mcp", "--headless"), env=None):
        cmd = [cli] if cli else paths.tool_cmd("filmcraft-cli")
        if not cmd:
            raise NotConnected("filmcraft-cli was not found")
        e = dict(os.environ)
        e.update(env or {})
        self.proc = subprocess.Popen(cmd + list(args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, env=e)
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "cornfeed", "version": "0"}})
        self._notify("notifications/initialized")

    def _notify(self, method, params=None):
        self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "method": method, "params": params or {}}) + "\n").encode())
        self.proc.stdin.flush()

    def _rpc(self, method, params):
        rid = next(self._ids)
        self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}, allow_nan=False) + "\n").encode())
        self.proc.stdin.flush()
        while True:
            raw = self.proc.stdout.readline(MAX_LINE)
            if not raw:
                raise NotConnected("filmcraft-cli mcp exited")
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if msg.get("id") == rid:
                if "error" in msg:
                    raise LinkError(msg["error"].get("message", "MCP error"))
                return msg.get("result")

    def tool(self, name, args):
        with self._lock:
            res = self._rpc("tools/call", {"name": name, "arguments": args})
        content = (res or {}).get("content", [])
        text = "".join(c.get("text", "") for c in content if c.get("type") == "text")
        images = [c for c in content if c.get("type") == "image"]
        if images and not (res or {}).get("isError"):
            import base64
            return {"images": [base64.b64decode(c.get("data", "")) for c in images], "text": text}
        if res and res.get("isError"):
            raise LinkError(text or "%s failed" % name)
        if res and res.get("structuredContent") is not None:
            return res["structuredContent"]
        try:
            return json.loads(text) if text else None
        except ValueError:
            return text

    def execute(self, command, params=None):
        return self.tool("command_run", {"id": command, "params": params or {}})

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
        finally:
            try:
                self.proc.stdout.close()
            except Exception:
                pass


def connect(prefer="live", data_dir=None, cli=None):
    """The best available FilmCraft backend. ``prefer``: live | headless | auto.

    The panel only ever uses ``live``: falling back to a headless session there would edit a
    project nobody sees.
    """
    errors = []
    if prefer in ("auto", "live"):
        c = read_connection(data_dir)
        if c:
            try:
                with open(c["tokenFile"], "r", encoding="utf-8") as f:
                    tok = f.read().strip()
                return SocketBackend(c["port"], tok, "agent-link", c.get("app"))
            except (OSError, LinkError) as e:
                errors.append("agent link: %s" % e)
        else:
            errors.append("agent link: FilmCraft is closed, or Settings › AI Integrations › "
                          "'Let AI agents use this window' is off")
        port = os.environ.get("FILMCRAFT_CONTROL_PORT")
        tok = os.environ.get("FILMCRAFT_CONTROL_TOKEN")
        tf = os.environ.get("FILMCRAFT_CONTROL_TOKEN_FILE")
        if not tok and tf:
            try:
                with open(tf, "r", encoding="utf-8") as f:
                    tok = f.read().strip()
            except OSError:
                pass
        if port and tok:
            try:
                return SocketBackend(int(port), tok, "control-port")
            except (LinkError, ValueError) as e:
                errors.append("control port: %s" % e)
    if prefer in ("auto", "headless"):
        try:
            return McpBackend(cli)
        except (LinkError, OSError) as e:
            errors.append("headless: %s" % e)
    raise NotConnected("; ".join(errors))
