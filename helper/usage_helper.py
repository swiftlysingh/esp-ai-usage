#!/usr/bin/env python3
"""Push Claude, Codex and Antigravity usage from CLIProxyAPI to the round screen.

One compact JSON line over USB. The management key stays in the Keychain and
is never logged. A 401 or 403 from the admin API pauses every admin call for
30 minutes: five wrong keys lock localhost out.
"""

from __future__ import annotations

import argparse
import http.client
import json
import logging
import math
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urlsplit

LOG = logging.getLogger("esp-ai-usage")

KEYCHAIN_SERVICE = "esp-ai-usage-cliproxy"
KEYCHAIN_ACCOUNT = "management"

CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CODEX_USAGE_URL = "https://chatgpt.com/backend-api/wham/usage"
CLAUDE_USER_AGENT = "claude-cli/2.1.280 (external, cli)"
CODEX_USER_AGENT = "codex_cli_rs/0.76.0"
# Same hosts and order as CLIProxyAPI's management panel.
ANTIGRAVITY_QUOTA_URLS = (
    "https://daily-cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary",
    "https://daily-cloudcode-pa.sandbox.googleapis.com/v1internal:retrieveUserQuotaSummary",
    "https://cloudcode-pa.googleapis.com/v1internal:retrieveUserQuotaSummary",
)
ANTIGRAVITY_USER_AGENT = "antigravity/hub/2.23.0 darwin/arm64"
PROVIDER_ORDER = {"claude": 0, "codex": 1, "antigravity": 2}

ESPRESSIF_VID = 0x303A
BAUD = 115200
HTTP_TIMEOUT = 20
QUOTA_INTERVAL = 300
# The account list is a cheap localhost call, so new logins show up within a minute.
CREDENTIALS_INTERVAL = 60
# Until the proxy has answered once (it may still be starting at login).
STARTUP_RETRY = 10
SEND_INTERVAL = 60
STALE_AFTER = 15 * 60
MAX_BACKOFF = 30 * 60
AUTH_LOCK = 30 * 60
SERIAL_RETRY = 5
# Firmware USB_LINE_SIZE is 2048, including the trailing NUL, so the newline
# frame itself must stay shorter. The row cap is separate: a stack of
# unknown-window rows fits in 2000 bytes and would still be rejected.
MAX_ACCOUNTS = 10
LINE_LIMIT = 2000
FRAME_LIMIT = 2047
# One wake-up a second is enough to notice an unplug or the board's hello.
TICK = 1.0
LABEL_LIMIT = 12
STATUSES = frozenset({"ok", "cooldown", "error", "signin", "stale"})

# Windows are classified by length, not by primary/secondary position.
FIVE_HOUR_MAX = 6 * 60 * 60
WEEK_MIN = 6 * 24 * 60 * 60

FAKE_SPECS = (
    ("c0ffee01work0001", "claude", "work", 78, 55),
    ("c0ffee02home0002", "claude", "personal", 40, 82),
    ("c0de0003main0003", "codex", "main", 88, 41),
    ("a9a90004goog0004", "antigravity", "google", 64, 30),
)
FAKE_LAST = "c0ffee01work0001"


class ManagementError(Exception):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"management HTTP {status}")


class ManagementAuthError(ManagementError):
    """Admin API rejected the key. Do not retry quickly."""


class NetworkError(Exception):
    pass


class PortError(Exception):
    pass


@dataclass
class Window:
    left: int
    reset: int | None


@dataclass
class QuotaGroup:
    """One Antigravity quota group, such as Gemini models. Each is its own limit."""

    name: str
    h5: Window | None = None
    wk: Window | None = None


@dataclass
class Account:
    auth_index: str
    provider: str
    label: str
    chatgpt_account_id: str | None = None
    project_id: str | None = None
    # Antigravity only; claude and codex use h5/wk.
    groups: list[QuotaGroup] = field(default_factory=list)
    cred_status: str = "ok"
    cred_retry: int | None = None
    h5: Window | None = None
    wk: Window | None = None
    fetched_at: float | None = None
    delay: float = QUOTA_INTERVAL
    next_fetch_at: float = 0
    upstream_signin: bool = False
    # Set on the first failure while no quota has ever been parsed. Success clears it.
    failed_since: float | None = None


def configure_logging(verbose: bool) -> None:
    LOG.setLevel(logging.DEBUG if verbose else logging.INFO)
    LOG.propagate = False
    if not LOG.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S")
        )
        LOG.addHandler(handler)


def load_management_key() -> str:
    try:
        proc = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                KEYCHAIN_ACCOUNT,
                "-w",
            ],
            check=False,
            capture_output=True,
        )
    except OSError as exc:
        raise SystemExit(f"could not run security: {exc}") from None
    if proc.returncode != 0 or not proc.stdout.strip():
        raise SystemExit(
            "management key not found in Keychain "
            f"(service {KEYCHAIN_SERVICE}, account {KEYCHAIN_ACCOUNT})"
        )
    return proc.stdout.decode().strip()


def parse_time(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) and 0 <= value <= 4102444800 else None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    iso = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        return datetime.fromisoformat(iso).timestamp()
    except ValueError:
        pass
    try:
        value = float(text)
        return value if math.isfinite(value) and 0 <= value <= 4102444800 else None
    except ValueError:
        return None


def percent_left(used: object) -> int | None:
    if isinstance(used, bool) or used is None:
        return None
    try:
        value = float(used)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return max(0, min(100, int(round(100 - value))))


def fraction_left(remaining: object) -> int | None:
    if isinstance(remaining, bool) or remaining is None:
        return None
    try:
        value = float(remaining)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    # Floor so the screen never overstates what's left. Round first so 0.29 is 29, not 28.
    return math.floor(round(max(0.0, min(1.0, value)) * 100, 6))


# Wire labels stay short and ASCII so a value cannot break the line or show a domain.
_LABEL_CHARS = frozenset(".-_+")
# CLIProxyAPI sets these on auth.StatusMessage. There is no requires_sign_in field.
_SIGNIN_MESSAGES = frozenset({"invalid_grant", "unauthorized", "missing_refresh_token", "token_revoked"})
_ERROR_MESSAGES = frozenset({"payment_required", "not_found"})


def _secretish(text: str) -> bool:
    lowered = text.lower()
    return "sk-" in lowered or "bearer" in lowered or "token" in lowered or lowered.startswith("eyj")


def _clip_label(text: str) -> str:
    cleaned = []
    for ch in text:
        if ch.isascii() and (ch.isalnum() or ch in _LABEL_CHARS):
            cleaned.append(ch)
        if len(cleaned) >= LABEL_LIMIT:
            break
    return "".join(cleaned)


def _label_candidate(value: object) -> str:
    if not isinstance(value, str):
        return ""
    # The wire line has no spaces, so "work laptop" becomes "work-laptop".
    text = "-".join(value.split())
    if not text or _secretish(text):
        return ""
    text = text.removesuffix(".json")
    text = text.replace("\\", "/").rsplit("/", 1)[-1]
    # Never send a domain. Local-part only, then the display charset.
    if "@" in text:
        text = text.split("@", 1)[0]
    return _clip_label(text.strip())


def make_label(entry: dict) -> str:
    # "note" is the nickname you can set per account in CLIProxyAPI's control panel.
    for key in ("note", "label", "email", "name", "id"):
        safe = _label_candidate(entry.get(key))
        if safe:
            return safe
    return "account"


def short_id(auth_index: str) -> str:
    head = auth_index.split("@", 1)[0]
    chars = [ch for ch in head if ch.isascii() and ch.isalnum()]
    return "".join(chars[:8]) or "acct"


def credential_status(entry: dict, now: float) -> tuple[str, int | None]:
    # Healthy records use status "active". Older docs say "ready". Both fall through to ok.
    status = entry.get("status")
    status_text = status.strip().lower() if isinstance(status, str) else ""
    message = entry.get("status_message")
    message_text = message.strip().lower() if isinstance(message, str) else ""
    if entry.get("requires_sign_in") is True or status_text == "pending" or message_text in _SIGNIN_MESSAGES:
        return "signin", None
    if (status_text == "error" and entry.get("refresh_error")) or message_text in _ERROR_MESSAGES:
        return "error", None
    if entry.get("unavailable") is True:
        retry = parse_time(entry.get("next_retry_after"))
        if retry is not None and retry > now:
            return "cooldown", int(retry)
    return "ok", None


def accounts_from_credentials(payload: object, now: float) -> list[Account]:
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, list):
        return []
    found: list[Account] = []
    for entry in files:
        if not isinstance(entry, dict) or entry.get("disabled") is True:
            continue
        status = entry.get("status")
        if isinstance(status, str) and status.strip().lower() == "disabled":
            continue
        # API-key rows put the secret in "account". They have no OAuth usage to show.
        account_type = entry.get("account_type")
        if isinstance(account_type, str) and account_type.strip().lower() == "api_key":
            continue
        provider = str(entry.get("provider") or entry.get("type") or "").strip().lower()
        if provider not in PROVIDER_ORDER:
            continue
        auth_index = entry.get("auth_index")
        if not isinstance(auth_index, str) or not auth_index:
            continue
        account_id = None
        id_token = entry.get("id_token")
        if isinstance(id_token, dict):
            for key in ("chatgpt_account_id", "chatgptAccountId"):
                raw = id_token.get(key)
                if isinstance(raw, str) and raw.strip() and not _secretish(raw):
                    account_id = raw.strip()
                    break
        project_id = entry.get("project_id") if provider == "antigravity" else None
        status, retry = credential_status(entry, now)
        found.append(
            Account(
                auth_index=auth_index,
                provider=provider,
                label=make_label(entry),
                chatgpt_account_id=account_id,
                project_id=project_id.strip() if isinstance(project_id, str) and project_id.strip() else None,
                cred_status=status,
                cred_retry=retry,
            )
        )
    return found


def _window(left: int | None, reset_raw: object) -> Window | None:
    if left is None:
        return None
    reset_at = parse_time(reset_raw)
    reset = int(reset_at) if reset_at is not None and reset_at > 0 else None
    return Window(left, reset)


def _window_from_used(used: object, reset_raw: object) -> Window | None:
    return _window(percent_left(used), reset_raw)


def _claude_window(node: object) -> Window | None:
    if not isinstance(node, dict):
        return None
    return _window_from_used(node.get("utilization"), node.get("resets_at"))


def parse_claude_usage(body: object) -> tuple[Window | None, Window | None]:
    if not isinstance(body, dict):
        return None, None
    h5 = _claude_window(body.get("five_hour"))
    wk = _claude_window(body.get("seven_day"))
    # A few OAuth payloads use the Codex window list instead of five_hour/seven_day.
    if h5 is None and wk is None:
        alt_h5, alt_wk = parse_codex_usage(body)
        if alt_h5 is not None or alt_wk is not None:
            return alt_h5, alt_wk
    return h5, wk


def _slot_for_seconds(seconds: object) -> str | None:
    if isinstance(seconds, bool) or seconds is None:
        return None
    try:
        length = float(seconds)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(length) or length <= 0:
        return None
    if length <= FIVE_HOUR_MAX:
        return "h5"
    if length >= WEEK_MIN:
        return "wk"
    return None


def parse_codex_usage(body: object) -> tuple[Window | None, Window | None]:
    rate = body.get("rate_limit") if isinstance(body, dict) else None
    if not isinstance(rate, dict):
        return None, None
    h5 = wk = None
    for key in ("primary_window", "secondary_window"):
        window = rate.get(key)
        if not isinstance(window, dict):
            continue
        slot = _slot_for_seconds(window.get("limit_window_seconds"))
        parsed = _window_from_used(window.get("used_percent"), window.get("reset_at"))
        if slot == "h5":
            h5 = parsed
        elif slot == "wk":
            wk = parsed
    return h5, wk


_ANTIGRAVITY_SLOTS = {"5h": "h5", "five-hour": "h5", "five_hour": "h5", "weekly": "wk", "week": "wk"}


def group_name(display_name: object) -> str:
    """Short screen name: "Claude and GPT models" becomes "Claude+GPT"."""
    if not isinstance(display_name, str):
        return ""
    words = display_name.split()
    if len(words) > 1 and words[-1].lower() == "models":
        words.pop()
    return _clip_label("-".join(words).replace("-and-", "+"))


def parse_antigravity_quota(body: object) -> list[QuotaGroup]:
    groups_raw = body.get("groups") if isinstance(body, dict) else None
    if not isinstance(groups_raw, list):
        return []
    groups: list[QuotaGroup] = []
    for number, raw in enumerate(groups_raw, 1):
        if not isinstance(raw, dict) or not isinstance(raw.get("buckets"), list):
            continue
        group = QuotaGroup(group_name(raw.get("displayName")) or f"Group{number}")
        for bucket in raw["buckets"]:
            if not isinstance(bucket, dict):
                continue
            window = bucket.get("window")
            slot = _ANTIGRAVITY_SLOTS.get(window.strip().lower()) if isinstance(window, str) else None
            if slot is None or getattr(group, slot) is not None:
                continue
            setattr(group, slot, _window(fraction_left(bucket.get("remainingFraction")), bucket.get("resetTime")))
        # A group with no 5-hour or weekly window has nothing to show.
        if group.h5 is not None or group.wk is not None:
            groups.append(group)
    return groups


def claude_headers() -> dict[str, str]:
    return {
        "Authorization": "Bearer $TOKEN$",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "anthropic-beta": "oauth-2025-04-20",
        "User-Agent": CLAUDE_USER_AGENT,
    }


def codex_headers(account_id: str | None) -> dict[str, str]:
    headers = {
        "Authorization": "Bearer $TOKEN$",
        "Accept": "application/json",
        "User-Agent": CODEX_USER_AGENT,
    }
    if account_id:
        headers["ChatGPT-Account-Id"] = account_id
    return headers


def antigravity_headers() -> dict[str, str]:
    return {
        "Authorization": "Bearer $TOKEN$",
        "Content-Type": "application/json",
        "User-Agent": ANTIGRAVITY_USER_AGENT,
    }


def retry_after_seconds(header: object, now: float) -> float | None:
    if not isinstance(header, dict):
        return None
    raw = None
    for key, value in header.items():
        if str(key).lower() == "retry-after":
            raw = value
            break
    if isinstance(raw, list):
        raw = raw[0] if raw else None
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return max(0.0, float(raw))
    text = str(raw).strip()
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    # Rare (HTTP-date Retry-After), so don't load the email package at startup.
    from email.utils import parsedate_to_datetime

    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, when.timestamp() - now)


def queue_records(payload: object) -> list | None:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("records", "items", "queue"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    return None


def newest_auth_index(records: object) -> str | None:
    if not isinstance(records, list):
        return None
    best_at = None
    best_index = None
    for record in records:
        if not isinstance(record, dict):
            continue
        auth_index = record.get("auth_index")
        if not isinstance(auth_index, str) or not auth_index:
            continue
        stamp = parse_time(record.get("timestamp"))
        if stamp is None:
            continue
        if best_at is None or stamp >= best_at:
            best_at = stamp
            best_index = auth_index
    return best_index


def effective_status(account: Account, now: float, locked: bool) -> tuple[str, int | None]:
    if locked:
        return "error", None
    if account.upstream_signin or account.cred_status == "signin":
        return "signin", None
    if account.cred_status == "error" or (account.provider == "antigravity" and not account.project_id):
        return "error", None
    if account.cred_status == "cooldown":
        return "cooldown", account.cred_retry
    # Last good parse, or the first failure when nothing has ever parsed.
    fresh_at = account.fetched_at if account.fetched_at is not None else account.failed_since
    if fresh_at is not None and now - fresh_at > STALE_AFTER:
        return "stale", None
    return "ok", None


def account_rows(account: Account, now: float, locked: bool, last_index: str | None) -> list[dict]:
    """One row per account, or per quota group once an Antigravity account has fetched."""
    status, retry = effective_status(account, now, locked)
    if status not in STATUSES:
        status, retry = "error", None
    sid = short_id(account.auth_index)
    if account.groups:
        parts = [
            (f"{sid}-{''.join(ch for ch in group.name.lower() if ch.isalnum())}", group.name, group.h5, group.wk)
            for group in account.groups
        ]
    else:
        parts = [(sid, None, account.h5, account.wk)]
    rows = []
    for row_id, group, h5, wk in parts:
        payload: dict = {"id": row_id, "p": account.provider, "label": account.label}
        if group:
            payload["g"] = group
        for key, window in (("h5", h5), ("wk", wk)):
            if window is None:
                continue
            item = {"left": window.left}
            if window.reset is not None:
                item["reset"] = window.reset
            payload[key] = item
        payload["st"] = status
        if status == "cooldown" and retry is not None:
            payload["retry"] = retry
        if last_index is not None and account.auth_index == last_index:
            payload["last"] = True
        rows.append(payload)
    return rows


def render_line(accounts: list[Account], now: float, locked: bool, last_index: str | None) -> str:
    ordered = sorted(accounts, key=lambda item: (PROVIDER_ORDER.get(item.provider, 9), item.label, item.auth_index))
    rows = [row for item in ordered for row in account_rows(item, now, locked, last_index)]
    overflow = len(rows) - MAX_ACCOUNTS
    if overflow > 0:
        LOG.info("dropped %s row(s) past the %s row cap", overflow, MAX_ACCOUNTS)
        rows = rows[:MAX_ACCOUNTS]

    def dump(items: list[dict]) -> bytes:
        body = {"v": 1, "now": int(now), "tz": time.localtime().tm_gmtoff, "accounts": items}
        return json.dumps(body, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"

    def usable(raw: bytes) -> bool:
        # One ASCII line, no spaces: a partial or padded write cannot look like two records.
        return (
            raw.endswith(b"\n")
            and raw.count(b"\n") == 1
            and b"\r" not in raw
            and b" " not in raw
            and len(raw) <= LINE_LIMIT
            and len(raw) <= FRAME_LIMIT
        )

    dropped = 0
    raw = dump(rows)
    while rows and not usable(raw):
        rows.pop()
        dropped += 1
        raw = dump(rows)
    if not usable(raw):
        raw = dump([])
    if dropped:
        LOG.info("dropped %s row(s) to stay within %s bytes", dropped, LINE_LIMIT)
    return raw.decode("ascii")


def fake_accounts(now: float) -> dict[str, Account]:
    """Canned numbers that drift by a percent every 30 seconds. Resets stay in the future."""
    accounts: dict[str, Account] = {}
    for salt, (auth_index, provider, label, base_h5, base_wk) in enumerate(FAKE_SPECS):
        phase = int(now // 30 + salt) % 14
        delta = phase if phase <= 7 else 14 - phase
        account = Account(
            auth_index=auth_index,
            provider=provider,
            label=label,
            cred_status="ok",
            h5=Window(max(0, min(100, base_h5 - delta)), int(now) + 2 * 60 * 60 + salt * 600),
            wk=Window(max(0, min(100, base_wk - delta)), int(now) + 4 * 24 * 60 * 60 + salt * 3600),
            fetched_at=now,
        )
        if provider == "antigravity":
            account.project_id = "example-project"
            account.groups = [
                QuotaGroup("Gemini", account.h5, account.wk),
                QuotaGroup("Claude+GPT", Window(100 - account.h5.left, account.h5.reset), Window(12, account.wk.reset)),
            ]
            account.h5 = account.wk = None
        accounts[auth_index] = account
    return accounts


def _decode_json(body: bytes) -> object:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ManagementError(200) from None


def http_sender(base_url: str, timeout: float):
    """Plain-HTTP sender for the local proxy.

    http.client instead of urllib.request: the helper stays resident, and
    urllib.request costs about 5 MB more for features a localhost call never uses.
    """
    parts = urlsplit(base_url)
    if parts.scheme != "http" or not parts.hostname:
        raise SystemExit("--base-url must be http://host:port (the local CLIProxyAPI)")
    host, port, prefix = parts.hostname, parts.port or 80, parts.path.rstrip("/")

    def send(method: str, path: str, headers: dict[str, str], body: bytes | None) -> tuple[int, bytes]:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        try:
            conn.request(method, prefix + path, body=body, headers=headers)
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    return send


class ManagementClient:
    def __init__(self, base_url: str, key: str, timeout: float = HTTP_TIMEOUT, send=None):
        self._key = key
        self.timeout = timeout
        self._send = send or http_sender(base_url, timeout)

    def _request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, bytes]:
        headers = {"Authorization": "Bearer " + self._key, "Accept": "application/json"}
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        try:
            status, body = self._send(method, path, headers, data)
        except (OSError, http.client.HTTPException):
            # OSError covers refused connections and timeouts.
            raise NetworkError("request failed") from None
        if status in (401, 403):
            raise ManagementAuthError(status)
        if not 200 <= status < 300:
            raise ManagementError(status)
        return status, body

    def get_credentials(self) -> object:
        _status, body = self._request("GET", "/v8/management/credentials")
        return _decode_json(body)

    def usage_queue(self, count: int = 100) -> object | None:
        try:
            _status, body = self._request(
                "GET", f"/v8/management/observability/usage/queue?count={count}"
            )
        except ManagementError as exc:
            if exc.status == 404:
                return None
            raise
        return _decode_json(body)

    def api_call(
        self, auth_index: str, method: str, url: str, header: dict[str, str], data: str | None = None
    ) -> object:
        payload = {"auth_index": auth_index, "method": method, "url": url, "header": header}
        # The proxy forwards "data" as the raw upstream body, so it is a JSON string, not an object.
        if data is not None:
            payload["data"] = data
        _status, body = self._request("POST", "/v8/management/requests/api-call", payload)
        return _decode_json(body)


def _is_serial_error(exc: BaseException) -> bool:
    # SerialTimeoutException subclasses SerialException, which is an OSError.
    # Matching the class name alone misses the timeout type and leaves the port stuck.
    if isinstance(exc, (PortError, OSError)):
        return True
    return any(cls.__name__ in {"SerialException", "SerialTimeoutException"} for cls in type(exc).__mro__)


def open_serial(path: str, serial_mod=None):
    """Open without a USB-JTAG reset, including macOS's asserted open signals."""
    serial_mod = serial_mod or __import__("serial")
    port = serial_mod.Serial()
    port.port = path
    port.baudrate = BAUD
    # macOS asserts modem lines on open. Keep DTR asserted until pyserial has
    # cleared RTS; clearing DTR first while RTS is asserted resets the S3.
    port.dtr = sys.platform == "darwin"
    port.rts = False
    port.timeout = 0
    port.write_timeout = 2
    try:
        port.open()
    except serial_mod.SerialException:
        raise PortError("open failed") from None
    try:
        port.rts = False
        port.dtr = False
        if sys.platform == "darwin" and callable(getattr(port, "fileno", None)):
            import termios
            attrs = termios.tcgetattr(port.fileno())
            attrs[2] &= ~termios.HUPCL
            termios.tcsetattr(port.fileno(), termios.TCSANOW, attrs)
    except OSError:
        # PTYs and some USB drivers have no modem-line ioctls.
        pass
    return port


def find_espressif_port(comports=None) -> str | None:
    if comports is None:
        from serial.tools import list_ports
        comports = list_ports.comports
    try:
        infos = comports()
    except Exception as exc:
        if _is_serial_error(exc):
            return None
        raise
    for info in infos:
        if getattr(info, "vid", None) == ESPRESSIF_VID:
            device = getattr(info, "device", None)
            if isinstance(device, str) and device:
                return device
    return None


def pump_hello(port, buf: bytearray) -> bool:
    try:
        chunk = port.read(512)
    except Exception as exc:
        if _is_serial_error(exc):
            raise PortError("read failed") from None
        raise
    if not chunk:
        return False
    buf.extend(chunk)
    hello = False
    while b"\n" in buf:
        line, _, rest = bytes(buf).partition(b"\n")
        buf[:] = rest
        text = line.decode("utf-8", "replace").strip()
        if not text:
            continue
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            continue
        # Ack {"ack":1,"accounts":N,"revision":R} and error replies are optional.
        if isinstance(obj, dict) and "hello" in obj and "ack" not in obj:
            hello = True
    if len(buf) > 4096:
        del buf[:-1024]
    return hello


def _http_status(status: object) -> int | None:
    if isinstance(status, bool) or status is None:
        return None
    if isinstance(status, int):
        return status
    if isinstance(status, float) and status.is_integer():
        return int(status)
    if isinstance(status, str) and status.strip().isdigit():
        return int(status.strip())
    return None


def _parse_upstream_body(body: object) -> object:
    if isinstance(body, (bytes, bytearray)):
        try:
            body = bytes(body).decode("utf-8")
        except UnicodeDecodeError:
            return None
    # The proxy returns body as a string. A double-encoded string is unwrapped once more.
    for _ in range(2):
        if not isinstance(body, str):
            break
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            return None
    return body


def _unwrap_body(wrapper: object) -> tuple[int | None, object, object]:
    if not isinstance(wrapper, dict):
        return None, None, None
    status = wrapper.get("status_code")
    if status is None:
        status = wrapper.get("statusCode")
    return _http_status(status), _parse_upstream_body(wrapper.get("body")), wrapper.get("header")


class Helper:
    def __init__(self, args, client=None, clock=None, sleep=None, opener=None, port_finder=None, stdout=None):
        self.fake = args.fake
        self.dry_run = args.dry_run
        self.once = args.once
        self.port_path = args.port
        self.quota_interval = float(args.quota_interval)
        self.send_interval = float(args.send_interval)
        self.clock = clock or time.time
        self.sleep = sleep or time.sleep
        self.opener = opener or (lambda path: open_serial(path))
        self.port_finder = port_finder or (lambda: find_espressif_port())
        self.stdout = stdout or sys.stdout
        self.accounts: dict[str, Account] = {}
        self.last_auth_index: str | None = None
        self.locked_until = 0.0
        self._port = None
        self._rx = bytearray()
        self._resync_newline = False
        self._queue_missing_logged = False
        # Don't push an empty list before the proxy has answered once: the
        # screen would say "No accounts yet" while the proxy is still starting.
        self.ready = self.fake
        self._account_count: int | None = None
        # Serial log lines are written on state changes only, so an unplugged
        # screen doesn't add a line every few seconds.
        self._serial_state: str | None = None
        self._write_failures = 0
        self._proxy_down = False
        self.client = client
        if client is None and not self.fake:
            self.client = ManagementClient(args.base_url, load_management_key())

    def locked(self, now: float) -> bool:
        return now < self.locked_until

    def lock_management(self, now: float) -> None:
        already = now < self.locked_until
        self.locked_until = now + AUTH_LOCK
        if not already:
            LOG.error("management API refused the key; pausing calls for 30 minutes")

    def refresh_quotas(self, now: float) -> None:
        if self.fake:
            self.accounts = fake_accounts(now)
            self.last_auth_index = FAKE_LAST
            return
        if self.locked(now):
            return
        assert self.client is not None
        try:
            payload = self.client.get_credentials()
        except ManagementAuthError:
            self.lock_management(now)
            return
        except ManagementError as exc:
            self._mark_accounts_unfetched(now)
            self._proxy_failed(f"HTTP {exc.status}")
            return
        except NetworkError:
            self._mark_accounts_unfetched(now)
            self._proxy_failed("not reachable")
            return
        if self._proxy_down:
            self._proxy_down = False
            LOG.info("CLIProxyAPI is answering again")

        if not isinstance(payload, dict) or not isinstance(payload.get("files"), list):
            LOG.warning("credentials response had no files list")
            return

        fresh = {item.auth_index: item for item in accounts_from_credentials(payload, now)}
        merged: dict[str, Account] = {}
        for auth_index, item in fresh.items():
            previous = self.accounts.get(auth_index)
            if previous is not None:
                item.h5 = previous.h5
                item.wk = previous.wk
                item.groups = previous.groups
                item.project_id = item.project_id or previous.project_id
                item.fetched_at = previous.fetched_at
                item.delay = previous.delay
                item.next_fetch_at = previous.next_fetch_at
                item.upstream_signin = previous.upstream_signin
                item.failed_since = previous.failed_since
            else:
                item.delay = self.quota_interval
            merged[auth_index] = item
        self.accounts = merged
        self.ready = True
        if len(merged) != self._account_count:
            self._account_count = len(merged)
            LOG.info("credentials: %s claude/codex/antigravity account(s)", len(merged))

        for account in self.accounts.values():
            if self.locked(now) or now < account.next_fetch_at:
                continue
            if account.provider == "antigravity" and not account.project_id:
                continue
            self._fetch_one(account, now)

    def _proxy_failed(self, why: str) -> None:
        # Logged once per outage; the credentials call logs the recovery.
        if not self._proxy_down:
            self._proxy_down = True
            LOG.warning("CLIProxyAPI admin API %s; retrying quietly", why)

    def poll_queue(self, now: float) -> None:
        if self.fake or self.locked(now):
            return
        assert self.client is not None
        try:
            records = self.client.usage_queue(100)
        except ManagementAuthError:
            self.lock_management(now)
            return
        except ManagementError as exc:
            self._proxy_failed(f"HTTP {exc.status}")
            return
        except NetworkError:
            self._proxy_failed("not reachable")
            return
        if records is None:
            if not self._queue_missing_logged:
                LOG.info("usage queue is disabled")
                self._queue_missing_logged = True
            return
        self._queue_missing_logged = False
        newest = newest_auth_index(queue_records(records))
        if newest is not None:
            self.last_auth_index = newest

    def _fetch_one(self, account: Account, now: float) -> None:
        assert self.client is not None
        try:
            if account.provider == "antigravity":
                wrapper = self._antigravity_call(account)
            elif account.provider == "claude":
                wrapper = self.client.api_call(account.auth_index, "GET", CLAUDE_USAGE_URL, claude_headers())
            else:
                header = codex_headers(account.chatgpt_account_id)
                wrapper = self.client.api_call(account.auth_index, "GET", CODEX_USAGE_URL, header)
        except ManagementAuthError:
            self.lock_management(now)
            return
        except ManagementError as exc:
            self._mark_unfetched(account, now)
            self._backoff(account, now, None)
            LOG.warning("quota request failed for %s: HTTP %s", short_id(account.auth_index), exc.status)
            return
        except NetworkError:
            self._mark_unfetched(account, now)
            self._backoff(account, now, None)
            LOG.warning("quota request failed for %s: network error", short_id(account.auth_index))
            return
        self._apply_wrapper(account, wrapper, now)

    def _antigravity_call(self, account: Account) -> object:
        """Try each quota host in order. Returns the answer to use, or raises the last failure."""
        assert self.client is not None
        data = json.dumps({"project": account.project_id})
        last: object = None
        for url in ANTIGRAVITY_QUOTA_URLS:
            try:
                last = self.client.api_call(account.auth_index, "POST", url, antigravity_headers(), data=data)
            except ManagementAuthError:
                raise
            except (ManagementError, NetworkError) as exc:
                last = exc
                continue
            status, body, _header = _unwrap_body(last)
            if status == 429:
                break
            if status == 200 and isinstance(body, dict) and isinstance(body.get("groups"), list) and body["groups"]:
                break
        if isinstance(last, Exception):
            raise last
        return last

    def _mark_unfetched(self, account: Account, now: float) -> None:
        if account.fetched_at is None and account.failed_since is None:
            account.failed_since = now

    def _mark_accounts_unfetched(self, now: float) -> None:
        for account in self.accounts.values():
            self._mark_unfetched(account, now)

    def _apply_wrapper(self, account: Account, wrapper: object, now: float) -> None:
        status, body, header = _unwrap_body(wrapper)
        short = short_id(account.auth_index)
        if status == 200 and isinstance(body, dict):
            groups: list[QuotaGroup] = []
            h5 = wk = None
            if account.provider == "antigravity":
                groups = parse_antigravity_quota(body)
            elif account.provider == "claude":
                h5, wk = parse_claude_usage(body)
            else:
                h5, wk = parse_codex_usage(body)
            # An unrecognized 200 must not wipe the last numbers or look freshly fetched.
            if h5 is None and wk is None and not groups:
                self._mark_unfetched(account, now)
                self._backoff(account, now, None)
                LOG.warning("quota body for %s had no windows", short)
                return
            account.h5, account.wk, account.groups = h5, wk, groups
            account.fetched_at = now
            account.failed_since = None
            account.upstream_signin = False
            account.delay = self.quota_interval
            account.next_fetch_at = now + self.quota_interval
            if LOG.isEnabledFor(logging.DEBUG):
                parts = [(f"{account.provider} {g.name}", g.h5, g.wk) for g in groups] or [(account.provider, h5, wk)]
                for name, five, week in parts:
                    LOG.debug(
                        "account %s %s h5=%s wk=%s",
                        short,
                        name,
                        None if five is None else five.left,
                        None if week is None else week.left,
                    )
            return
        if status == 429:
            self._mark_unfetched(account, now)
            retry_after = retry_after_seconds(header, now)
            self._backoff(account, now, retry_after)
            LOG.info("account %s upstream 429, next try in %ss", short, int(account.delay))
            return
        if status in (401, 403):
            account.upstream_signin = True
            account.next_fetch_at = now + self.quota_interval
            LOG.info("account %s needs sign-in (upstream %s)", short, status)
            return
        self._mark_unfetched(account, now)
        self._backoff(account, now, None)
        if status == 200:
            LOG.warning("quota body for %s was not JSON", short)
            return
        LOG.info("account %s upstream HTTP %s", short, status if status is not None else "unknown")

    def _backoff(self, account: Account, now: float, retry_after: float | None) -> None:
        base = account.delay if account.delay > 0 else self.quota_interval
        delay = min(base * 2, MAX_BACKOFF)
        if retry_after is not None:
            delay = max(delay, retry_after)
        account.delay = delay
        account.next_fetch_at = now + delay

    def render(self, now: float) -> str:
        return render_line(list(self.accounts.values()), now, self.locked(now), self.last_auth_index)

    def run(self, max_ticks: int | None = None) -> None:
        next_quota = self.clock()
        next_queue = self.clock()
        next_send = self.clock()
        next_open = self.clock()
        # Per-account quota calls keep their own 5-minute schedule; this only
        # sets how often the account list itself is re-read.
        credentials_every = min(CREDENTIALS_INTERVAL, self.quota_interval)
        ticks = 0
        while True:
            now = self.clock()
            if now >= next_quota:
                self.refresh_quotas(now)
                now = self.clock()
                if self.locked(now):
                    next_quota = self.locked_until
                else:
                    next_quota = now + (credentials_every if self.ready else STARTUP_RETRY)
            if now >= next_queue:
                self.poll_queue(now)
                now = self.clock()
                next_queue = self.locked_until if self.locked(now) else now + self.send_interval
            sent = (False, next_send, next_open)
            if self.ready or self.once or self.dry_run:
                sent = self._emit(now, lambda: self.render(now), next_send, next_open)
            next_send, next_open = sent[1], sent[2]
            if self.once and sent[0]:
                self._close_port()
                return
            if self.once and not self.dry_run and self._port is None and now < next_open:
                return
            ticks += 1
            if max_ticks is not None and ticks >= max_ticks:
                self._close_port()
                return
            self.sleep(TICK)

    def _emit(self, now: float, render, next_send: float, next_open: float):
        """Send when due. `render` builds the line, so idle ticks skip the JSON work."""
        if self.dry_run:
            if now >= next_send:
                self.stdout.write(render())
                self.stdout.flush()
                return True, now + self.send_interval, next_open
            return False, next_send, next_open

        wrote = False
        if self._port is None:
            if now < next_open:
                return False, next_send, next_open
            self._port = self._open_port()
            if self._port is None:
                return False, next_send, now + SERIAL_RETRY
            self._rx.clear()
            if not self._write(render()):
                return False, next_send, self.clock() + SERIAL_RETRY
            wrote = True
            next_send = self.clock() + self.send_interval

        if self._port is None:
            return wrote, next_send, next_open
        if self._device_missing():
            self._serial_note("missing", logging.INFO, "screen unplugged; will reconnect when it's back")
            self._drop_port()
            return wrote, next_send, self.clock() + SERIAL_RETRY
        try:
            hello = pump_hello(self._port, self._rx)
        except PortError:
            self._serial_note("read-failed", logging.WARNING, "serial read failed; reconnecting")
            self._drop_port()
            return wrote, next_send, self.clock() + SERIAL_RETRY
        # Hello asks for a line immediately. The connect write above already
        # covered the interval send, so don't write that one twice.
        if hello or (not wrote and now >= next_send):
            if not self._write(render()):
                return False, next_send, self.clock() + SERIAL_RETRY
            wrote = True
            next_send = self.clock() + self.send_interval
        return wrote, next_send, next_open

    def _serial_note(self, state: str, level: int, msg: str, *args) -> None:
        if state != self._serial_state:
            self._serial_state = state
            LOG.log(level, msg, *args)

    def _open_port(self):
        path = self.port_path or self.port_finder()
        if not path:
            self._serial_note("missing", logging.INFO, "no screen on USB (VID 303A); checking every 5s")
            return None
        try:
            port = self.opener(path)
        except Exception as exc:
            if _is_serial_error(exc):
                self._serial_note(
                    "busy:" + path, logging.WARNING, "could not open %s (in use?); retrying every 5s", path
                )
                return None
            raise
        # A board that keeps refusing writes would otherwise log a connect every retry.
        if self._write_failures == 0:
            self._serial_note("connected:" + path, logging.INFO, "serial connected on %s", path)
        return port

    def _device_missing(self) -> bool:
        port = self._port
        if port is None:
            return True
        if getattr(port, "is_open", True) is False:
            return True
        path = getattr(port, "port", None)
        return isinstance(path, str) and path.startswith("/dev/") and not os.path.exists(path)

    def _write(self, line: str) -> bool:
        data = line.encode("utf-8")
        if data.count(b"\n") != 1 or not data.endswith(b"\n") or b"\r" in data or b" " in data:
            LOG.warning("skipping unsafe serial line")
            return True
        # A dropped port may have left a partial line on the board. A leading newline ends it.
        payload = b"\n" + data if self._resync_newline else data
        try:
            pending = payload
            while pending:
                written = self._port.write(pending)
                if written is None or written == len(pending):
                    break
                if written <= 0:
                    raise PortError("short write")
                pending = pending[written:]
        except Exception as exc:
            if _is_serial_error(exc):
                if self._write_failures == 0:
                    LOG.warning("serial write failed; retrying every 5s")
                self._write_failures += 1
                self._drop_port()
                return False
            raise
        if self._write_failures:
            LOG.info("serial writes working again after %s failure(s)", self._write_failures)
            self._write_failures = 0
        self._resync_newline = False
        return True

    def _drop_port(self) -> None:
        self._resync_newline = True
        self._close_port()

    def _close_port(self) -> None:
        port, self._port = self._port, None
        if port is None:
            return
        try:
            port.dtr = False
            port.rts = False
        except Exception:
            pass
        try:
            port.close()
        except Exception:
            pass


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="usage_helper.py",
        description="Send Claude, Codex and Antigravity usage to the round screen",
    )
    parser.add_argument("--fake", action="store_true", help="canned numbers, no admin API")
    parser.add_argument("--dry-run", action="store_true", help="print lines to stdout")
    parser.add_argument("--once", action="store_true", help="one cycle, then exit")
    parser.add_argument("--port", default=None, help="serial device (default: USB VID 303A)")
    parser.add_argument("--base-url", default="http://127.0.0.1:8317")
    parser.add_argument("--quota-interval", type=float, default=QUOTA_INTERVAL)
    parser.add_argument("--send-interval", type=float, default=SEND_INTERVAL)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    if args.quota_interval <= 0 or args.send_interval <= 0:
        parser.error("intervals must be positive")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(args.verbose)
    helper = Helper(args)
    try:
        helper.run()
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
