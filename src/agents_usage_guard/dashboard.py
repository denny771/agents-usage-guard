"""Local dashboard: a small web server on 127.0.0.1. OFF by default, never imported by the hooks.

It only runs while someone uses it: no autostart, no background threads, one loop that wakes once a second,
stops after IDLE_SECONDS without use (status polls do not count), and stops soon after it is switched off.

How the page gets the API token: the token is never part of the page or of a URL sent to the server.
The page is opened at http://127.0.0.1:PORT/#c=CODE. A browser does not send the part after `#`, so CODE
(random, single use, short-lived) reaches only the page's script, which removes it from the address bar and
trades it for the token at /api/session. A command line can be read by other users of this machine, so the
browser is not given that URL: it is given an owner-only file in the state folder that redirects to it.

Known limit: software running as the same user can read the token file and call the API.
"""
import hmac
import importlib
import io
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import webbrowser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socketserver import TCPServer

from . import __version__, core, installer

HOST = "127.0.0.1"
DEFAULT_PORT = 47615
PORT_ATTEMPTS = 100
IDLE_SECONDS = 15 * 60
CHECK_SECONDS = 2          # how often the running server looks at the switch and the idle time
REQUEST_TIMEOUT = 10       # for a whole request, however slowly it arrives
MAX_BODY = 4096
MAX_CONNECTIONS = 16
CODE_SECONDS = 120
CONFIRM_SECONDS = 120
TOKEN_HEADER = "X-AUG-Token"

URL_SAFE = re.compile(r"[A-Za-z0-9_-]+")
WINDOWS = (("5-hour", "five_hour_pct", "five_hour_resets_at", "5h"),
           ("weekly", "seven_day_pct", "seven_day_resets_at", "7d"))


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


# ---------- the on/off switch ----------

def _config_file():
    return core.path("config.json")


def _raw_config():
    """config.json as a dict to edit, keeping unknown keys. None if the file exists but cannot be
    understood: we never overwrite what the user wrote."""
    p = _config_file()
    if not os.path.exists(p):
        return core.default_config_dict()
    raw = core.read_json(p)
    return raw if isinstance(raw, dict) else None


def is_enabled():
    """Only a literal true turns the dashboard on."""
    raw = core.read_json(_config_file())
    return isinstance(raw, dict) and raw.get("dashboard_enabled") is True


def set_enabled(value):
    """Turn the dashboard on or off. Returns False if config.json could not be changed."""
    raw = _raw_config()
    if raw is None:
        return False
    raw["dashboard_enabled"] = value is True
    return core.write_json_atomic(_config_file(), raw)


# ---------- reading state ----------

def _module(kind, name):
    try:
        return importlib.import_module(f"{__package__}.{kind}.{name}")
    except Exception:
        return None


def _settings(adapter):
    """(settings, error) for an agent's settings file."""
    try:
        return installer.load_settings(adapter.settings_path()), None
    except Exception:
        return None, f"{adapter.settings_path()} is not valid JSON"


def _hooks_installed(adapter):
    if adapter is None:
        return False
    settings, _ = _settings(adapter)
    if settings is None:
        return False
    events = {e for e, c in adapter.installed_commands(settings) if adapter.HOOK_MARK in c}
    return {"UserPromptSubmit", "PreToolUse"} <= events and os.path.exists(installer.aug_script())


def _verdict(cfg, name, installed, usage):
    """(state, sentence). Only "protected" is shown as good."""
    if core.override_reason() or not cfg["enabled"]:
        return "off", "Off: the guard is switched off."
    if not cfg["agents"][name]["enabled"]:
        return "off", "Off: the guard is disabled for this provider."
    if not installed:
        return "unprotected", "Unprotected: the hooks are not installed."
    if not usage or all(usage.get(k) is None for _, k, _, _ in WINDOWS):
        return "unprotected", "Unprotected: blind, no live usage source. Every call is allowed."
    level = core.evaluate(usage, cfg["agents"][name])[0]
    if level == "stop":
        return "stopped", "Stopped: a limit is reached."
    missing = [label for label, key, _, _ in WINDOWS if usage.get(key) is None]
    if missing:
        return "partial", f"Partly unprotected: no {missing[0]} reading, so that limit is not checked."
    if level == "warn":
        return "warn", "Protected, usage is elevated."
    return "protected", "Protected."


_usage_memo = {}     # provider name -> (when, key, usage). A race only computes it twice.


def _usage(provider, name, cfg):
    """get_usage without writing the hooks' cache, remembered here for cache_seconds. Without this every
    poll would read all the sources again whenever no agent has refreshed that cache lately."""
    try:
        written = os.stat(core.path("cache.json")).st_mtime_ns      # the hooks have something newer
    except OSError:
        written = None
    key = (core.state_dir(), written, os.environ.get("CLAUDE_CODE_ORGANIZATION_UUID"),
           os.environ.get(core.ENV_FAKE), os.environ.get(core.LEGACY_ENV_FAKE))
    now = time.monotonic()
    known = _usage_memo.get(name)
    if known and known[1] == key and now - known[0] < cfg["cache_seconds"]:
        return known[2]
    usage = provider.get_usage(cfg, store=False)
    _usage_memo[name] = (now, key, usage)
    return usage


def _limit_keys(agent):
    """The limits the hooks really use: one `warn`, or one per window if core has that."""
    return ("stop_5h", "stop_7d") + (("warn_5h", "warn_7d") if "warn_5h" in agent else ("warn",))


def _provider_status(cfg, name):
    agent = cfg["agents"][name]
    provider, adapter = _module("providers", name), _module("adapters", name)
    try:
        usage = _usage(provider, name, cfg) if provider else None
    except Exception:
        usage = None
    limits = {key: agent[key] for key in _limit_keys(agent)}
    try:
        installed = _hooks_installed(adapter)
    except Exception:
        installed = False
    state, sentence = _verdict(cfg, name, installed, usage)
    windows = []
    for label, key, reset, short in WINDOWS:
        windows.append({"label": label, "pct": usage.get(key) if usage else None,
                        "resets_at": usage.get(reset) if usage else None,
                        "stop": limits["stop_" + short],
                        "warn": limits.get("warn_" + short, limits.get("warn")) if cfg["warnings"] else None})
    observed = usage.get("observed_at") if usage else None
    return {"name": name, "enabled": agent["enabled"], "installed": installed, "state": state,
            "verdict": sentence, "windows": windows, "limits": limits,
            "source": usage.get("source") if usage else None,
            "age_seconds": max(0, int(time.time() - observed)) if observed else None,
            "can_uninstall": adapter is not None and hasattr(installer, "uninstall_" + name)}


def status():
    cfg = core.load_config()
    reason = core.override_reason()
    return {"version": __version__,
            "guard": {"on": not reason and cfg["enabled"],
                      "reason": reason or (None if cfg["enabled"] else "disabled in config.json"),
                      # an environment variable cannot be cleared from here
                      "locked": any(os.environ.get(v) == "1" for v in (core.ENV_OFF, core.LEGACY_ENV_OFF))},
            "warnings": cfg["warnings"],
            "providers": [_provider_status(cfg, n) for n in core.AGENTS]}


def health():
    """The checks of `doctor`, read-only: nothing is run and nothing is written."""
    out = []

    def add(level, text, fix=""):
        out.append({"level": level, "text": text, "fix": fix})

    now = time.time()
    cfg = core.load_config()
    if sys.version_info < (3, 9):
        add("warn", "Python is older than 3.9.", "Install Python 3.9 or newer, then run install again.")
    if os.path.isdir(core.state_dir()) and not os.access(core.state_dir(), os.W_OK):
        add("fail", f"The state folder is not writable: {core.state_dir()}", "Fix the folder permissions.")
    for w in core.config_warnings():
        add("warn", w, f"Edit {_config_file()} or save the settings on this page.")
    reason = core.override_reason()
    if reason:
        add("warn", f"The guard is switched off by the {reason}.", "Use the guard switch, or `aug on`.")
    if not os.path.exists(installer.aug_script()):
        add("warn", "The program is not installed.", "Run `python install.py`.")
    for name in core.AGENTS:
        provider, adapter = _module("providers", name), _module("adapters", name)
        try:
            settings, error = _settings(adapter)
            if error:
                add("fail", error, "Repair the JSON; the installer will not touch it until then.")
            elif not _hooks_installed(adapter):
                add("warn", f"{name}: the hooks are not installed.", "Run `aug install`, then start a new session.")
            elif any(adapter.LEGACY_HOOK_MARK in c for _, c in adapter.installed_commands(settings)):
                add("warn", f"{name}: an entry of the old prototype is still there.", "Run `aug install`.")
            live = 0
            for source, r in provider.candidates(cfg, now):
                if not r:
                    add("info", f"{name}: source {source}: nothing found")
                elif provider.usable(r, now, cfg["fresh_seconds"]):
                    live += 1
                    add("ok", f"{name}: source {source}: usable")
                else:
                    add("warn", f"{name}: source {source}: found but too old or its window is over")
            if not live:
                add("fail", f"{name}: no live usage source. The guard sees nothing and allows everything.",
                    "Desktop app: ask Claude to call its usage tool. Terminal: `python install.py --statusline`.")
        except Exception:
            add("warn", f"{name}: could not be checked.", "Run `aug doctor`.")
    return {"checks": out}


# ---------- changes ----------

def set_guard(on):
    """Like `aug on` / `aug off`; turning on also undoes "enabled": false in config.json."""
    if on:
        for p in core.override_files():
            if os.path.exists(p):
                os.remove(p)
        raw = core.read_json(_config_file())
        if isinstance(raw, dict) and raw.get("enabled") is False:
            raw["enabled"] = True
            _save(raw)
    else:
        p = core.path("override")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "a").close()


def _save(raw):
    if not core.write_json_atomic(_config_file(), raw):
        raise ApiError(500, "Could not write config.json.")


def _number(key, value):
    # bool is an int in Python; NaN and infinity fail the range test
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 1 <= value <= 100:
        raise ApiError(400, f"{key} must be a number from 1 to 100.")
    return int(value) if value == int(value) else value


def _flag(key, value):
    if not isinstance(value, bool):
        raise ApiError(400, f"{key} must be true or false.")
    return value


def update_config(body):
    """Apply {"warnings": bool, "agents": {name: {...}}}. Everything is checked before anything is written."""
    if not body or set(body) - {"warnings", "agents"}:
        raise ApiError(400, "Only `warnings` and `agents` can be changed.")
    changes = {}
    if "agents" in body:
        if not isinstance(body["agents"], dict):
            raise ApiError(400, "agents must be an object.")
        for name, values in body["agents"].items():
            if name not in core.AGENTS:
                raise ApiError(400, "Unknown provider.")
            used = _limit_keys(core.load_config()["agents"][name])
            if not isinstance(values, dict) or set(values) - {"enabled", *used}:
                raise ApiError(400, "Unknown provider setting.")
            changes[name] = {k: _flag(k, v) if k == "enabled" else _number(k, v) for k, v in values.items()}
    warnings = _flag("warnings", body["warnings"]) if "warnings" in body else None

    raw = _raw_config()
    if raw is None:
        raise ApiError(409, "config.json is not valid JSON. Repair it first; it was not changed.")
    if warnings is not None:
        raw["warnings"] = warnings
    if changes:
        if not isinstance(raw.get("agents"), dict):
            raw["agents"] = {}
        for name, values in changes.items():
            if not isinstance(raw["agents"].get(name), dict):
                raw["agents"][name] = dict(core.DEFAULT_AGENT)
            raw["agents"][name].update(values)
    _save(raw)


def _targets(agent, purge):
    if agent != "all" and agent not in core.AGENTS:
        raise ApiError(400, "Unknown provider.")
    _flag("purge", purge)
    return list(core.AGENTS) if agent == "all" else [agent]


def uninstall_preview(agent, purge):
    """What `uninstall` would remove, in words. Changes nothing."""
    removes, keeps = [], []
    for name in _targets(agent, purge):
        adapter = _module("adapters", name)
        if adapter is None or not hasattr(installer, "uninstall_" + name):
            raise ApiError(400, f"Uninstall is not available here for {name}.")
        settings, error = _settings(adapter)
        if error:
            raise ApiError(409, error + ". Nothing can be removed until it is repaired.")
        for event, command in adapter.installed_commands(settings):
            removes.append(f"{event} hook in {adapter.settings_path()}: {command}")
        line = settings.get("statusLine")
        cmd = line.get("command", "") if isinstance(line, dict) else ""
        if adapter.STATUS_MARK in cmd or adapter.LEGACY_STATUS_MARK in cmd:
            removes.append(f"status line in {adapter.settings_path()}")
        if os.path.exists(os.path.join(adapter.skill_dir(), "SKILL.md")):
            removes.append(f"skill folder {adapter.skill_dir()}")
    if purge:
        for d in (core.state_dir(), core.legacy_dir()):
            if os.path.isdir(d):
                removes.append(f"folder and everything in it: {d}")
        if os.path.exists(os.path.join(core.legacy_dir(), "guard.py")):
            keeps.append("Warning: restart all Claude Code sessions first. Old sessions still call the "
                         "prototype scripts and would be blocked once they are gone.")
    else:
        keeps.append(f"Kept: settings and program files in {core.state_dir()}")
    return {"removes": removes, "keeps": keeps}


def uninstall(agent, purge):
    names = _targets(agent, purge)
    lines = []
    for i, name in enumerate(names):
        lines += getattr(installer, "uninstall_" + name)(purge and i == len(names) - 1)
    return lines


# ---------- the server ----------

class Server(ThreadingHTTPServer):
    daemon_threads = True
    # never share the port: with reuse on, another program could take some of the calls, token included
    allow_reuse_address = False
    allow_reuse_port = False

    def __init__(self, port):
        self.stopping = False
        self.lock = threading.Lock()        # one change at a time
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.codes = {}                     # launch code -> expiry
        self.confirm = None                 # (confirm token, agent, purge, expiry)
        self.token = secrets.token_urlsafe(32)
        self.idle_seconds, self.request_timeout = IDLE_SECONDS, REQUEST_TIMEOUT
        self.last_used = time.monotonic()
        self.nonce = secrets.token_urlsafe(16)
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "dashboard.html"),
                  encoding="utf-8") as f:
            self.page = f.read().replace("__NONCE__", self.nonce).encode("utf-8")
        super().__init__((HOST, port), Handler)

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)         # HTTPServer's version does a reverse DNS lookup
        self.server_name, self.server_port = HOST, self.server_address[1]

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass                                # a dropped connection is not worth a traceback

    def new_code(self):
        now = time.monotonic()
        self.codes = {c: t for c, t in list(self.codes.items())[-4:] if t > now}
        code = secrets.token_urlsafe(24)
        self.codes[code] = now + CODE_SECONDS
        return code

    def use_code(self, code):
        if not isinstance(code, str):
            return False
        for known, expires in list(self.codes.items()):
            if hmac.compare_digest(known.encode(), code.encode("utf-8", "replace")):
                del self.codes[known]
                return expires > time.monotonic()
        return False

    def url(self):
        return f"http://{HOST}:{self.server_port}/#c={self.new_code()}"


class _DeadlineReader(io.RawIOBase):
    """Reads from a socket until one deadline for the whole request. A socket timeout alone starts
    again with every byte, so a slow sender could hold a connection for ever."""

    def __init__(self, sock, seconds):
        self.sock, self.end = sock, time.monotonic() + seconds

    def readable(self):
        return True

    def readinto(self, buffer):
        left = self.end - time.monotonic()
        if left <= 0:
            raise socket.timeout("the request took too long")
        self.sock.settimeout(left)
        return self.sock.recv_into(buffer)


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "aug", ""

    def setup(self):
        self.timeout = self.server.request_timeout
        super().setup()
        self.rfile.close()
        self.rfile = io.BufferedReader(_DeadlineReader(self.connection, self.timeout))

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        nonce = self.server.nonce
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                         "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        for key, value in (("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"),
                           ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store"),
                           ("Cross-Origin-Resource-Policy", "same-origin")):
            self.send_header(key, value)
        super().end_headers()

    def _send(self, status, body, kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _drain(self):
        """Read what a refused request still sends, or closing would reset the connection before
        the client has the answer."""
        try:
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_WR)
            self.connection.settimeout(0.2)
            end = time.monotonic() + 1
            for _ in range(64):
                if time.monotonic() > end or not self.connection.recv(4096):
                    break
        except OSError:
            pass

    def _check_source(self):
        """Refuse DNS rebinding and requests made by other web pages."""
        port = self.server.server_port
        names = (f"{HOST}:{port}", f"localhost:{port}")
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or hosts[0].lower() not in names:
            raise ApiError(403, "Wrong Host header.")
        for origin in self.headers.get_all("Origin") or []:
            if origin not in ["http://" + n for n in names]:
                raise ApiError(403, "Foreign origin.")
        # The redirect file makes the browser say "cross-site". Only opening the page itself in a whole
        # window is let through: it holds no secret and does nothing without a code.
        opening = (self.command == "GET" and self.path == "/"
                   and self.headers.get("Sec-Fetch-Mode") == "navigate"
                   and self.headers.get("Sec-Fetch-Dest") == "document")
        if not opening and self.headers.get("Sec-Fetch-Site") not in (None, "none", "same-origin"):
            raise ApiError(403, "Cross-site request.")

    def _check_token(self):
        sent = (self.headers.get(TOKEN_HEADER) or "").encode("utf-8", "replace")
        if not hmac.compare_digest(sent, self.server.token.encode()):
            raise ApiError(401, "Missing or wrong token.")
        # the page's own polling is not use, or a forgotten tab would keep the server running
        if self.path != "/api/status":
            self.server.last_used = time.monotonic()

    def _body(self):
        if self.headers.get("Transfer-Encoding"):
            raise ApiError(400, "Transfer-Encoding is not accepted.")
        if (self.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            raise ApiError(415, "Send JSON.")
        length = self.headers.get("Content-Length")
        if length is None:
            raise ApiError(411, "Content-Length is required.")
        if not (length.isascii() and length.isdigit()):
            raise ApiError(400, "Bad Content-Length.")
        if len(length) > 9 or int(length) > MAX_BODY:
            raise ApiError(413, "Request too large.")

        def reject(_):
            raise ValueError("not a JSON number")

        try:
            body = json.loads(self.rfile.read(int(length)).decode("utf-8"), parse_constant=reject)
        except OSError:
            raise ApiError(408, "The request took too long.")
        except Exception:
            raise ApiError(400, "The body is not valid JSON.")
        if not isinstance(body, dict):
            raise ApiError(400, "The body must be a JSON object.")
        return body

    def _handle(self, method):
        server = self.server
        try:
            self._check_source()
            if not is_enabled():
                server.stopping = True
                raise ApiError(503, "The dashboard is switched off.")
            if self.path == "/":
                if method != "GET":
                    raise ApiError(405, "Method not allowed.")
                return self._send(200, server.page, "text/html")
            route = ROUTES.get(self.path)     # exact match only; a path never reaches the file system
            if route is None:
                raise ApiError(404, "Not found.")
            wanted, keys, action = route
            if method != wanted:
                raise ApiError(405, "Method not allowed.")
            # these two are proven otherwise: by the launch code, and by knowing the token
            if self.path not in ("/api/session", "/api/launch"):
                self._check_token()
            body = {}
            if method == "POST":
                body = self._body()
                if keys is not None and set(body) != set(keys):
                    raise ApiError(400, "Unexpected or missing fields.")
                with server.lock:
                    result = action(server, body)
            else:
                result = action(server, body)
            self._send(200, result)
            if self.path == "/api/stop" or (self.path == "/api/uninstall" and body.get("purge")):
                server.stopping = True       # after the answer is out
        except ApiError as e:
            self._send(e.status, {"error": str(e)})
            self._drain()
        except Exception as e:
            self._send(500, {"error": f"{type(e).__name__}: the request failed."})
            self._drain()

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


def _api_session(server, body):
    if not server.use_code(body["code"]):
        raise ApiError(401, "This link was already used or is too old.")
    _remove(_redirect_file())
    server.last_used = time.monotonic()
    return {"token": server.token}


def _api_guard(server, body):
    set_guard(_flag("on", body["on"]))
    return status()


def _api_config(server, body):
    update_config(body)
    return status()


def _api_preview(server, body):
    result = uninstall_preview(body["agent"], body["purge"])
    confirm = secrets.token_urlsafe(16)
    server.confirm = (confirm, body["agent"], body["purge"], time.monotonic() + CONFIRM_SECONDS)
    result["confirm"] = confirm
    return result


def _api_uninstall(server, body):
    pending, server.confirm = server.confirm, None      # single use
    sent = body["confirm"]
    if (not pending or not isinstance(sent, str) or time.monotonic() > pending[3]
            or not hmac.compare_digest(pending[0].encode(), sent.encode("utf-8", "replace"))
            or body["agent"] != pending[1] or body["purge"] is not pending[2]):
        raise ApiError(403, "Preview again, then confirm.")
    return {"lines": uninstall(body["agent"], body["purge"])}


def _proof(token, *parts):
    """Shows knowledge of the token without sending it."""
    return hmac.new(token.encode(), "|".join(map(str, parts)).encode(), "sha256").hexdigest()


def _api_launch(server, body):
    """A new launch code for a second `aug dashboard`. Both sides prove they know the token."""
    nonce, sent = body["nonce"], body["proof"]
    port = server.server_port
    if (not isinstance(nonce, str) or not URL_SAFE.fullmatch(nonce) or not isinstance(sent, str)
            or not hmac.compare_digest(_proof(server.token, "ask", port, nonce).encode(),
                                       sent.encode("utf-8", "replace"))):
        raise ApiError(401, "Wrong proof.")
    server.last_used = time.monotonic()
    code = server.new_code()
    return {"code": code, "proof": _proof(server.token, "reply", port, nonce, code)}


# path -> (method, exact body fields or None, action)
ROUTES = {
    "/api/status": ("GET", None, lambda server, body: status()),
    "/api/health": ("GET", None, lambda server, body: health()),
    "/api/session": ("POST", ("code",), _api_session),
    "/api/launch": ("POST", ("nonce", "proof"), _api_launch),
    "/api/guard": ("POST", ("on",), _api_guard),
    "/api/config": ("POST", None, _api_config),
    "/api/uninstall/preview": ("POST", ("agent", "purge"), _api_preview),
    "/api/uninstall": ("POST", ("agent", "purge", "confirm"), _api_uninstall),
    "/api/stop": ("POST", (), lambda server, body: {"stopped": True}),
}


# ---------- running ----------

def _token_file():
    return core.path("dashboard_token")


def _info_file():
    return core.path("dashboard.json")


def _redirect_file():
    return core.path("dashboard_open.html")


def _remove(p):
    try:
        os.remove(p)
    except OSError:
        pass


def _preferred_port():
    raw = core.read_json(_config_file())
    section = raw.get("dashboard") if isinstance(raw, dict) else None
    port = section.get("port") if isinstance(section, dict) else None
    if isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535:
        return port
    return DEFAULT_PORT


def _bind():
    first = _preferred_port()
    error = None
    for port in range(first, min(first + PORT_ATTEMPTS, 65536)):
        try:
            return Server(port)             # bind directly: checking first would race
        except OSError as e:
            error = e
    raise error


def _write_private(p, text):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.exists(p):
        os.remove(p)                        # an old file would keep its old permissions
    # 0600 on macOS and Linux. Windows ignores it: the file inherits the user profile's permissions.
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(text)


def create_server():
    """Bind, then publish the port and token for a later launch. Raises OSError."""
    server = _bind()
    try:
        _write_private(_token_file(), server.token)
        core.write_json_atomic(_info_file(), {"port": server.server_port, "pid": os.getpid()})
    except BaseException:
        server.server_close()
        raise
    return server


def run(server):
    """Serve until switched off, idle too long or asked to stop. No thread of our own."""
    server.timeout = min(1, CHECK_SECONDS)
    next_check = 0
    try:
        while not server.stopping:
            server.handle_request()
            now = time.monotonic()
            if now >= next_check:
                next_check = now + CHECK_SECONDS
                if not is_enabled() or now - server.last_used > server.idle_seconds:
                    break
    finally:
        with server.lock:                   # let a change that is being written finish
            _remove_own_files(server)
        server.server_close()


def _remove_own_files(server):
    """Remove the token, port and redirect files, unless a newer instance has replaced them."""
    try:
        with open(_token_file(), encoding="ascii") as f:
            if f.read() != server.token:
                return
    except OSError:
        return
    for p in (_redirect_file(), _info_file(), _token_file()):
        _remove(p)


def _cut(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass                                # already closed


def _ask_for_code(port, token):
    """A launch code from the dashboard on this port, or None if it cannot prove it knows the token."""
    nonce = secrets.token_urlsafe(24)
    conn = HTTPConnection(HOST, port, timeout=2)
    cut = None
    try:
        try:
            conn.connect()
        except OSError:
            return None                     # nothing is listening
        # the socket timeout is per read: a listener that drips its reply would otherwise hold us for good
        cut = threading.Timer(2, _cut, (conn.sock,))
        cut.daemon = True
        cut.start()
        conn.request("POST", "/api/launch", headers={"Content-Type": "application/json"},
                     body=json.dumps({"nonce": nonce, "proof": _proof(token, "ask", port, nonce)}))
        reply = conn.getresponse()
        if reply.status != 200:
            return None
        data = json.loads(reply.read(MAX_BODY))
        code, proof = data["code"], data["proof"]
    finally:
        if cut:
            cut.cancel()
        conn.close()
    if not (isinstance(code, str) and URL_SAFE.fullmatch(code) and isinstance(proof, str)):
        return None
    expected = _proof(token, "reply", port, nonce, code)
    return code if hmac.compare_digest(expected.encode(), proof.encode("utf-8", "replace")) else None


def _running_url():
    """A fresh link to a dashboard that is already running, or None.

    Whatever listens on the saved port is not trusted and never gets the token. Never test the saved
    pid with os.kill: on Windows that ends the process."""
    info = core.read_json(_info_file())
    port = info.get("port") if isinstance(info, dict) else None
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        return None
    try:
        with open(_token_file(), encoding="ascii") as f:
            token = f.read()
    except Exception:
        return None
    end = time.monotonic() + REQUEST_TIMEOUT + 1
    while True:
        try:
            code = _ask_for_code(port, token)
            return f"http://{HOST}:{port}/#c={code}" if code else None
        except (ConnectionError, socket.timeout, HTTPException):
            # it may be a running server with every connection taken; those end at the deadline
            if time.monotonic() > end:
                return None
            time.sleep(0.5)
        except Exception:
            return None


def _show(url, open_browser):
    # The link works once and for a short time, so it is safe to print.
    print(f"Dashboard: {url}", flush=True)
    if not open_browser:
        return
    try:
        # never the link itself: it would be on the browser's command line
        page = _redirect_file()
        _write_private(page, '<!DOCTYPE html><meta charset="utf-8"><title>Usage guard</title>'
                             f'<script>location.replace("{url}")</script>')
        webbrowser.open(Path(page).resolve().as_uri())
    except Exception:
        print("Could not open a browser. Open the link above yourself.")


def serve(open_browser=True):
    """Run the dashboard until it stops. Returns an exit code."""
    if not is_enabled():
        print("The dashboard is off. Turn it on first: aug dashboard on", file=sys.stderr)
        return 1
    url = _running_url()
    if url:
        _show(url, open_browser)
        return 0
    try:
        server = create_server()
    except OSError as e:
        print(f"Could not start the dashboard: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    try:
        _show(server.url(), open_browser)
        run(server)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("Dashboard stopped.")
    return 0
