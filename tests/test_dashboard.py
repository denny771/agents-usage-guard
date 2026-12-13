"""Dashboard tests, mostly the security requirements of .agents/shared/DASHBOARD.md.

Every test runs in a throw-away HOME. No browser is opened and every server is stopped again."""
import contextlib
import io
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
AUG = os.path.join(SRC, "aug.py")
sys.path.insert(0, SRC)

from agents_usage_guard import core, dashboard, installer  # noqa: E402
from agents_usage_guard.providers import claude as provider  # noqa: E402

PAGE = os.path.join(SRC, "agents_usage_guard", "data", "dashboard.html")
# True once core has one warn level per window; the dashboard follows whichever the hooks use
PER_WINDOW = "warn_5h" in core.DEFAULT_AGENT
WARN_5H = "warn_5h" if PER_WINDOW else "warn"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def usage(five, seven):
    def iso_in(**kw):
        return (datetime.now(timezone.utc) + timedelta(**kw)).isoformat()
    return json.dumps({"five_hour_pct": five, "seven_day_pct": seven, "source": "test",
                       "observed_at": time.time(),
                       "five_hour_resets_at": iso_in(hours=2), "seven_day_resets_at": iso_in(days=3)})


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        h = self.home = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        self.state = os.path.join(h, ".agents-usage-guard")
        self.config = os.path.join(self.state, "config.json")
        self.settings_path = os.path.join(h, ".claude", "settings.json")
        os.makedirs(os.path.join(h, ".claude"))
        patcher = mock.patch.dict(os.environ, {
            "HOME": h, "USERPROFILE": h, "LOCALAPPDATA": os.path.join(h, "la"),
            "APPDATA": os.path.join(h, "ap"), "XDG_CONFIG_HOME": os.path.join(h, "xdg")})
        patcher.start()
        self.addCleanup(patcher.stop)
        for k in ("AGENTS_USAGE_GUARD_HOME", "AGENTS_USAGE_GUARD_OFF", "AGENTS_USAGE_GUARD_FAKE",
                  "CLAUDE_GUARD_OFF", "USAGE_GUARD_FAKE", "CLAUDE_CODE_ORGANIZATION_UUID",
                  "CLAUDE_CODE_ENTRYPOINT"):
            os.environ.pop(k, None)
        browser = mock.patch.object(dashboard.webbrowser, "open")
        self.browser = browser.start()
        self.addCleanup(browser.stop)
        self.port = free_port()

    def write(self, path, obj):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f)

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def enable(self, **extra):
        cfg = {"dashboard_enabled": True, "dashboard": {"port": self.port}}
        cfg.update(extra)
        self.write(self.config, cfg)

    def start(self, **constants):
        constants.setdefault("CHECK_SECONDS", 0.05)
        for name, value in constants.items():
            p = mock.patch.object(dashboard, name, value)
            p.start()
            self.addCleanup(p.stop)
        server = dashboard.create_server()
        thread = threading.Thread(target=dashboard.run, args=(server,), daemon=True)
        thread.start()

        def stop():
            server.stopping = True
            thread.join(10)
            self.assertFalse(thread.is_alive(), "server did not stop")

        self.addCleanup(stop)
        self.server, self.thread = server, thread
        return server


class Api(Base):
    def setUp(self):
        super().setUp()
        self.enable()
        self.start()

    def request(self, method, path, body=None, headers=None, token=True, host=None, raw=None,
                content_type="application/json"):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            conn.putheader("Host", host or f"127.0.0.1:{self.server.server_port}")
            if token:
                conn.putheader(dashboard.TOKEN_HEADER, self.server.token if token is True else token)
            data = raw if raw is not None else (None if body is None else json.dumps(body).encode())
            for k, v in (headers or {}).items():
                conn.putheader(k, v)
            if data is not None:
                if content_type:
                    conn.putheader("Content-Type", content_type)
                if not headers or "Content-Length" not in headers:
                    conn.putheader("Content-Length", str(len(data)))
            conn.endheaders(data)
            reply = conn.getresponse()
            payload = reply.read()
            if reply.headers.get_content_type() == "application/json":
                payload = json.loads(payload)
            return reply.status, payload, reply.headers
        finally:
            conn.close()

    def get(self, path, **kw):
        return self.request("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.request("POST", path, {} if body is None and "raw" not in kw else body, **kw)


class SwitchTests(Base):
    def test_off_by_default_and_only_literal_true_turns_it_on(self):
        self.assertFalse(dashboard.is_enabled())
        for value in ("true", 1, "on", None, [True], False):
            self.write(self.config, {"dashboard_enabled": value})
            self.assertFalse(dashboard.is_enabled(), repr(value))
        self.write(self.config, {"dashboard_enabled": True})
        self.assertTrue(dashboard.is_enabled())

    def test_set_enabled_keeps_unknown_keys(self):
        self.write(self.config, {"mine": {"a": 1}, "agents": {"claude": {"stop_5h": 42, "extra": 2}}})
        self.assertTrue(dashboard.set_enabled(True))
        raw = self.read(self.config)
        self.assertEqual((raw["mine"], raw["agents"]["claude"]), ({"a": 1}, {"stop_5h": 42, "extra": 2}))
        self.assertTrue(dashboard.is_enabled())
        self.assertTrue(dashboard.set_enabled(False))
        self.assertFalse(dashboard.is_enabled())

    def test_broken_config_is_not_overwritten(self):
        os.makedirs(self.state)
        with open(self.config, "w") as f:
            f.write("{broken")
        self.assertFalse(dashboard.set_enabled(True))
        with open(self.config) as f:
            self.assertEqual(f.read(), "{broken")

    def test_serve_refuses_while_off(self):
        with mock.patch.object(dashboard, "create_server") as create, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(dashboard.serve(), 1)
        create.assert_not_called()
        self.browser.assert_not_called()
        self.assertFalse(os.path.exists(self.state))


class LifeTests(Base):
    def test_switching_off_stops_a_running_server_and_removes_its_files(self):
        self.enable()
        server = self.start()
        for name in ("dashboard_token", "dashboard.json"):
            self.assertTrue(os.path.exists(os.path.join(self.state, name)))
        dashboard.set_enabled(False)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        for name in ("dashboard_token", "dashboard.json"):
            self.assertFalse(os.path.exists(os.path.join(self.state, name)))
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", server.server_port), timeout=1).close()

    def test_idle_stop(self):
        self.enable()
        self.start(IDLE_SECONDS=0.3)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_status_polling_does_not_keep_it_alive(self):
        self.enable()
        server = self.start(IDLE_SECONDS=0.5)
        deadline = time.monotonic() + 5
        while self.thread.is_alive() and time.monotonic() < deadline:
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
            try:
                conn.request("GET", "/api/status", headers={dashboard.TOKEN_HEADER: server.token})
                conn.getresponse().read()
            except OSError:
                break
            finally:
                conn.close()
            time.sleep(0.05)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    @unittest.skipUnless(hasattr(socket, "SO_REUSEPORT"), "no SO_REUSEPORT here")
    def test_port_is_not_shared_with_a_reuseport_socket(self):
        self.enable()
        with socket.socket() as other:
            other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            other.bind(("127.0.0.1", self.port))
            other.listen()
            self.assertNotEqual(self.start().server_port, self.port)

    def test_busy_port_moves_to_the_next(self):
        self.enable()
        with socket.socket() as other:
            other.bind(("127.0.0.1", self.port))
            other.listen()
            server = self.start()
            self.assertGreater(server.server_port, self.port)
            self.assertLess(server.server_port, self.port + 100)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        self.assertEqual(self.read(os.path.join(self.state, "dashboard.json"))["port"], server.server_port)

    def test_bad_port_setting_uses_the_default(self):
        for bad in (True, 0, 70000, "80", None):
            self.write(self.config, {"dashboard": {"port": bad}})
            self.assertEqual(dashboard._preferred_port(), 47615)

    @unittest.skipIf(os.name == "nt", "Windows permissions come from the profile folder")
    def test_token_file_is_owner_only(self):
        self.enable()
        self.start()
        mode = os.stat(os.path.join(self.state, "dashboard_token")).st_mode
        self.assertEqual(stat.S_IMODE(mode), 0o600)

    def test_the_launch_code_is_never_on_the_browser_command_line(self):
        self.enable()
        seen = []

        def browser(url):
            path = urllib.request.url2pathname(url[len("file:"):])
            with open(path, encoding="ascii") as f:
                seen.append((url, f.read(), stat.S_IMODE(os.stat(path).st_mode)))

        self.browser.side_effect = browser
        out = io.StringIO()
        with mock.patch.object(dashboard, "IDLE_SECONDS", 0.2), mock.patch.object(dashboard, "CHECK_SECONDS", 0.05), \
                contextlib.redirect_stdout(out):
            self.assertEqual(dashboard.serve(), 0)
        url, page, mode = seen[0]
        self.assertTrue(url.startswith("file:"), url)
        self.assertTrue(url.endswith("/dashboard_open.html"), url)
        self.assertNotIn("#", url)
        link = out.getvalue().split("Dashboard: ")[1].split()[0]
        self.assertRegex(link, rf"^http://127\.0\.0\.1:{self.port}/#c=[\w-]{{20,}}$")
        self.assertIn(f'location.replace("{link}")', page)
        self.assertNotIn(link.split("#c=")[1], url)
        if os.name != "nt":
            self.assertEqual(mode, 0o600)
        self.assertFalse(os.path.exists(os.path.join(self.state, "dashboard_open.html")))

    def test_dripping_listener_cannot_hold_the_launch(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(16)
        self.addCleanup(listener.close)
        done = threading.Event()
        self.addCleanup(done.set)

        def drip(client):
            try:
                client.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n")
                while not done.wait(0.5):
                    client.sendall(b" ")
            except OSError:
                pass
            finally:
                client.close()

        def serve():
            try:
                while True:
                    threading.Thread(target=drip, args=(listener.accept()[0],), daemon=True).start()
            except OSError:
                pass

        threading.Thread(target=serve, daemon=True).start()
        start = time.monotonic()
        self.assertIsNone(self.ask(listener))
        self.assertLess(time.monotonic() - start, 10)

    def ask(self, listener):
        try:
            return dashboard._ask_for_code(listener.getsockname()[1], "stale-value-for-this-test")
        except Exception:
            return None                     # _running_url treats any failure as no dashboard

    def test_other_listener_on_a_stale_port_gets_no_token_and_is_not_believed(self):
        seen = []

        class Squatter(BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append(str(self.headers) + self.rfile.read(int(self.headers["Content-Length"])).decode())
                body = json.dumps(self.server.answer).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        other = HTTPServer(("127.0.0.1", 0), Squatter)
        thread = threading.Thread(target=other.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        secret = "stale-value-for-this-test"
        self.write(os.path.join(self.state, "dashboard.json"), {"port": other.server_port, "pid": 1})
        with open(os.path.join(self.state, "dashboard_token"), "w") as f:
            f.write(secret)
        for answer in ({"code": "abc"}, {"code": "abc", "proof": "0" * 64}, {"code": 'a"<x', "proof": "0"}, []):
            other.answer = answer
            self.assertIsNone(dashboard._running_url(), answer)
        self.assertEqual(len(seen), 4)
        self.assertNotIn(secret, "".join(seen))
        # even with a right proof, a code that is not plain text is refused
        with mock.patch.object(dashboard.hmac, "compare_digest", return_value=True):
            other.answer = {"code": 'a"<x', "proof": "0"}
            self.assertIsNone(dashboard._running_url())

    def test_slow_drip_is_cut_and_a_second_launch_still_finds_the_server(self):
        self.enable()
        server = self.start(REQUEST_TIMEOUT=1.5, MAX_CONNECTIONS=4)
        stop = threading.Event()
        socks = [socket.create_connection(("127.0.0.1", server.server_port), timeout=5) for _ in range(4)]

        def drip():
            while not stop.wait(0.1):
                for s in socks:
                    try:
                        s.sendall(b"G")
                    except OSError:
                        pass

        dripper = threading.Thread(target=drip, daemon=True)
        dripper.start()
        try:
            started = time.monotonic()
            self.assertIsNotNone(dashboard._running_url())
            self.assertLess(time.monotonic() - started, 5)
            for s in socks:
                try:
                    self.assertNotIn(b" 200 ", s.recv(4096))
                except ConnectionError:
                    pass
        finally:
            stop.set()
            dripper.join(5)
            for s in socks:
                s.close()

    def test_second_launch_reuses_the_running_server(self):
        self.enable()
        server = self.start()
        out = io.StringIO()
        with mock.patch.object(dashboard, "create_server") as create, contextlib.redirect_stdout(out):
            self.assertEqual(dashboard.serve(open_browser=False), 0)
        create.assert_not_called()
        self.browser.assert_not_called()
        self.assertTrue(server.use_code(out.getvalue().split("#c=")[1].strip()))
        with open(os.path.join(self.state, "dashboard_token")) as f:
            self.assertEqual(f.read(), server.token)

    def test_stale_files_are_not_mistaken_for_a_running_server(self):
        self.write(os.path.join(self.state, "dashboard.json"), {"port": self.port, "pid": os.getpid()})
        with open(os.path.join(self.state, "dashboard_token"), "w") as f:
            f.write("old")
        self.assertIsNone(dashboard._running_url())

    def test_silent_connection_is_dropped(self):
        self.enable()
        server = self.start(REQUEST_TIMEOUT=0.3)
        with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as s:
            s.sendall(b"POST /api/stop HTTP/1.1\r\n")
            self.assertNotIn(b" 200 ", s.recv(4096))
        self.assertFalse(server.stopping)


class SourceTests(Api):
    def test_rebinding_is_refused_everywhere(self):
        port = self.server.server_port
        for host in ("evil.example", f"evil.example:{port}", "127.0.0.1", f"127.0.0.1:{port + 1}",
                     f"127.0.0.1.evil.example:{port}"):
            for path in ("/", "/api/status"):
                self.assertEqual(self.get(path, host=host)[0], 403, host)
        self.assertEqual(self.get("/api/status", host=f"localhost:{port}")[0], 200)
        self.assertEqual(self.get("/", headers={"Host": "evil.example"})[0], 403)   # two Host headers

    def test_foreign_origin_and_cross_site_are_refused(self):
        for headers in ({"Origin": "http://evil.example"}, {"Origin": "null"},
                        {"Origin": "http://127.0.0.1:1"}, {"Sec-Fetch-Site": "cross-site"},
                        {"Sec-Fetch-Site": "same-site"}):
            self.assertEqual(self.post("/api/guard", {"on": False}, headers=headers)[0], 403, headers)
            self.assertEqual(self.get("/", headers=headers)[0], 403, headers)
        self.assertFalse(os.path.exists(os.path.join(self.state, "override")))
        ok = {"Origin": f"http://127.0.0.1:{self.server.server_port}", "Sec-Fetch-Site": "same-origin"}
        self.assertEqual(self.get("/api/status", headers=ok)[0], 200)

    def test_missing_or_wrong_token(self):
        for path, (method, _, _) in dashboard.ROUTES.items():
            if path in ("/api/session", "/api/launch"):   # proven otherwise, tested below
                continue
            for token in (False, "wrong", self.server.token + "x", "\xe9"):
                body = {} if method == "POST" else None
                self.assertEqual(self.request(method, path, body, token=token)[0], 401, (path, token))
        self.assertFalse(self.server.stopping)

    def test_only_a_whole_window_may_open_the_page_from_elsewhere(self):
        redirect = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
        self.assertEqual(self.get("/", headers=redirect, token=False)[0], 200)
        self.assertEqual(self.get("/api/status", headers=redirect)[0], 403)
        self.assertEqual(self.post("/api/guard", {"on": False}, headers=redirect)[0], 403)
        for change in ({"Sec-Fetch-Dest": "iframe"}, {"Sec-Fetch-Mode": "no-cors"}):
            self.assertEqual(self.get("/", headers=dict(redirect, **change))[0], 403, change)

    def test_launch_needs_proof_of_the_token_for_this_port(self):
        port, token = self.server.server_port, self.server.token
        for nonce, proof in (("n1", "0" * 64), ("n1", dashboard._proof(token, "ask", port + 1, "n1")),
                             ("n1", dashboard._proof("wrong", "ask", port, "n1")), ("a|b", "x"), (1, "x")):
            self.assertEqual(self.post("/api/launch", {"nonce": nonce, "proof": proof}, token=False)[0], 401)
        self.assertEqual(self.post("/api/launch", {})[0], 400)         # the token header is not a proof
        self.assertFalse(self.server.codes)
        good = {"nonce": "n1", "proof": dashboard._proof(token, "ask", port, "n1")}
        status, body, _ = self.post("/api/launch", good, token=False)
        self.assertEqual(status, 200)
        self.assertEqual(body["proof"], dashboard._proof(token, "reply", port, "n1", body["code"]))

    def test_no_cors_and_safe_headers(self):
        for status, _, headers in (self.get("/"), self.get("/api/status"), self.get("/nothing"),
                                   self.request("OPTIONS", "/api/guard", headers={"Origin": "http://evil.example"})):
            self.assertFalse([k for k in headers if k.lower().startswith("access-control")])
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_no_path_reaches_the_file_system(self):
        for path in ("/../config.json", "/%2e%2e/config.json", "/api/../../config.json", "/dashboard.html",
                     "/api/status/x", "/dashboard_token", "http://evil.example/api/status", "/api/status%00"):
            status, body, _ = self.get(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(body, {"error": "Not found."})
        self.assertEqual(self.get("/api/status?token=" + self.server.token)[0], 404)
        self.assertEqual(self.get("/?c=1")[0], 404)

    def test_state_changes_need_post_and_json(self):
        self.assertEqual(self.get("/api/guard")[0], 405)
        self.assertEqual(self.get("/api/stop")[0], 405)
        self.assertEqual(self.request("PUT", "/api/guard", {"on": False})[0], 501)
        for kind in ("text/plain", "application/x-www-form-urlencoded", None):
            self.assertEqual(self.post("/api/guard", {"on": False}, content_type=kind)[0], 415, kind)
        self.assertFalse(os.path.exists(os.path.join(self.state, "override")))

    def test_body_limits(self):
        status = self.post("/api/guard", raw=b"x" * 100, headers={"Content-Length": "10000000"})[0]
        self.assertEqual(status, 413)
        self.assertEqual(self.post("/api/guard", raw=b"x" * 20000)[0], 413)
        self.assertEqual(self.post("/api/guard", raw=b"{}", headers={"Content-Length": "-1"})[0], 400)
        self.assertEqual(self.post("/api/guard", raw=b"{}", headers={"Transfer-Encoding": "chunked"})[0], 400)
        self.assertEqual(self.request("POST", "/api/guard")[0], 415)
        self.assertEqual(self.request("POST", "/api/guard", headers={"Content-Type": "application/json"})[0], 411)
        for raw in (b"not json", b"[1]", b"\xff", b"[" * 4000, b'{"on": NaN}'):
            self.assertEqual(self.post("/api/guard", raw=raw)[0], 400, raw[:20])


class SessionTests(Api):
    def test_launch_code_works_once_and_token_is_not_in_the_page(self):
        status, page, _ = self.get("/", token=False)
        self.assertEqual(status, 200)
        self.assertNotIn(self.server.token.encode(), page)
        self.assertNotIn(b"__NONCE__", page)
        code = self.server.url().split("#c=")[1]
        self.assertEqual(self.post("/api/session", {"code": "no"}, token=False)[0], 401)
        status, body, _ = self.post("/api/session", {"code": code}, token=False)
        self.assertEqual((status, body), (200, {"token": self.server.token}))
        status, body, _ = self.post("/api/session", {"code": code}, token=False)
        self.assertEqual(status, 401)
        self.assertNotIn("aug dashboard", body["error"])   # the page adds that itself, once
        for bad in (1, None, ["a"]):
            self.assertEqual(self.post("/api/session", {"code": bad}, token=False)[0], 401)

    def test_launch_code_expires(self):
        with mock.patch.object(dashboard, "CODE_SECONDS", -1):
            code = self.server.new_code()
        self.assertEqual(self.post("/api/session", {"code": code}, token=False)[0], 401)

    def test_switched_off_answers_503_and_stops(self):
        with mock.patch.object(dashboard, "is_enabled", return_value=False):
            self.assertEqual(self.get("/api/status")[0], 503)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())

    def test_stop_button(self):
        self.assertEqual(self.post("/api/stop")[0], 200)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())


class ControlTests(Api):
    def claude(self):
        return self.get("/api/status")[1]["providers"][0]

    def test_guard_switch_uses_the_override_files(self):
        legacy = os.path.join(self.home, ".claude", "usage-guard", "override")
        status, body, _ = self.post("/api/guard", {"on": False})
        self.assertEqual((status, body["guard"]["on"]), (200, False))
        self.assertTrue(os.path.exists(os.path.join(self.state, "override")))
        os.makedirs(os.path.dirname(legacy))
        open(legacy, "w").close()
        self.assertTrue(self.post("/api/guard", {"on": True})[1]["guard"]["on"])
        self.assertIsNone(core.override_reason())
        for bad in (1, "off", None):
            self.assertEqual(self.post("/api/guard", {"on": bad})[0], 400)
        self.assertEqual(self.post("/api/guard", {"on": True, "x": 1})[0], 400)

    def test_settings_are_saved_and_unknown_keys_kept(self):
        self.enable(mine=1, agents={"claude": {"warn": 55, "extra": "x"}})
        status, body, _ = self.post("/api/config", {
            "warnings": False, "agents": {"claude": {"enabled": False, "stop_5h": 70, WARN_5H: 50.5}}})
        self.assertEqual(status, 200)
        raw = self.read(self.config)
        self.assertEqual(raw["agents"]["claude"],
                         {"warn": 55, "extra": "x", "enabled": False, "stop_5h": 70, WARN_5H: 50.5})
        self.assertEqual((raw["mine"], raw["warnings"], raw["dashboard_enabled"]), (1, False, True))
        self.assertFalse(body["warnings"])
        self.assertEqual(body["providers"][0]["limits"][WARN_5H], 50.5)

    def test_shown_warn_mark_is_the_level_the_hooks_use(self):
        # a per-window value the hooks of this version may not read must not be shown as if they did
        self.enable(agents={"claude": {"warn": 55, "warn_5h": 30}})
        agent = core.load_config()["agents"]["claude"]
        used = agent.get("warn_5h", agent.get("warn"))
        p = self.claude()
        self.assertEqual(p["windows"][0]["warn"], used)
        unused = "warn" if PER_WINDOW else "warn_5h"
        self.assertNotIn(unused, p["limits"])
        self.assertEqual(self.post("/api/config", {"agents": {"claude": {unused: 40}}})[0], 400)
        with mock.patch.object(dashboard, "_hooks_installed", return_value=True):
            for pct, state in ((used - 1, "protected"), (used, "warn")):
                os.environ["AGENTS_USAGE_GUARD_FAKE"] = usage(pct, 1)
                self.assertEqual(self.claude()["state"], state, pct)
        self.post("/api/config", {"warnings": False})
        self.assertEqual([w["warn"] for w in self.claude()["windows"]], [None, None])

    def test_works_with_a_core_that_only_has_per_window_warn_levels(self):
        cfg = core.load_config()
        agent = cfg["agents"]["claude"]
        agent.pop("warn", None)
        agent.update(warn_5h=40, warn_7d=45)
        with mock.patch.object(core, "load_config", return_value=cfg), \
                mock.patch.object(core, "evaluate", return_value=("ok", [])):
            status, body, _ = self.get("/api/status")
            self.assertEqual(status, 200)
            self.assertEqual([w["warn"] for w in body["providers"][0]["windows"]], [40, 45])
            self.assertNotIn("warn", body["providers"][0]["limits"])

    def test_polling_does_not_read_the_sources_every_time(self):
        reading = provider.reading(12, time.time() + 3600, 3, time.time() + 3600, "test", time.time())
        with mock.patch.object(provider, "candidates", return_value=[("test", reading)]) as candidates:
            for _ in range(3):
                self.assertEqual(self.claude()["windows"][0]["pct"], 12)
            self.assertEqual(candidates.call_count, 1)
            self.write(os.path.join(self.state, "cache.json"), {})    # a hook wrote the cache
            self.claude()
            self.assertEqual(candidates.call_count, 2)

    def test_status_leaves_the_hooks_usage_cache_alone(self):
        cache = os.path.join(self.state, "cache.json")
        reading = provider.reading(12, time.time() + 3600, 3, time.time() + 3600, "test", time.time())
        with mock.patch.object(provider, "candidates", return_value=[("test", reading)]):
            self.assertEqual(self.claude()["windows"][0]["pct"], 12)
            self.assertFalse(os.path.exists(cache))
            old = {"claude": {"fetched_at": 0, "org": None, "data": None}}
            self.write(cache, old)
            self.assertEqual(self.claude()["windows"][0]["pct"], 12)
            self.assertEqual(self.read(cache), old)
            provider.get_usage()                       # the hooks still write it
            self.assertNotEqual(self.read(cache), old)

    def test_bad_values_change_nothing(self):
        before = self.read(self.config)
        claude = [{"stop_5h": v} for v in (0, 101, True, "70", None, [1], -5)]
        claude += [{"warn_7d" if not PER_WINDOW else "warn": 50}, {"other": 1}, {"enabled": 1}, {"stop_5h": 50, "stop_7d": 500}, 5]
        bodies = [{"agents": {"claude": c}} for c in claude]
        bodies += [{}, {"agents": {"codex9": {}}}, {"agents": {"../claude": {}}}, {"agents": []},
                   {"warnings": "off"}, {"enabled": False}, {"dashboard_enabled": False},
                   {"warnings": False, "agents": {"claude": {"stop_5h": 0}}}]
        for body in bodies:
            self.assertEqual(self.post("/api/config", body)[0], 400, body)
        for raw in (b'{"agents":{"claude":{"stop_5h":Infinity}}}', b'{"agents":{"claude":{"stop_5h":1e999}}}',
                    b'{"agents":{"claude":{"stop_5h":' + b"9" * 3000 + b"}}}"):
            self.assertEqual(self.post("/api/config", raw=raw)[0], 400)
        self.assertEqual(self.read(self.config), before)

    def test_status_words_when_blind_or_partial(self):
        p = self.claude()
        self.assertEqual(p["state"], "unprotected")
        self.assertIn("hooks are not installed", p["verdict"])
        self.assertEqual([w["pct"] for w in p["windows"]], [None, None])
        with mock.patch.object(dashboard, "_hooks_installed", return_value=True):
            p = self.claude()
            self.assertEqual(p["state"], "unprotected")
            self.assertIn("no live usage source", p["verdict"])
            for five, seven, state in ((10, 10, "protected"), (65, 10, "warn"), (90, 10, "stopped"),
                                       (10, None, "partial")):
                os.environ["AGENTS_USAGE_GUARD_FAKE"] = usage(five, seven)
                self.assertEqual(self.claude()["state"], state, (five, seven))
            open(os.path.join(self.state, "override"), "w").close()
            self.assertEqual(self.claude()["state"], "off")

    def test_every_agent_in_core_gets_a_card(self):
        with mock.patch.object(core, "AGENTS", ("claude", "newone")):
            providers = self.get("/api/status")[1]["providers"]
            self.assertEqual([p["name"] for p in providers], ["claude", "newone"])
            self.assertEqual((providers[1]["state"], providers[1]["can_uninstall"]), ("unprotected", False))
            self.assertEqual(self.post("/api/config", {"agents": {"newone": {"stop_5h": 50}}})[0], 200)
            self.assertEqual(self.get("/api/health")[0], 200)

    def test_health_reads_only(self):
        with mock.patch.object(installer, "run_command") as run:
            status, body, _ = self.get("/api/health")
        run.assert_not_called()
        self.assertEqual(status, 200)
        self.assertIn("no live usage source", " ".join(c["text"] for c in body["checks"]))
        self.assertFalse(os.path.exists(os.path.join(self.state, "cache.json")))


class UninstallTests(Api):
    def setUp(self):
        super().setUp()
        self.write(self.settings_path, {"keep": 1, "hooks": {"PreToolUse": [
            {"hooks": [{"type": "command", "command": '"py" "x/aug.py" hook claude pretool || true'}]},
            {"hooks": [{"type": "command", "command": "other-tool"}]}]}})

    def preview(self, agent="claude", purge=False):
        return self.post("/api/uninstall/preview", {"agent": agent, "purge": purge})

    def confirm(self, token, agent="claude", purge=False):
        return self.post("/api/uninstall", {"agent": agent, "purge": purge, "confirm": token})

    def ours(self):
        return "aug.py" in json.dumps(self.read(self.settings_path))

    def test_preview_changes_nothing_and_confirm_token_is_required_once(self):
        status, body, _ = self.preview()
        self.assertEqual(status, 200)
        self.assertEqual(len(body["removes"]), 1)
        self.assertIn("aug.py", body["removes"][0])
        self.assertTrue(self.ours())
        self.assertEqual(self.confirm("guess")[0], 403)
        self.assertEqual(self.confirm(body["confirm"])[0], 403)    # the wrong guess used it up
        self.assertTrue(self.ours())
        token = self.preview()[1]["confirm"]
        self.assertEqual(self.post("/api/uninstall", {"agent": "claude", "purge": False})[0], 400)
        self.assertEqual(self.confirm(token, purge=True)[0], 403)  # not what was previewed
        token = self.preview()[1]["confirm"]
        self.assertEqual(self.confirm(token)[0], 200)
        self.assertFalse(self.ours())
        self.assertIn("other-tool", json.dumps(self.read(self.settings_path)))
        self.assertTrue(os.path.exists(self.config))
        self.assertEqual(self.confirm(token)[0], 403)

    def test_confirm_token_expires(self):
        with mock.patch.object(dashboard, "CONFIRM_SECONDS", -1):
            token = self.preview()[1]["confirm"]
        self.assertEqual(self.confirm(token)[0], 403)
        self.assertTrue(self.ours())

    def test_bad_requests(self):
        for agent, purge in (("nobody", False), ("claude", "yes"), ("../x", False), (1, False)):
            self.assertEqual(self.preview(agent, purge)[0], 400, (agent, purge))

    def test_invalid_settings_are_left_alone(self):
        with open(self.settings_path, "w") as f:
            f.write("{broken")
        self.assertEqual(self.preview()[0], 409)

    def test_purge_everything_stops_the_server(self):
        token = self.preview("all", True)[1]["confirm"]
        self.assertEqual(self.confirm(token, "all", True)[0], 200)
        self.thread.join(5)
        self.assertFalse(self.thread.is_alive())
        self.assertFalse(os.path.exists(self.state))
        self.assertFalse(self.ours())


class PackagingTests(Base):
    def test_page_is_small_and_self_contained(self):
        self.assertLess(os.path.getsize(PAGE), 50 * 1024)
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()
        for banned in ("innerHTML", "http://", "https://", "<link", " src=", " style=", "eval("):
            self.assertNotIn(banned, page)
        self.assertIn("document.hidden", page)

    def test_installer_copies_the_page(self):
        installer.copy_app()
        self.assertTrue(os.path.isfile(os.path.join(installer.app_dir(), "agents_usage_guard", "data",
                                                    "dashboard.html")))

    def test_hook_path_never_imports_the_dashboard(self):
        code = ("import runpy, sys\nsys.argv = ['aug.py', 'hook', 'claude', 'pretool']\n"
                "try:\n    runpy.run_path(sys.argv_path, run_name='__main__')\nexcept SystemExit:\n    pass\n"
                "print([m for m in sys.modules if m.endswith(('dashboard', 'http.server'))])")
        code = f"import sys; sys.path.insert(0, {SRC!r}); sys.argv_path = {AUG!r}\n" + code
        env = dict(os.environ, AGENTS_USAGE_GUARD_FAKE=usage(10, 10))
        p = subprocess.run([sys.executable, "-I", "-c", code], input='{"tool_name": "Bash"}',
                           capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "[]"), p.stderr)


class CliWiringTests(Base):
    def test_switch_and_open(self):
        from agents_usage_guard import cli
        env = {"AGENTS_USAGE_GUARD_HOME": self.state}
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(dashboard.is_enabled())
            self.assertEqual(cli.main(["dashboard"]), 1)        # off: it refuses to start
            self.assertEqual(cli.main(["dashboard", "on"]), 0)
            self.assertTrue(dashboard.is_enabled())
            with mock.patch.object(dashboard, "serve", return_value=0) as serve:
                self.assertEqual(cli.main(["dashboard"]), 0)
            serve.assert_called_once_with()
            self.assertEqual(cli.main(["dashboard", "off"]), 0)
            self.assertFalse(dashboard.is_enabled())
            with mock.patch.object(dashboard, "set_enabled", return_value=False):
                self.assertEqual(cli.main(["dashboard", "on"]), 1)


if __name__ == "__main__":
    unittest.main()
