#!/usr/bin/env python3
"""Exercise the real USB board. Stop the LaunchAgent first; no credentials needed."""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "helper"))
import usage_helper as helper


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--output", default="artifacts/board-e2e.json")
    args = parser.parse_args()
    path = args.port or helper.find_espressif_port()
    if not path:
        raise SystemExit("No Espressif USB board found")
    checks = []
    port = helper.open_serial(path)
    port.timeout = 0.1
    # Discard any buffered boot output from flashing before testing reconnects.
    until = time.monotonic() + 1
    while time.monotonic() < until:
        port.read(4096)
    last_revision = None

    def exchange(name, raw, expected, fragments=False):
        nonlocal last_revision
        if fragments:
            for offset in range(0, len(raw), 13):
                port.write(raw[offset:offset + 13])
                time.sleep(0.005)
        else:
            port.write(raw)
        deadline = time.monotonic() + 5
        response = None
        while time.monotonic() < deadline:
            line = port.readline()
            if not line:
                continue
            try:
                response = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                if last_revision is None:
                    continue
                raise AssertionError(f"Unexpected board output during {name}: {line!r}")
            if last_revision is None and response.get("hello"):
                continue
            break
        assert response is not None, f"No board reply for {name}"
        for key, value in expected.items():
            assert response.get(key) == value, (name, response, expected)
        if response.get("ack"):
            if last_revision is not None:
                assert response["revision"] == last_revision + 1, ("Board reset or committed an invalid frame", response)
            last_revision = response["revision"]
        checks.append({"name": name, "response": response})
        print(f"PASS {name}", flush=True)

    now = time.time()
    sample = helper.render_line(list(helper.fake_accounts(now).values()), now, False, helper.FAKE_LAST).encode()
    try:
        exchange("three sample accounts", sample, {"ack": 1, "accounts": 3})
        exchange("malformed JSON rejected", b'{bad}\n', {"error": "invalid_frame"})
        exchange("unsupported version rejected", b'{"v":2,"now":1,"accounts":[]}\n', {"error": "invalid_frame"})
        exchange("oversize frame rejected", b'x' * 2100 + b'\n', {"error": "frame_too_long"})
        exchange("recovers after oversize", sample, {"ack": 1, "accounts": 3})
        exchange("fragmented frame accepted", sample, {"ack": 1, "accounts": 3}, fragments=True)
        row = {"id": "test", "p": "claude", "label": "test", "st": "ok"}

        def frame(rows):
            return (json.dumps({"v": 1, "now": int(now), "accounts": rows}, separators=(",", ":")) + '\n').encode()

        exchange("unknown windows accepted", frame([row]), {"ack": 1, "accounts": 1})
        exchange("invalid percentage rejected", frame([dict(row, h5={"left": 101})]), {"error": "invalid_frame"})
        exchange("unknown status rejected", frame([dict(row, st="invalid")]), {"error": "invalid_frame"})
        exchange("eleven accounts rejected", frame([dict(row, id=str(i)) for i in range(11)]), {"error": "invalid_frame"})
        exchange("deep JSON rejected", b'[' * 20 + b'0' + b']' * 20 + b'\n', {"error": "invalid_frame"})
        exchange("ten accounts accepted", frame([dict(row, id=str(i)) for i in range(10)]), {"ack": 1, "accounts": 10})
        for state in ("cooldown", "error", "signin", "stale", "ok"):
            exchange(f"{state} status accepted", frame([dict(row, st=state)]), {"ack": 1, "accounts": 1})
        port.close()
        port = helper.open_serial(path)
        port.timeout = 0.1
        exchange("reopen without resetting board", sample, {"ack": 1, "accounts": 3})
        exchange("empty live account list", frame([]), {"ack": 1, "accounts": 0})
        exchange("clock needs an offset", b'{"v":1,"now":1,"clock":true,"accounts":[]}\n', {"error": "invalid_frame"})
        exchange("clock rejects a partial minute offset",
                 b'{"v":1,"now":1,"clock":true,"tz":30,"accounts":[]}\n', {"error": "invalid_frame"})
        clock = helper.Helper(helper.parse_args(["--clock"]))
        exchange("clock sync", clock.render(time.time()).encode(), {"ack": 1, "clock": True}, fragments=True)
    finally:
        port.close()

    replies = bytearray()
    class RecordingPort:
        def __init__(self, raw):
            self.raw = raw
        def __getattr__(self, name):
            return getattr(self.raw, name)
        def read(self, size):
            chunk = self.raw.read(size)
            replies.extend(chunk)
            return chunk

    # Run the actual helper loop, discovery, serial writer and reader long enough
    # for all four sample-data pages to auto-cycle. No mocked USB methods.
    helper_args = helper.parse_args(["--fake", "--send-interval", "2", "--quota-interval", "2"] + (["--port", args.port] if args.port else []))
    app = helper.Helper(helper_args, opener=lambda name: RecordingPort(helper.open_serial(name)))
    started = time.monotonic()
    app.run(max_ticks=int(45 / helper.TICK) + 1)
    messages = [json.loads(line) for line in replies.splitlines() if line.strip()]
    assert len(messages) >= 15, messages
    for message in messages:
        assert message.get("ack") == 1 and message.get("accounts") == 3, message
    revisions = [item["revision"] for item in messages]
    assert revisions[0] == last_revision + 1 and all(b == a + 1 for a, b in zip(revisions, revisions[1:])), revisions
    checks.append({"name": "real helper fake-mode loop and auto-cycle stability", "acks": len(messages), "seconds": round(time.monotonic() - started, 1)})
    with helper.open_serial(path) as port:
        port.timeout = 0.1
        last_revision = revisions[-1]
        exchange("back to the clock", clock.render(time.time()).encode(), {"ack": 1, "clock": True})
    result = {"result": "passed", "timestamp": int(time.time()), "port": path, "checks": checks,
              "limits": ["No camera inspection of LCD colors, clipping or touch.", "Physical unplug and ten-minute offline timer not exercised.", "No live provider quotas without signed-in accounts."]}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + '\n')
    print(f"PASS helper loop; saved {output}")


if __name__ == "__main__":
    main()
