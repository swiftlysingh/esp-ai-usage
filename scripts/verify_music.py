"""Exercise the native messaging relay, helper and USB protocol on a pseudo-terminal."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import select
import sys
import threading
import time
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "helper"))
import music_helper as music


async def check(root):
    socket = root / "dial.sock"
    dial = music.Dial(root / "library.json")
    remote = music.Remote(dial)
    master, slave = os.openpty()
    remote.usb = music.open_serial(os.ttyname(slave))
    loop = asyncio.get_running_loop()
    loop.add_reader(remote.usb.fileno(), remote.read)
    lines = asyncio.Queue()
    rx = bytearray()

    def read():
        # macOS waits for the peer to drain a PTY during a large pyserial write.
        # Read independently, just as the real board does.
        while not stopped.is_set():
            if not select.select([master], [], [], .1)[0]:
                continue
            try:
                chunk = os.read(master, 4096)
            except OSError:
                return
            if not chunk:
                return
            rx.extend(chunk)
            while b"\n" in rx:
                end = rx.index(10)
                loop.call_soon_threadsafe(lines.put_nowait, json.loads(rx[:end]))
                del rx[:end+1]

    stopped = threading.Event()
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    async with await asyncio.start_unix_server(remote.browser, path=socket):
        host = await asyncio.create_subprocess_exec(
            sys.executable, "-c", "from native_host import relay; import sys; relay(sys.argv[1])",
            str(socket), cwd=Path(music.__file__).parent, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE)

        def touch(state, cmd, row=-1):
            os.write(master, json.dumps(dict(cmd=cmd, rev=state["rev"], row=row)).encode() + b"\n")

        try:
            assert await music.receive(host.stdout) == {"pins": []}
            song = dict(title="Kerala", artist="Bonobo", id="12345678901")
            live = dict(type="state", track=song, playing=True, pos=9, duration=237,
                        queue=[song, dict(id="", title="Husn", artist="Anuv   Jain")], index=0)
            host.stdin.write(music.packet(live))
            player = await lines.get()
            assert player["playing"] and player["title"] == song["title"]
            touch(player, "toggle")
            assert await music.receive(host.stdout) == {"cmd": "pause"}
            touch(player, "up")
            queue = await lines.get()
            assert queue["view"] == "queue" and len(queue["rows"]) == 2
            touch(player, "select", 0)  # A stale tap must never select the wrong track.
            touch(queue, "select", 1)
            selected = await music.receive(host.stdout)
            assert selected["index"] == 1 and selected["title"] == "Husn" and selected["artist"] == "Anuv   Jain"
            player = await lines.get()
            host.stdin.write(music.packet(dict(type="pin", playlist=dict(
                id="PL0123", title="Favorites", tracks=[song]))))
            assert await music.receive(host.stdout) == {"pins": ["PL0123"]}
            touch(player, "down")
            recent = await lines.get()
            assert recent["view"] == "recents" and len(recent["rows"]) == 1
            touch(recent, "left")
            touch(await lines.get(), "select", 0)
            playlist = await lines.get()
            assert playlist["view"] == "playlist"
            touch(playlist, "select", 0)
            assert await music.receive(host.stdout) == {"cmd": "select", "id": song["id"], "list": "PL0123"}
            await lines.get()
            remote.screen = False
            remote.refresh()
            assert not (await lines.get())["screen"]
            remote.screen = True
            os.write(master, b'boot text\n{"hello":1}\n')
            assert (await lines.get())["screen"]
            saved = music.Dial(dial.cache)
            assert saved.recent == dial.recent and saved.pins == dial.pins
            host.stdin.close()
            await host.wait()
            assert (await lines.get())["status"] == "Waiting for music app"
            assert not dial.queue
            print("Passed relay, serial, playback, stale taps, queue, pins, cache, display and reconnect checks")
        finally:
            if host.returncode is None:
                host.kill()
                await host.wait()
            remote.close_usb()
            stopped.set()
            reader.join(timeout=1)
            os.close(slave)
            os.close(master)


def check_board(path):
    """Use a dedicated port only after the installed helper has stopped."""
    def probe(awake, expected):
        state, _ = dial.frame(awake)
        dial.rev += 1
        state["rev"] = dial.rev
        port.write(json.dumps(state).encode() + b"\n")
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            line = port.readline()
            if b"ESP_ERROR_CHECK failed" in line or b"Guru Meditation" in line:
                raise RuntimeError("Firmware reset while changing brightness")
            if not line.startswith(b"{"):
                continue
            ack = json.loads(line)
            assert "error" not in ack, ack
            if ack.get("music") == dial.rev:
                print("Screen awake:", awake, "backlight duty:", ack["duty"])
                if expected is not None:
                    assert ack["duty"] == expected, ack
                return
        raise RuntimeError("No music acknowledgment from board")

    with tempfile.TemporaryDirectory() as tmp, music.open_serial(path) as port:
        port.timeout = 0.5
        dial = music.Dial(Path(tmp) / "test.json")
        dial.update(dict(track=dict(id="12345678901", title="USB check", artist="Music Dial"),
                         playing=False, pos=32, duration=120))
        port.write(b"\n")
        for awake, expected in [(True, 4915), (False, 82), (True, 4915)]:
            probe(awake, None)
            time.sleep(.6)
            probe(awake, expected)
        print("Checking timeout without Mac heartbeats")
        time.sleep(13)
        probe(True, 82)
        time.sleep(.6)
        probe(True, 4915)
        print("Passed hardware sleep and wake checks")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", help="Run backlight checks on an idle ESP serial port")
    args = parser.parse_args()
    if args.port:
        check_board(args.port)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(asyncio.wait_for(check(Path(tmp)), timeout=10))
