import http.server
import io
import json
import sys
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import usage_helper as uh

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"
NOW = datetime(2026, 11, 1, 20, 0, tzinfo=timezone.utc).timestamp()


def load(name):
    return json.loads((FIXTURES / name).read_text())


def args(**overrides):
    values = {
        "fake": False,
        "dry_run": True,
        "once": True,
        "port": None,
        "base_url": "http://127.0.0.1:8317",
        "quota_interval": 300,
        "send_interval": 60,
        "verbose": False,
    }
    values.update(overrides)
    return uh.argparse.Namespace(**values)


def wrapped(body, status=200, header=None):
    return {"status_code": status, "header": header or {}, "body": json.dumps(body)}


_NO_QUEUE = object()


class Scripted:
    def __init__(self, credentials, queue=_NO_QUEUE, responses=None):
        self.credentials = credentials
        self.queue = [] if queue is _NO_QUEUE else queue
        self.responses = {} if responses is None else responses
        self.cred_calls = 0
        self.queue_calls = 0
        self.api_calls = []

    def get_credentials(self):
        self.cred_calls += 1
        if isinstance(self.credentials, Exception):
            raise self.credentials
        return self.credentials

    def usage_queue(self, count=100):
        self.queue_calls += 1
        self.last_count = count
        if isinstance(self.queue, Exception):
            raise self.queue
        return self.queue

    def api_call(self, auth_index, method, url, header, data=None):
        self.api_calls.append(
            {"auth_index": auth_index, "method": method, "url": url, "header": dict(header), "data": data}
        )
        result = self.responses[auth_index]
        # A list answers successive calls, one item each (Antigravity tries several hosts).
        if isinstance(result, list):
            result = result.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class Clock:
    def __init__(self, start=1_000_000.0):
        self.t = start

    def __call__(self):
        return self.t

    def sleep(self, dt):
        self.t += dt


class FakePort:
    def __init__(self, chunks=None, fail_write=False):
        self.writes = []
        self.chunks = list(chunks or [])
        self.closed = False
        self.fail_write = fail_write

    def write(self, data):
        if self.fail_write:
            raise uh.PortError("unplugged")
        self.writes.append(data)

    def read(self, _n):
        if self.chunks:
            return self.chunks.pop(0)
        return b""

    def close(self):
        self.closed = True


class UsageHelperTests(unittest.TestCase):
    def test_a_fake_does_not_touch_keychain_or_import_serial(self):
        self.assertNotIn("serial", sys.modules)
        buf = io.StringIO()
        with patch("usage_helper.subprocess.run", side_effect=AssertionError("keychain")):
            with patch("sys.stdout", buf):
                code = uh.main(["--fake", "--dry-run", "--once"])
        self.assertEqual(code, 0)
        line = buf.getvalue()
        self.assertTrue(line.endswith("\n"))
        self.assertNotIn(" ", line)
        payload = json.loads(line)
        self.assertEqual(payload["v"], 1)
        self.assertEqual(
            [item["p"] for item in payload["accounts"]],
            ["claude", "claude", "codex", "antigravity", "antigravity"],
        )
        self.assertEqual(
            [item["label"] for item in payload["accounts"]], ["personal", "work", "main", "google", "google"]
        )
        self.assertEqual([item.get("g") for item in payload["accounts"][3:]], ["Gemini", "Claude+GPT"])
        self.assertTrue(payload["accounts"][1]["last"])
        for item in payload["accounts"]:
            self.assertGreater(item["h5"]["reset"], payload["now"])
            self.assertGreater(item["wk"]["reset"], payload["now"])
            self.assertGreaterEqual(item["h5"]["left"], 0)
            self.assertLessEqual(item["h5"]["left"], 100)

    def test_frame_timezone(self):
        from types import SimpleNamespace
        for offset in (3600, -18000, 0):
            with patch("usage_helper.time.localtime", return_value=SimpleNamespace(tm_gmtoff=offset)):
                payload = json.loads(uh.render_line([], NOW, False, None))
            self.assertEqual(payload["tz"], offset)

    def test_fake_numbers_drift(self):
        first = uh.fake_accounts(1_700_000_000)
        second = uh.fake_accounts(1_700_000_030)
        self.assertEqual(len(first), 4)
        self.assertNotEqual(first["c0ffee01work0001"].h5.left, second["c0ffee01work0001"].h5.left)

    def test_credentials_fixture_statuses(self):
        accounts = uh.accounts_from_credentials(load("credentials.json"), NOW)
        by_id = {item.auth_index: item for item in accounts}
        self.assertEqual(
            set(by_id),
            {
                "aaaa1111claudework",
                "bbbb2222claudecold",
                "dddd4444codexmain0",
                "eeee5555codexsignin",
                "abcd7777codexerror",
            },
        )
        self.assertEqual(by_id["aaaa1111claudework"].label, "work")
        self.assertEqual(by_id["aaaa1111claudework"].cred_status, "ok")
        cool = by_id["bbbb2222claudecold"]
        self.assertEqual(cool.label, "cool.person")
        self.assertEqual(cool.cred_status, "cooldown")
        self.assertEqual(cool.cred_retry, int(uh.parse_time("2026-11-02T03:00:00Z")))
        self.assertEqual(by_id["dddd4444codexmain0"].chatgpt_account_id, "acct_123")
        self.assertEqual(by_id["eeee5555codexsignin"].cred_status, "signin")
        self.assertEqual(by_id["eeee5555codexsignin"].label, "reauth-user")
        self.assertEqual(by_id["abcd7777codexerror"].provider, "codex")
        self.assertEqual(by_id["abcd7777codexerror"].cred_status, "error")

        self.assertEqual(uh.credential_status({"status": "error"}, NOW), ("ok", None))
        past = {"unavailable": True, "next_retry_after": "2020-01-01T00:00:00Z"}
        self.assertEqual(uh.credential_status(past, NOW), ("ok", None))
        self.assertEqual(uh.make_label({"label": "personal-account-name"}), "personal-acc")
        self.assertEqual(uh.make_label({"email": "a.b@example.com"}), "a.b")
        # A note set in CLIProxyAPI's panel wins over the email-based label.
        both = {"note": " work laptop ", "label": "me@example.com", "email": "me@example.com"}
        self.assertEqual(uh.make_label(both), "work-laptop")
        self.assertEqual(uh.make_label({"note": "", "label": "me@example.com"}), "me")

    def test_claude_fixture(self):
        body = load("claude_usage.json")
        h5, wk = uh.parse_claude_usage(body)
        self.assertEqual(h5.left, 73)
        self.assertEqual(h5.reset, int(uh.parse_time("2026-11-02T01:00:00Z")))
        self.assertEqual(wk.left, 55)
        self.assertEqual(wk.reset, int(uh.parse_time("2026-11-08T00:00:00Z")))

        body["seven_day"]["utilization"] = 140
        body["five_hour"] = None
        h5, wk = uh.parse_claude_usage(body)
        self.assertIsNone(h5)
        self.assertEqual(wk.left, 0)

        code, parsed, _header = uh._unwrap_body(load("api_call_200.json"))
        self.assertEqual(code, 200)
        h5, wk = uh.parse_claude_usage(parsed)
        self.assertEqual(h5.left, 73)
        self.assertIsNone(h5.reset)
        self.assertIsNone(wk)

    def test_codex_fixtures_and_window_length(self):
        h5, wk = uh.parse_codex_usage(load("codex_usage.json"))
        self.assertEqual((h5.left, h5.reset), (88, 1793586000))
        self.assertEqual((wk.left, wk.reset), (41, 1794100000))

        h5, wk = uh.parse_codex_usage(load("codex_usage_weekly_primary.json"))
        self.assertEqual((h5.left, h5.reset), (88, 1793586000))
        self.assertEqual((wk.left, wk.reset), (40, 1794000000))

        exactly = {
            "rate_limit": {
                "primary_window": {"used_percent": 10, "limit_window_seconds": 6 * 3600, "reset_at": 50},
                "secondary_window": {"used_percent": 20, "limit_window_seconds": 6 * 3600 + 1, "reset_at": 50},
            }
        }
        h5, wk = uh.parse_codex_usage(exactly)
        self.assertEqual(h5.left, 90)
        self.assertIsNone(wk)

        week = {
            "rate_limit": {
                "primary_window": {"used_percent": 10, "limit_window_seconds": 6 * 86400, "reset_at": 50},
                "secondary_window": {"used_percent": 20, "limit_window_seconds": 6 * 86400 - 1, "reset_at": 50},
            }
        }
        h5, wk = uh.parse_codex_usage(week)
        self.assertIsNone(h5)
        self.assertEqual(wk.left, 90)

    def test_retry_after_and_backoff_cap(self):
        header = load("api_call_429.json")["header"]
        self.assertEqual(uh.retry_after_seconds(header, NOW), 120)
        later = uh.retry_after_seconds({"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}, 0)
        self.assertIsNotNone(later)

        account = uh.Account("abcdef0123456789", "claude", "work", delay=300)
        account.h5 = uh.Window(70, 123)
        helper = uh.Helper(args(), client=Scripted({"files": []}), clock=lambda: NOW)
        helper._backoff(account, NOW, 5000)
        self.assertEqual(account.delay, 5000)
        self.assertEqual(account.h5.left, 70)
        helper._backoff(account, NOW, None)
        self.assertEqual(account.delay, uh.MAX_BACKOFF)
        helper._backoff(account, NOW, 10)
        self.assertEqual(account.delay, uh.MAX_BACKOFF)

    def test_render_sort_omit_cap(self):
        accounts = [
            uh.Account("zzzzzzzzcodex", "codex", "aaa", cred_status="cooldown", cred_retry=111, h5=uh.Window(88, None)),
            uh.Account("yyyyyyyyclaude", "claude", "zzz", cred_status="ok", wk=uh.Window(40, 222)),
        ]
        line = uh.render_line(accounts, NOW, False, "yyyyyyyyclaude")
        self.assertLessEqual(len(line.encode()), 2000)
        self.assertTrue(line.endswith("\n"))
        self.assertNotIn(" ", line)
        payload = json.loads(line)
        self.assertEqual([item["p"] for item in payload["accounts"]], ["claude", "codex"])
        claude, codex = payload["accounts"]
        self.assertEqual(claude["id"], "yyyyyyyy")
        self.assertNotIn("h5", claude)
        self.assertEqual(claude["wk"], {"left": 40, "reset": 222})
        self.assertTrue(claude["last"])
        self.assertNotIn("reset", codex["h5"])
        self.assertNotIn("wk", codex)
        self.assertEqual(codex["st"], "cooldown")
        self.assertEqual(codex["retry"], 111)
        self.assertNotIn("last", codex)

        many = [
            uh.Account(
                f"{index:08d}xxxxxxxx",
                "claude",
                f"m{index:02d}",
                h5=uh.Window(50, 1_793_590_000),
                wk=uh.Window(50, 1_794_000_000),
            )
            for index in range(30)
        ]
        capped = uh.render_line(many, NOW, False, None)
        self.assertLessEqual(len(capped.encode()), 2000)
        labels = [item["label"] for item in json.loads(capped)["accounts"]]
        self.assertEqual(labels, sorted(labels))
        self.assertNotIn("m29", labels)
        self.assertIn("m00", labels)

    def test_integration_cycle(self):
        credentials = load("credentials.json")
        queue = [
            {
                "timestamp": "2026-11-01T11:00:00Z",
                "auth_index": "dddd4444codexmain0",
                "api_key": "sk-older-do-not-log",
            },
            {
                "timestamp": "2026-11-01T11:30:00Z",
                "auth_index": "aaaa1111claudework",
                "api_key": "sk-newer-do-not-log",
            },
            {"auth_index": "abcd7777codexerror"},
        ]
        client = Scripted(
            credentials,
            queue,
            {
                "aaaa1111claudework": wrapped(load("claude_usage.json")),
                "bbbb2222claudecold": load("api_call_429.json"),
                "dddd4444codexmain0": wrapped(load("codex_usage_weekly_primary.json")),
                "eeee5555codexsignin": load("api_call_401.json"),
                "abcd7777codexerror": wrapped(load("codex_usage.json")),
            },
        )
        buf = io.StringIO()
        helper = uh.Helper(args(), client=client, clock=lambda: NOW, stdout=buf)
        with self.assertLogs("esp-ai-usage", level="DEBUG") as logs:
            helper.run()
        text = "\n".join(logs.output)
        self.assertNotIn("sk-", text)
        self.assertNotIn("$TOKEN$", text)
        self.assertNotIn("example.com", text)
        self.assertNotIn("utilization", text)
        self.assertNotIn("rate_limited", text)

        self.assertEqual(client.cred_calls, 1)
        self.assertEqual(client.queue_calls, 1)
        self.assertEqual(client.last_count, 100)
        self.assertEqual(
            {call["auth_index"] for call in client.api_calls},
            set(client.responses),
        )
        by_index = {call["auth_index"]: call for call in client.api_calls}
        self.assertEqual(by_index["aaaa1111claudework"]["url"], uh.CLAUDE_USAGE_URL)
        self.assertEqual(by_index["aaaa1111claudework"]["header"]["anthropic-beta"], "oauth-2025-04-20")
        self.assertEqual(by_index["aaaa1111claudework"]["header"]["User-Agent"], uh.CLAUDE_USER_AGENT)
        self.assertEqual(by_index["aaaa1111claudework"]["header"]["Authorization"], "Bearer $TOKEN$")
        self.assertNotIn("ChatGPT-Account-Id", by_index["abcd7777codexerror"]["header"])
        self.assertEqual(by_index["dddd4444codexmain0"]["url"], uh.CODEX_USAGE_URL)
        self.assertEqual(by_index["dddd4444codexmain0"]["header"]["ChatGPT-Account-Id"], "acct_123")
        self.assertEqual(by_index["dddd4444codexmain0"]["header"]["User-Agent"], uh.CODEX_USER_AGENT)

        payload = json.loads(buf.getvalue())
        self.assertEqual(
            [(item["id"], item["label"], item["st"]) for item in payload["accounts"]],
            [
                ("bbbb2222", "cool.person", "cooldown"),
                ("aaaa1111", "work", "ok"),
                ("abcd7777", "broken", "error"),
                ("dddd4444", "main", "ok"),
                ("eeee5555", "reauth-user", "signin"),
            ],
        )
        cool, work, broken, main, reauth = payload["accounts"]
        self.assertEqual(cool["retry"], int(uh.parse_time("2026-11-02T03:00:00Z")))
        self.assertNotIn("h5", cool)
        self.assertNotIn("wk", cool)
        self.assertEqual(work["h5"]["left"], 73)
        self.assertEqual(work["wk"]["left"], 55)
        self.assertTrue(work["last"])
        self.assertNotIn("last", main)
        self.assertEqual(main["h5"]["left"], 88)
        self.assertEqual(main["wk"]["left"], 40)
        self.assertEqual(broken["h5"]["left"], 88)
        self.assertEqual(broken["wk"]["left"], 41)
        self.assertNotIn("h5", reauth)
        self.assertEqual(helper.accounts["bbbb2222claudecold"].delay, 600)
        self.assertIsNone(helper.accounts["bbbb2222claudecold"].fetched_at)

    def test_backoff_keeps_numbers_and_honors_retry_after(self):
        account_id = "aaaa1111claudework"
        credentials = {"files": [load("credentials.json")["files"][0]]}
        client = Scripted(credentials, [], {account_id: wrapped(load("claude_usage.json"))})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        left = helper.accounts[account_id].h5.left
        fetched = helper.accounts[account_id].fetched_at

        retry = json.loads(json.dumps(load("api_call_429.json")))
        retry["header"] = {"Retry-After": ["5000"]}
        client.responses[account_id] = retry
        client.api_calls.clear()
        helper.refresh_quotas(NOW + 300)
        account = helper.accounts[account_id]
        self.assertEqual(account.h5.left, left)
        self.assertEqual(account.fetched_at, fetched)
        self.assertEqual(account.delay, 5000)
        self.assertEqual(account.cred_status, "ok")
        self.assertEqual(len(client.api_calls), 1)

        client.api_calls.clear()
        helper.refresh_quotas(NOW + 600)
        self.assertEqual(client.api_calls, [])

    def test_upstream_401_marks_signin_and_keeps_numbers(self):
        account_id = "aaaa1111claudework"
        credentials = {"files": [load("credentials.json")["files"][0]]}
        client = Scripted(credentials, [], {account_id: wrapped(load("claude_usage.json"))})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        denied = load("api_call_401.json")
        denied["status_code"] = 403
        client.responses[account_id] = denied
        helper.refresh_quotas(NOW + 300)
        account = helper.accounts[account_id]
        self.assertTrue(account.upstream_signin)
        self.assertEqual(account.h5.left, 73)
        line = json.loads(helper.render(NOW + 300))
        self.assertEqual(line["accounts"][0]["st"], "signin")
        self.assertEqual(line["accounts"][0]["h5"]["left"], 73)

    def test_management_401_locks_for_30_minutes_and_logs_once(self):
        client = Scripted(uh.ManagementAuthError(401))
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.accounts["aaaa1111claudework"] = uh.Account("aaaa1111claudework", "claude", "work")
        with self.assertLogs("esp-ai-usage", level="ERROR") as logs:
            helper.refresh_quotas(NOW)
            helper.refresh_quotas(NOW + 10)
            helper.poll_queue(NOW + 10)
        self.assertEqual(client.cred_calls, 1)
        self.assertEqual(client.queue_calls, 0)
        self.assertEqual(len(logs.output), 1)
        self.assertIn("30 minutes", logs.output[0])
        self.assertNotIn("Invalid", logs.output[0])
        line = json.loads(helper.render(NOW + 10))
        self.assertEqual(line["accounts"][0]["st"], "error")

        helper.refresh_quotas(NOW + uh.AUTH_LOCK)
        self.assertEqual(client.cred_calls, 2)

    def test_credentials_network_error_keeps_accounts(self):
        client = Scripted({"files": []})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.accounts["aaaa1111claudework"] = uh.Account(
            "aaaa1111claudework", "claude", "work", h5=uh.Window(10, 20)
        )
        client.credentials = uh.NetworkError("down")
        helper.refresh_quotas(NOW)
        self.assertEqual(helper.accounts["aaaa1111claudework"].h5.left, 10)
        self.assertFalse(helper.locked(NOW))

    def test_network_error_on_quota_backs_off_one_account(self):
        files = load("credentials.json")["files"]
        keep = [files[0], files[3]]
        client = Scripted(
            {"files": keep},
            [],
            {
                "aaaa1111claudework": uh.NetworkError("down"),
                "dddd4444codexmain0": wrapped(load("codex_usage.json")),
            },
        )
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        self.assertEqual(len(client.api_calls), 2)
        self.assertIsNone(helper.accounts["aaaa1111claudework"].h5)
        self.assertEqual(helper.accounts["aaaa1111claudework"].delay, 600)
        self.assertEqual(helper.accounts["dddd4444codexmain0"].h5.left, 88)
        self.assertFalse(helper.locked(NOW))

    def test_queue_disabled_is_ignored_and_last_used_sticks(self):
        self.assertEqual(
            uh.newest_auth_index(
                [
                    {"timestamp": "2026-11-01T11:00:00Z", "auth_index": "dddd4444codexmain0"},
                    {"timestamp": 1_794_000_000, "auth_index": "aaaa1111claudework"},
                    {"auth_index": "no-time"},
                ]
            ),
            "aaaa1111claudework",
        )
        client = Scripted({"files": []}, queue=None)
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.last_auth_index = "aaaa1111claudework"
        with self.assertLogs("esp-ai-usage", level="INFO") as logs:
            helper.poll_queue(NOW)
            helper.poll_queue(NOW + 1)
        self.assertEqual(helper.last_auth_index, "aaaa1111claudework")
        self.assertEqual(sum("disabled" in line for line in logs.output), 1)

    def test_stale_after_15_minutes(self):
        account = uh.Account("aaaa1111claudework", "claude", "work", fetched_at=NOW - uh.STALE_AFTER)
        self.assertEqual(uh.effective_status(account, NOW, False)[0], "ok")
        account.fetched_at = NOW - uh.STALE_AFTER - 1
        self.assertEqual(uh.effective_status(account, NOW, False)[0], "stale")
        account.cred_status = "cooldown"
        account.cred_retry = 123
        self.assertEqual(uh.effective_status(account, NOW, False), ("cooldown", 123))
        fresh = uh.Account("aaaa1111claudework", "claude", "work")
        self.assertEqual(uh.effective_status(fresh, NOW, False)[0], "ok")
        line = json.loads(uh.render_line([fresh], NOW, False, None))
        self.assertNotIn("h5", line["accounts"][0])
        self.assertNotIn("wk", line["accounts"][0])

    def test_management_client_auth_and_wrappers(self):
        body = (FIXTURES / "management_401.json").read_bytes()
        calls = {"n": 0}

        def deny(method, path, headers, data):
            calls["n"] += 1
            self.assertIn("Bearer test-key", headers.get("Authorization", ""))
            return 401, body

        client = uh.ManagementClient("http://127.0.0.1:8317/", "test-key", send=deny)
        self.assertEqual(client.timeout, 20)
        with self.assertRaises(uh.ManagementAuthError) as caught:
            client.get_credentials()
        self.assertEqual(caught.exception.status, 401)
        self.assertNotIn(b"Invalid management key".decode(), str(caught.exception))
        self.assertEqual(calls["n"], 1)

        client = uh.ManagementClient("http://127.0.0.1:8317", "test-key", send=lambda *a: (403, body))
        with self.assertRaises(uh.ManagementAuthError) as caught:
            client.get_credentials()
        self.assertEqual(caught.exception.status, 403)

        missing = lambda *a: (404, b'{"error":"disabled"}')
        client = uh.ManagementClient("http://127.0.0.1:8317", "test-key", send=missing)
        self.assertIsNone(client.usage_queue(100))
        with self.assertRaises(uh.ManagementError) as caught:
            client.get_credentials()
        self.assertNotIsInstance(caught.exception, uh.ManagementAuthError)

        seen = {}

        def ok(method, path, headers, data):
            seen["method"] = method
            seen["path"] = path
            seen["body"] = json.loads(data.decode())
            seen["authorization"] = headers["Authorization"]
            return 200, b'{"status_code":200,"header":{},"body":"{}"}'

        client = uh.ManagementClient("http://127.0.0.1:8317/", "test-key", send=ok)
        client.api_call("idx", "GET", uh.CLAUDE_USAGE_URL, uh.claude_headers())
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["path"], "/v8/management/requests/api-call")
        self.assertEqual(
            seen["body"],
            {
                "auth_index": "idx",
                "method": "GET",
                "url": uh.CLAUDE_USAGE_URL,
                "header": uh.claude_headers(),
            },
        )
        self.assertEqual(seen["authorization"], "Bearer test-key")
        self.assertNotIn("test-key", json.dumps(seen["body"]))

        data = json.dumps({"project": "example-project-111"})
        client.api_call("idx", "POST", uh.ANTIGRAVITY_QUOTA_URLS[0], uh.antigravity_headers(), data=data)
        # The upstream body goes over as a JSON string inside the api-call request.
        self.assertEqual(seen["body"]["data"], data)
        self.assertEqual(seen["body"]["header"]["User-Agent"], uh.ANTIGRAVITY_USER_AGENT)

        def boom(*_a):
            raise TimeoutError("timed out")

        client = uh.ManagementClient("http://127.0.0.1:8317", "test-key", send=boom)
        with self.assertRaises(uh.NetworkError):
            client.get_credentials()

    def test_http_sender_against_a_local_server(self):
        seen = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen["path"] = self.path
                seen["auth"] = self.headers.get("Authorization")
                status = 200 if self.path.endswith("/credentials") else 401
                payload = b'{"files":[]}' if status == 200 else b'{"error":"bad key"}'
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}/"
            client = uh.ManagementClient(base, "test-key", timeout=5)
            self.assertEqual(client.get_credentials(), {"files": []})
            self.assertEqual(seen["path"], "/v8/management/credentials")
            self.assertEqual(seen["auth"], "Bearer test-key")
            with self.assertRaises(uh.ManagementAuthError):
                client.usage_queue(5)
        finally:
            server.shutdown()
            server.server_close()

        # Nothing listens on the old port now: a refused connection is a network error.
        dead = uh.ManagementClient(f"http://127.0.0.1:{server.server_port}", "k", timeout=2)
        with self.assertRaises(uh.NetworkError):
            dead.get_credentials()

        with self.assertRaises(SystemExit):
            uh.http_sender("https://example.com", 5)

    def test_serial_open_keeps_dtr_and_rts_low(self):
        class SerialError(Exception):
            pass

        class Serial:
            def __init__(self):
                object.__setattr__(self, "events", [])

            def __setattr__(self, name, value):
                self.events.append((name, value))
                object.__setattr__(self, name, value)

            def open(self):
                self.events.append(("open", None))

        serial_cls = Serial

        class Mod:
            Serial = serial_cls
            SerialException = SerialError

        port = uh.open_serial("/dev/cu.fake", Mod)
        names = [name for name, _value in port.events]
        self.assertLess(names.index("dtr"), names.index("open"))
        self.assertLess(names.index("rts"), names.index("open"))
        self.assertIn(("dtr", False), port.events)
        self.assertIn(("rts", False), port.events)
        self.assertIn(("baudrate", 115200), port.events)
        self.assertIn(("timeout", 0), port.events)
        self.assertIn(("write_timeout", 2), port.events)

        class Closed(Serial):
            def open(self):
                raise SerialError("busy")

        closed_cls = Closed

        class BadMod:
            Serial = closed_cls
            SerialException = SerialError

        with self.assertRaises(uh.PortError):
            uh.open_serial("/dev/cu.fake", BadMod)

    def test_find_port_by_vid(self):
        class Info:
            def __init__(self, vid, device):
                self.vid = vid
                self.device = device

        found = uh.find_espressif_port(
            lambda: [Info(None, "/dev/cu.other"), Info(0x303A, "/dev/cu.usbmodem123"), Info(0x303A, "/dev/cu.second")]
        )
        self.assertEqual(found, "/dev/cu.usbmodem123")
        self.assertIsNone(uh.find_espressif_port(lambda: [Info(0x1234, "/dev/cu.nope")]))

    def test_pump_hello_ignores_rom_text(self):
        class Port:
            def __init__(self, chunks):
                self.chunks = list(chunks)

            def read(self, _n):
                if self.chunks:
                    return self.chunks.pop(0)
                return b""

        buf = bytearray()
        self.assertFalse(uh.pump_hello(Port([b'{"hel']), buf))
        self.assertTrue(uh.pump_hello(Port([b'lo":1,"fw":"0.1.0"}\n']), buf))
        self.assertEqual(buf, bytearray())
        self.assertFalse(uh.pump_hello(Port([b"ESP-ROM:esp32s3\r\n{not json}\n"]), bytearray()))
        self.assertFalse(uh.pump_hello(Port([b'{"fw":"0.1.0"}\n']), bytearray()))

    def test_serial_hello_retry_and_given_port(self):
        port = FakePort([b'{"hello":1,"fw":"0.1.0"}\n'])
        opened = []

        def opener(path):
            opened.append(path)
            return port

        def finder():
            raise AssertionError("finder should not run when --port is set")

        helper = uh.Helper(
            args(fake=True, dry_run=False, once=True, port="/dev/cu.given"),
            clock=lambda: NOW,
            opener=opener,
            port_finder=finder,
        )
        helper.run()
        self.assertEqual(opened, ["/dev/cu.given"])
        self.assertEqual(len(port.writes), 2)
        self.assertTrue(port.writes[0].endswith(b"\n"))
        self.assertTrue(port.closed)
        payload = json.loads(port.writes[0])
        self.assertEqual(len(payload["accounts"]), 5)

        rom = FakePort([b"ESP-ROM:esp32s3\n"])
        helper = uh.Helper(
            args(fake=True, dry_run=False, once=True, port="/dev/cu.given"),
            clock=lambda: NOW,
            opener=lambda _path: rom,
            port_finder=finder,
        )
        helper.run()
        self.assertEqual(len(rom.writes), 1)

        def watch(max_ticks):
            clock = Clock()
            attempts = {"n": 0}
            live = FakePort()

            def flaky(_path):
                attempts["n"] += 1
                if attempts["n"] == 1:
                    raise uh.PortError("missing")
                return live

            helper = uh.Helper(
                args(fake=True, dry_run=False, once=False, port="/dev/cu.given"),
                clock=clock,
                sleep=clock.sleep,
                opener=flaky,
                port_finder=finder,
            )
            helper.run(max_ticks=max_ticks)
            return attempts["n"], live.writes

        # The first open fails; the retry comes SERIAL_RETRY seconds later.
        early, early_writes = watch(int(uh.SERIAL_RETRY / uh.TICK) - 1)
        self.assertEqual(early, 1)
        self.assertEqual(early_writes, [])
        later, later_writes = watch(int(uh.SERIAL_RETRY / uh.TICK) + 3)
        self.assertEqual(later, 2)
        self.assertGreaterEqual(len(later_writes), 1)

    def test_unplugged_screen_logs_once_and_reconnects(self):
        clock = Clock()
        state = {"present": False}
        live = FakePort()

        def finder():
            return "/dev/cu.usbmodem1" if state["present"] else None

        helper = uh.Helper(
            args(fake=True, dry_run=False, once=False),
            clock=clock,
            sleep=clock.sleep,
            opener=lambda _path: live,
            port_finder=finder,
        )
        with self.assertLogs("esp-ai-usage", level="INFO") as logs:
            helper.run(max_ticks=600)  # ten minutes unplugged
            state["present"] = True
            helper.run(max_ticks=10)
        text = "\n".join(logs.output)
        self.assertEqual(text.count("no screen on USB"), 1)
        self.assertEqual(text.count("serial connected"), 1)
        self.assertGreaterEqual(len(live.writes), 1)

    def test_waits_for_proxy_before_sending(self):
        clock = Clock()
        client = Scripted(uh.NetworkError("refused"))
        port = FakePort()
        helper = uh.Helper(
            args(dry_run=False, once=False),
            client=client,
            clock=clock,
            sleep=clock.sleep,
            opener=lambda _path: port,
            port_finder=lambda: "/dev/cu.usbmodem1",
        )
        helper.run(max_ticks=25)
        self.assertEqual(port.writes, [])
        self.assertGreaterEqual(client.cred_calls, 3)  # retried every STARTUP_RETRY seconds

        client.credentials = {"files": []}
        helper.run(max_ticks=int(uh.STARTUP_RETRY / uh.TICK) + 2)
        self.assertEqual(len(port.writes), 1)
        self.assertEqual(json.loads(port.writes[0])["accounts"], [])

    def test_plist_template_placeholders(self):
        text = (ROOT / "com.esp-ai-usage.helper.plist").read_text()
        for key in ("__PYTHON__", "__SCRIPT__", "__HELPER__", "__HOME__"):
            self.assertIn(key, text)
        self.assertIn("<key>KeepAlive</key>", text)
        self.assertIn("<key>RunAtLoad</key>", text)
        self.assertIn("esp-ai-usage-helper.log", text)
        self.assertNotIn("/Users/", text)

    def test_antigravity_quota_fixture(self):
        groups = uh.parse_antigravity_quota(load("antigravity_quota.json"))
        self.assertEqual([group.name for group in groups], ["Gemini", "Claude+GPT"])
        gemini, third_party = groups
        self.assertEqual((gemini.h5.left, gemini.h5.reset), (100, int(uh.parse_time("2026-11-02T01:02:27Z"))))
        self.assertEqual((gemini.wk.left, gemini.wk.reset), (0, int(uh.parse_time("2026-11-08T22:17:46Z"))))
        # Floored: 3.89% left shows 3, 99.9% shows 99.
        self.assertEqual(third_party.wk.left, 3)
        self.assertEqual(third_party.h5.left, 99)
        self.assertIsNone(third_party.h5.reset)

        self.assertEqual(uh.fraction_left(0.29), 29)
        self.assertEqual(uh.fraction_left(1.5), 100)
        self.assertEqual(uh.fraction_left(-0.2), 0)
        self.assertEqual(uh.fraction_left(1e308), 100)
        self.assertIsNone(uh.fraction_left(None))
        self.assertIsNone(uh.fraction_left(True))

        odd = {
            "groups": [
                {"displayName": "Daily only", "buckets": [{"window": "daily", "remainingFraction": 0.5}]},
                {
                    "buckets": [
                        {"window": "five_hour", "remainingFraction": 0.5},
                        {"window": "Week", "remainingFraction": 0.25},
                    ]
                },
                "not a group",
            ]
        }
        groups = uh.parse_antigravity_quota(odd)
        self.assertEqual(len(groups), 1)
        self.assertEqual((groups[0].name, groups[0].h5.left, groups[0].wk.left), ("Group2", 50, 25))
        self.assertEqual(uh.parse_antigravity_quota({"groups": []}), [])
        self.assertEqual(uh.parse_antigravity_quota([]), [])

    def test_antigravity_group_names(self):
        self.assertEqual(uh.group_name("Gemini Models"), "Gemini")
        self.assertEqual(uh.group_name("Claude and GPT models"), "Claude+GPT")
        self.assertEqual(uh.group_name("Models"), "Models")
        self.assertEqual(uh.group_name("Very Long Experimental Models"), "Very-Long-Ex")
        self.assertEqual(uh.group_name(None), "")

    def test_antigravity_rows_ids_and_order(self):
        accounts = uh.accounts_from_credentials(load("credentials_antigravity.json"), NOW)
        by_id = {item.auth_index: item for item in accounts}
        dev, side, noproj = by_id["a1a1a1a1antigravdev"], by_id["b2b2b2b2antigravside"], by_id["c3c3c3c3antigravnoproj"]
        self.assertEqual((dev.provider, dev.label, dev.project_id), ("antigravity", "dev", "example-project-111"))
        self.assertIsNone(noproj.project_id)

        dev.groups = uh.parse_antigravity_quota(load("antigravity_quota.json"))
        dev.fetched_at = NOW
        side.groups = dev.groups[:1]
        side.fetched_at = NOW
        accounts += [
            uh.Account("ccccdddd0codex", "codex", "main", h5=uh.Window(88, None)),
            uh.Account("eeeeffff0claude", "claude", "work", wk=uh.Window(40, 222)),
        ]
        line = uh.render_line(accounts, NOW, False, "a1a1a1a1antigravdev")
        self.assertNotIn("example-project", line)
        self.assertNotIn("example.com", line)
        rows = json.loads(line)["accounts"]
        self.assertEqual(
            [(row["p"], row["id"], row["label"], row.get("g"), row["st"]) for row in rows],
            [
                ("claude", "eeeeffff", "work", None, "ok"),
                ("codex", "ccccdddd", "main", None, "ok"),
                ("antigravity", "a1a1a1a1-gemini", "dev", "Gemini", "ok"),
                ("antigravity", "a1a1a1a1-claudegpt", "dev", "Claude+GPT", "ok"),
                ("antigravity", "c3c3c3c3", "noproj", None, "error"),
                ("antigravity", "b2b2b2b2-gemini", "side", "Gemini", "ok"),
            ],
        )
        self.assertEqual([row.get("last", False) for row in rows], [False, False, True, True, False, False])
        self.assertEqual(rows[3]["wk"], {"left": 3, "reset": int(uh.parse_time("2026-11-08T03:34:11Z"))})
        self.assertEqual(rows[3]["h5"], {"left": 99})
        self.assertNotIn("h5", rows[4])

        # Not fetched yet: one row with no group or windows, so the account still shows.
        fresh = uh.Account("a1a1a1a1antigravdev", "antigravity", "dev", project_id="example-project-111")
        row = json.loads(uh.render_line([fresh], NOW, False, None))["accounts"]
        self.assertEqual(row, [{"id": "a1a1a1a1", "p": "antigravity", "label": "dev", "st": "ok"}])

        # The row cap applies to rows, so groups count against it.
        many = [
            uh.Account(f"{index:08d}antigrav", "antigravity", f"g{index:02d}", project_id="p", groups=dev.groups)
            for index in range(6)
        ]
        rows = json.loads(uh.render_line(many, NOW, False, None))["accounts"]
        self.assertEqual(len(rows), uh.MAX_ACCOUNTS)
        self.assertEqual(rows[-1]["id"], "00000004-claudegpt")

    def test_antigravity_tries_hosts_in_order(self):
        credentials = load("credentials_antigravity.json")
        quota = load("antigravity_quota.json")
        client = Scripted(
            credentials,
            [],
            {
                "a1a1a1a1antigravdev": [wrapped({"error": "boom"}, 500), wrapped({"groups": []}), wrapped(quota)],
                "b2b2b2b2antigravside": [wrapped({"groups": quota["groups"][:1]})],
            },
        )
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        with self.assertLogs("esp-ai-usage", level="DEBUG") as logs:
            helper.refresh_quotas(NOW)
        text = "\n".join(logs.output)
        self.assertNotIn("example-project", text)
        self.assertNotIn("example.com", text)
        dev_calls = [call for call in client.api_calls if call["auth_index"] == "a1a1a1a1antigravdev"]
        self.assertEqual([call["url"] for call in dev_calls], list(uh.ANTIGRAVITY_QUOTA_URLS))
        for call in dev_calls:
            self.assertEqual(call["method"], "POST")
            self.assertEqual(call["header"], uh.antigravity_headers())
            self.assertEqual(json.loads(call["data"]), {"project": "example-project-111"})
        side_calls = [call for call in client.api_calls if call["auth_index"] == "b2b2b2b2antigravside"]
        self.assertEqual([call["url"] for call in side_calls], [uh.ANTIGRAVITY_QUOTA_URLS[0]])
        # No project id: shown as an error and never fetched.
        self.assertNotIn("c3c3c3c3antigravnoproj", {call["auth_index"] for call in client.api_calls})

        dev = helper.accounts["a1a1a1a1antigravdev"]
        self.assertEqual([group.name for group in dev.groups], ["Gemini", "Claude+GPT"])
        self.assertEqual(dev.fetched_at, NOW)
        self.assertEqual([group.name for group in helper.accounts["b2b2b2b2antigravside"].groups], ["Gemini"])
        rows = json.loads(helper.render(NOW))["accounts"]
        self.assertEqual(
            [(row["id"], row["st"]) for row in rows],
            [("a1a1a1a1-gemini", "ok"), ("a1a1a1a1-claudegpt", "ok"), ("c3c3c3c3", "error"), ("b2b2b2b2-gemini", "ok")],
        )

    def test_antigravity_429_stops_and_failures_fall_through(self):
        one = {"files": [load("credentials_antigravity.json")["files"][0]]}
        index = "a1a1a1a1antigravdev"
        retry = load("api_call_429.json")
        client = Scripted(one, [], {index: [retry, wrapped(load("antigravity_quota.json"))]})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        self.assertEqual(len(client.api_calls), 1)
        account = helper.accounts[index]
        self.assertEqual(account.groups, [])
        self.assertEqual(account.delay, 600)
        self.assertEqual(account.next_fetch_at, NOW + 600)

        # Every host fails: the last answer decides. 403 means sign in again.
        client = Scripted(one, [], {index: [uh.NetworkError("down"), wrapped({}, 500), load("api_call_401.json")]})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        self.assertEqual(len(client.api_calls), 3)
        self.assertTrue(helper.accounts[index].upstream_signin)

        client = Scripted(one, [], {index: [wrapped({}, 500), wrapped({}, 404), uh.NetworkError("down")]})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        self.assertEqual(len(client.api_calls), 3)
        self.assertEqual(helper.accounts[index].delay, 600)
        self.assertFalse(helper.accounts[index].upstream_signin)

        # A refused management key is never retried on the next host.
        client = Scripted(one, [], {index: [uh.ManagementAuthError(401), wrapped(load("antigravity_quota.json"))]})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        with self.assertLogs("esp-ai-usage", level="ERROR"):
            helper.refresh_quotas(NOW)
        self.assertEqual(len(client.api_calls), 1)
        self.assertTrue(helper.locked(NOW))

    def test_antigravity_groups_and_project_carry_over(self):
        credentials = load("credentials_antigravity.json")
        index = "a1a1a1a1antigravdev"
        client = Scripted({"files": [credentials["files"][0]]}, [], {index: wrapped(load("antigravity_quota.json"))})
        helper = uh.Helper(args(), client=client, clock=lambda: NOW)
        helper.refresh_quotas(NOW)
        groups = helper.accounts[index].groups
        self.assertEqual(len(groups), 2)

        # The next listing drops project_id; the account keeps it and its last numbers.
        relisted = dict(credentials["files"][0])
        del relisted["project_id"]
        client.credentials = {"files": [relisted]}
        client.api_calls.clear()
        helper.refresh_quotas(NOW + 60)
        account = helper.accounts[index]
        self.assertEqual(client.api_calls, [])
        self.assertEqual(account.groups, groups)
        self.assertEqual(account.project_id, "example-project-111")

        client.responses[index] = load("api_call_429.json")
        helper.refresh_quotas(NOW + 300)
        self.assertEqual(len(client.api_calls), 1)
        self.assertEqual(json.loads(client.api_calls[0]["data"]), {"project": "example-project-111"})
        self.assertEqual(helper.accounts[index].groups, groups)
        rows = json.loads(helper.render(NOW + 300))["accounts"]
        self.assertEqual([row["g"] for row in rows], ["Gemini", "Claude+GPT"])

    def test_intervals_must_be_positive(self):
        with self.assertRaises(SystemExit):
            uh.parse_args(["--send-interval", "0"])


if __name__ == "__main__":
    unittest.main()
