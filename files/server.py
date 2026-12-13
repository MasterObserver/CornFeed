"""The panel's local web service: 127.0.0.1 only, a fresh random token per run, same-origin only.

The page gets the token in its URL fragment (never sent to the server in a request line) and sends
it as ``X-CornFeed-Token`` with every API call; media URLs carry it as ``t=``. Requests with a
foreign ``Host`` header are refused, which stops DNS-rebinding pages from reaching the API.
"""

import hmac
import json
import mimetypes
import os
import pkgutil
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import paths, updater
from .service import Service

STATIC = {"/": "index.html", "/index.html": "index.html", "/app.js": "app.js", "/app.css": "app.css", "/icon.png": "icon.png"}
MAX_BODY = 4 << 20


def _static(name):
    data = pkgutil.get_data("cornfeed", "ui/" + name)
    ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return data, ctype


class Handler(BaseHTTPRequestHandler):
    server_version = "CornFeed"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if os.environ.get("CORNFEED_DEBUG"):
            sys.stderr.write("[http] " + fmt % args + "\n")

    # -------------------------------------------------------------- plumbing
    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _token_ok(self, query):
        tok = self.headers.get("X-CornFeed-Token") or (query.get("t") or [""])[0]
        return bool(tok) and hmac.compare_digest(tok, self.server.token)

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, allow_nan=False, default=str).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                         "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _ok(self, result):
        self._send(200, {"ok": True, "result": result})

    def _err(self, code, msg):
        self._send(code, {"ok": False, "error": msg})

    def _file(self, path):
        if not path or not os.path.isfile(path):
            return self._err(404, "not found")
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        code = 200
        if rng and rng.startswith("bytes="):
            try:
                a, b = rng[6:].split("-", 1)
                start = int(a) if a else max(0, size - int(b))
                end = int(b) if (a and b) else size - 1
                end = min(end, size - 1)
                code = 206
            except ValueError:
                pass
        length = max(0, end - start + 1)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "private, max-age=300")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = length
            while left > 0:
                chunk = f.read(min(1 << 16, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("request too large")
        raw = self.rfile.read(n) if n else b"{}"
        try:
            d = json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            raise ValueError("the request is not JSON")
        if not isinstance(d, dict):
            raise ValueError("the request is not an object")
        return d

    # -------------------------------------------------------------- routing
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def _route(self, method):
        if not self._host_ok():
            return self._err(403, "forbidden host")
        u = urllib.parse.urlparse(self.path)
        query = urllib.parse.parse_qs(u.query)
        if method == "GET" and u.path in STATIC:
            data, ctype = _static(STATIC[u.path])
            return self._send(200, data, ctype)
        if not u.path.startswith("/api/"):
            return self._err(404, "not found")
        if not self._token_ok(query):
            return self._err(401, "missing or wrong token")
        self.server.last_seen = time.time()
        if method == "POST":
            origin = self.headers.get("Origin")
            if origin and urllib.parse.urlparse(origin).hostname not in ("127.0.0.1", "localhost", "::1"):
                return self._err(403, "cross-origin request refused")
        name = u.path[5:]
        svc = self.server.svc
        q1 = {k: v[0] for k, v in query.items()}
        try:
            body = self._body() if method == "POST" else {}
            if method == "GET":
                if name == "thumb":
                    if "lib" in q1:
                        return self._file(svc.lib.thumbnail(q1["lib"]))
                    it = svc.catalog.get(q1.get("uid", ""))
                    return self._file(it.get("preview") if it else None)
                if name == "file":
                    if q1.get("what") == "preview":
                        return self._file(svc.lib.preview_video(q1.get("lib", "")))
                    return self._err(404, "not found")
                res = self._get(svc, name, q1)
            else:
                res = self._post(svc, name, body)
            if res is _NOTFOUND:
                return self._err(404, "no such endpoint: %s" % name)
            return self._ok(res)
        except (KeyError, ValueError) as e:
            return self._err(400, str(e).strip("'"))
        except Exception as e:
            if os.environ.get("CORNFEED_DEBUG"):
                traceback.print_exc()
            return self._err(500, str(e) or e.__class__.__name__)

    @staticmethod
    def _get(svc, name, q):
        if name == "state":
            return svc.state()
        if name == "catalog":
            return svc.catalog_json()
        if name == "connection":
            return svc.connection()
        if name == "selection":
            return svc.selection()
        if name == "preview":
            controls = json.loads(q["controls"]) if q.get("controls") else None
            return svc.preview(q["uid"], q.get("slot", "in"), controls, _f(q.get("duration")), _i(q.get("ease")))
        if name == "library":
            return svc.library_json()
        if name == "library/item":
            return svc.library_item(q["uid"])
        if name == "library/tags":
            return {"tags": svc.lib.all_tags()}
        if name == "library/categories":
            return svc.library_categories()
        if name == "job":
            j = svc.jobs.get(q.get("id", ""))
            if not j:
                raise KeyError("no such job")
            return j.json()
        return _NOTFOUND

    @staticmethod
    def _post(svc, name, b):
        if name == "debug/exec" and os.environ.get("CORNFEED_DEBUG") == "exec":
            return svc.need_fc().x(b["command"], b.get("params") or {})
        if name == "connect":
            svc.connect(force=True)
            return svc.connection()
        if name == "favorite":
            return svc.favorite(b["uid"])
        if name == "apply":
            return svc.apply(b["uid"], b["slot"], b.get("clips"), b.get("duration"), b.get("ease"), b.get("controls"))
        if name == "edit":
            return svc.edit(int(b["clip"]), b["slot"], b.get("changes") or {})
        if name == "remove":
            return svc.remove(int(b["clip"]), b.get("slot"))
        if name == "detach":
            return svc.detach(int(b["clip"]))
        if name == "resync":
            return svc.resync(int(b["clip"]))
        if name == "place":
            return svc.place(b["uid"])
        if name == "transition":
            return svc.transition(b["uid"], b.get("duration"), b.get("ease"), b.get("controls"))
        if name == "wingman":
            return svc.wingman(b.get("mode", "ease"), b.get("influence"))
        if name == "shift":
            return svc.shift(b.get("mode", "shift"), float(b.get("frames", 0)))
        if name == "install-presets":
            return svc.install_presets()
        if name == "config":
            return svc.set_config(b)
        if name == "library/scan":
            return svc.library_json(rescan=True)
        if name == "library/add":
            return svc.library_add(b["folder"])
        if name == "library/check":
            return svc.library_check(b["uid"])
        if name == "library/insert":
            return svc.library_insert(b["uid"], b.get("comp"), b.get("values"))
        if name == "library/set-tags":
            return {"uid": b["uid"], "tags": svc.lib.set_tags(b["uid"], b.get("tags") or [])}
        if name == "reveal":
            it = svc.lib.get(b.get("lib", ""))
            if not it:
                raise KeyError("no such item")
            return reveal(it["file"])
        if name == "update/check":
            return svc.update_check()
        if name == "update/apply":
            return svc.update_apply()
        if name == "restart":
            threading.Thread(target=_restart_soon, args=(Handler.current_server,), daemon=True).start()
            return {"restarting": True}
        if name == "update/rollback":
            return updater.rollback()
        if name == "packs/install":
            r = updater.install_pack_zip(os.path.expanduser(b["path"]))
            svc.reload_packs()
            return r
        if name == "packs/remove":
            r = updater.remove_pack(b["id"])
            svc.reload_packs()
            return r
        return _NOTFOUND


_NOTFOUND = object()


def _restart_soon(httpd):
    time.sleep(0.4)
    httpd.restart = True
    httpd.shutdown()


def _relaunch():
    """Start the newly installed version in this process's place (after an update)."""
    pyz = os.path.join(paths.cornfeed_home(), "current", "cornfeed.pyz")
    if paths.platform() == "windows":
        cur = os.path.join(paths.cornfeed_home(), "current.txt")
        try:
            with open(cur) as f:
                pyz = os.path.join(paths.cornfeed_home(), "versions", f.read().strip(), "cornfeed.pyz")
        except OSError:
            pass
    args = [sys.executable, pyz, "panel"] if os.path.isfile(pyz) else [sys.executable] + sys.argv
    os.execv(sys.executable, args)


def _f(v):
    return float(v) if v not in (None, "") else None


def _i(v):
    return int(float(v)) if v not in (None, "") else None


def reveal(path):
    folder = os.path.dirname(path)
    plat = paths.platform()
    try:
        if plat == "macos":
            subprocess.Popen(["open", "-R", path])
        elif plat == "windows":
            subprocess.Popen(["explorer", "/select,", path])
        else:
            opener = shutil.which("xdg-open") or shutil.which("gio")
            if not opener:
                raise OSError("no file manager opener (xdg-open) found")
            subprocess.Popen([opener, folder] if opener.endswith("xdg-open") else [opener, "open", folder])
    except OSError as e:
        raise ValueError(str(e))
    return {"revealed": path}


def app_window(url):
    """Open the panel as its own app window when a Chromium-family browser exists, else the default browser."""
    if paths.platform() == "macos":
        for app in ("Google Chrome", "Chromium", "Brave Browser", "Microsoft Edge", "Vivaldi", "Arc"):
            exe = "/Applications/%s.app/Contents/MacOS/%s" % (app, app)
            if os.path.isfile(exe):
                prof = os.path.join(paths.cache_dir(), "window")
                os.makedirs(prof, exist_ok=True)
                subprocess.Popen([exe, "--app=" + url, "--user-data-dir=" + prof, "--window-size=460,900",
                                  "--no-first-run", "--no-default-browser-check"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return "app"
        webbrowser.open(url)
        return "browser"
    for b in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "brave-browser", "microsoft-edge", "vivaldi"):
        exe = shutil.which(b)
        if exe:
            prof = os.path.join(paths.cache_dir(), "window")
            os.makedirs(prof, exist_ok=True)
            subprocess.Popen([exe, "--app=" + url, "--user-data-dir=" + prof, "--window-size=460,900", "--class=CornFeed",
                              "--no-first-run", "--no-default-browser-check"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return "app"
    webbrowser.open(url)
    return "browser"


SERVICE_FILE = "service.json"
IDLE_EXIT = 120  # seconds without a page talking to us (after one did) before the service quits


def _service_file():
    return os.path.join(paths.cornfeed_home(), SERVICE_FILE)


def running_service():
    """The address of a CornFeed service already running for this user, or None."""
    try:
        with open(_service_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", int(d["port"]), timeout=1.5)
        c.request("GET", "/api/connection", headers={"X-CornFeed-Token": d["token"]})
        ok = c.getresponse().status == 200
        c.close()
        return d if ok else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _publish(port, token, url):
    """service.json (owner-only): lets a second launch, or another host, find this service."""
    path = _service_file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"version": 1, "pid": os.getpid(), "port": port, "token": token, "url": url}, f)
    os.replace(tmp, path)


def _unpublish():
    try:
        with open(_service_file(), "r", encoding="utf-8") as f:
            if json.load(f).get("pid") == os.getpid():
                os.remove(_service_file())
    except (OSError, ValueError):
        pass


def serve(port=0, open_window=True, prefer="live", headless_cli=None, token=None, ready=None, headless_args=None,
          reuse=True, idle_exit=None):
    if reuse and prefer == "live" and not token and not port:
        existing = running_service()
        if existing:
            sys.stderr.write("CornFeed is already running: %s\n" % existing["url"])
            if open_window:
                app_window(existing["url"])
            return
    svc = Service(prefer=prefer, headless_cli=headless_cli, headless_args=headless_args)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    httpd.svc = svc
    httpd.token = token or secrets.token_hex(24)
    httpd.last_seen = None
    httpd.restart = False
    Handler.current_server = httpd
    url = "http://127.0.0.1:%d/#t=%s" % (httpd.server_address[1], httpd.token)
    if prefer == "live":
        _publish(httpd.server_address[1], httpd.token, url)
    threading.Thread(target=svc.connect, daemon=True).start()
    svc.start_watcher()
    if svc.cfg.get("autoCheck") and (svc.cfg.get("updateUrl") or updater.channel_url(svc.cfg)):
        def bg():
            try:
                svc.update_check()
            except Exception:
                pass
        threading.Thread(target=bg, daemon=True).start()
    idle = IDLE_EXIT if idle_exit is None else idle_exit
    if open_window and idle:
        # launched for a window: quit once that window has been closed for a while
        def reaper():
            while True:
                time.sleep(10)
                if httpd.last_seen and time.time() - httpd.last_seen > idle:
                    httpd.shutdown()
                    return
        threading.Thread(target=reaper, daemon=True).start()
    sys.stderr.write("CornFeed panel: %s\n" % url)
    if ready:
        ready(url, httpd)
    if open_window:
        app_window(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        svc.stop()
        httpd.server_close()
        _unpublish()
    if httpd.restart:
        _relaunch()
