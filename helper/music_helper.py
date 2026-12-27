#!/usr/bin/env python3
"""Mac login helper. Owns the USB port even when the music app is closed."""
import asyncio
import ctypes as ct
from functools import lru_cache
from io import BytesIO
import json
import logging
import plistlib
import os
from pathlib import Path
import struct
import subprocess
import time
from urllib.parse import urlsplit
import http.client

from PIL import Image, ImageOps
import serial
from serial.tools.list_ports import comports
import usb1

from music import Dial
from native_host import HOME, SOCKET
from usage_helper import ESPRESSIF_VID, open_serial, PortError

APP = Path.home() / "Applications/Helium Apps.localized/YouTube Music.app"
USB_ID = (ESPRESSIF_VID, 0x1001)
COVER = 176  # MUSIC_COVER in firmware/main/music.h
LOG = logging.getLogger("music")


def display_awake():
    displays = (ct.c_uint32 * 32)()
    count = ct.c_uint32()
    if cg.CGGetOnlineDisplayList(len(displays), displays, ct.byref(count)):
        return True
    return any(not cg.CGDisplayIsAsleep(d) for d in displays[:count.value])


@lru_cache(maxsize=32)
def artwork(url, size):
    # Never follow a page-supplied URL to a local service or forward cookies.
    src = urlsplit(url)
    if src.scheme != "https" or src.netloc not in {
        "lh3.googleusercontent.com", "i.ytimg.com", "i9.ytimg.com", "yt3.ggpht.com", "yt3.googleusercontent.com",
    }:
        return b""
    conn = http.client.HTTPSConnection(src.netloc, timeout=4)
    try:
        conn.request("GET", src.path + ("?" + src.query if src.query else ""))
        response = conn.getresponse()
        if response.status != 200:
            return b""
        with Image.open(BytesIO(response.read(2_000_000))) as img:
            if img.width * img.height > 8_000_000:
                return b""
            tile = ImageOps.fit(img, (size, size)).convert("RGB")
            return b"".join(struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3))
                            for r, g, b in tile.getdata())
    finally:
        conn.close()


def packet(data):
    raw = json.dumps(data, separators=(",", ":")).encode()
    return struct.pack("<I", len(raw)) + raw


async def receive(reader):
    length, = struct.unpack("<I", await reader.readexactly(4))
    if length > 1_048_576:
        raise ValueError("oversize native message")
    message = json.loads(await reader.readexactly(length))
    if not isinstance(message, dict):
        raise ValueError("invalid native message")
    return message


class Remote:
    def __init__(self, dial):
        self.dial = dial
        self.player = self.usb = self.pending = None
        self.buffer = bytearray()
        self.next_open = self.last_sent = self.last_launch = self.notice_until = 0
        self.sampled = 0
        self.screen = True
        self.notice = ""
        self.wanted, self.sent = {}, {}
        self.transfer = None
        self.retry_art = True
        self.last_frame = None
        self.last_duty = None
        self.usb_serial = None
        self.display_id = dial.cache.with_name("display.serial")
        self.write_timeouts = 0

    def launch(self, *, ensure_running=False):
        now = time.monotonic()
        if now - self.last_launch >= 10 and APP.exists():
            self.last_launch = now
            try:
                if ensure_running:
                    with (APP / "Contents/Info.plist").open("rb") as info:
                        bundle = plistlib.load(info)["CFBundleIdentifier"]
                    running = subprocess.run(["/usr/bin/lsappinfo", "find", "bundleid=" + bundle],
                                             capture_output=True, timeout=3)
                    if running.stdout.strip().startswith(b"ASN:"):
                        return
                subprocess.run(["/usr/bin/open", "-g", str(APP)], timeout=5, check=False)
            except (OSError, subprocess.TimeoutExpired, KeyError, plistlib.InvalidFileException):
                LOG.warning("Could not launch YouTube Music")

    def send(self, command):
        if self.player:
            self.player.write(packet(command))
        elif command["cmd"] in ("play", "select"):
            self.pending = (time.monotonic() + 15, command)
            self.launch()
        else:
            self.launch()

    async def browser(self, reader, writer):
        # Only one standalone app window can drive the dial.
        if self.player:
            writer.close()
            return
        self.player = writer
        LOG.info("Music app connected")
        try:
            writer.write(packet({"pins": list(self.dial.pins)}))
            while True:
                msg = await asyncio.wait_for(receive(reader), timeout=90)
                kind = msg.get("type")
                if kind == "state":
                    self.sampled = time.monotonic()
                    self.dial.update(msg)
                    if self.pending:
                        deadline, command = self.pending
                        self.pending = None
                        if time.monotonic() < deadline:
                            self.send(command)
                elif kind in ("pin", "unpin"):
                    self.dial.pin(msg.get("playlist"), kind == "unpin")
                    writer.write(packet({"pins": list(self.dial.pins)}))
                elif kind == "error":
                    self.notice, self.notice_until = str(msg.get("status", "")), time.monotonic() + 6
                self.refresh()
        except (asyncio.IncompleteReadError, OSError, ValueError, TimeoutError):
            pass
        finally:
            LOG.info("Music app disconnected")
            writer.close()
            self.player = None
            self.dial.disconnect()
            self.refresh()

    def close_usb(self):
        if self.usb:
            asyncio.get_running_loop().remove_reader(self.usb.fileno())
            self.usb.close()
            self.usb = None
            self.last_duty = None
        if self.transfer:
            self.transfer.cancel()
        self.wanted, self.sent = {}, {}
        self.next_open = time.monotonic() + 3

    def recover_usb(self):
        # After a Mac restart the serial port can reopen with its writes still
        # stuck. Re-enumerate only a display that has acknowledged music mode.
        try:
            if not self.usb_serial or self.display_id.read_text() != self.usb_serial:
                return
            with usb1.USBContext() as context:
                handle = context.openByVendorIDAndProductID(*USB_ID)
                if handle and handle.getSerialNumber() == self.usb_serial:
                    LOG.warning("Three write timeouts, reconnecting the display over USB")
                    handle.resetDevice()
        except (OSError, usb1.USBError) as exc:
            LOG.warning("Could not reconnect the display over USB: %s", exc)

    def write(self, data):
        try:
            if self.usb.write(data) == len(data):
                return True
        except serial.SerialTimeoutException:
            self.close_usb()
            self.write_timeouts += 1
            # Try once per stall, even if ordinary port retries keep timing out.
            if self.write_timeouts == 3:
                self.recover_usb()
            return False
        except (OSError, serial.SerialException):
            pass
        self.close_usb()
        return False

    def read(self):
        try:
            data = self.usb.read(1024)
            if not data:
                self.close_usb()
                return
        except (OSError, serial.SerialException):
            self.close_usb()
            return
        self.buffer.extend(data)
        while b"\n" in self.buffer and self.usb:
            line, _, self.buffer = self.buffer.partition(b"\n")
            if len(line) > 256:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            if msg.get("hello") == 1:
                self.sent.clear()
                self.refresh(force=True)
            elif "cmd" in msg:
                self.notice_until = 0
                command = self.dial.command(msg)
                if command:
                    self.send(command)
                self.refresh()
            elif msg.get("ack") == 1 and "music" in msg:
                self.write_timeouts = 0
                if self.last_duty is None and self.usb_serial:
                    try:
                        self.display_id.write_text(self.usb_serial)
                    except OSError as exc:
                        LOG.warning("Could not save display serial number: %s", exc)
                if msg.get("duty") != self.last_duty:
                    self.last_duty = msg.get("duty")
                    LOG.info("Display acknowledged music mode, backlight duty %s", self.last_duty)
            elif "error" in msg:
                LOG.warning("Display rejected a frame")
                if msg["error"] == "invalid_art" and self.retry_art:
                    self.retry_art = False
                    self.sent.clear()
                    self.refresh(force=True)
        if len(self.buffer) > 1024:
            self.buffer.clear()

    def refresh(self, force=False):
        if not self.usb:
            return
        now = time.monotonic()
        state, wanted = self.dial.frame(self.screen, self.notice if now < self.notice_until else "")
        if force or state != self.last_frame or now - self.last_sent >= 4:
            self.last_frame = state
            if state["playing"]:
                state = dict(state, pos=min(state["duration"] or 864000,
                                            state["pos"] + int(now - self.sampled)))
            line = json.dumps(state, separators=(",", ":")).encode() + b"\n"
            if len(line) > 2000 or not self.write(line):
                return
            self.last_sent = now
        if self.wanted != wanted:
            self.retry_art = True
        if force or self.wanted != wanted:
            self.wanted = wanted
            if self.transfer:
                self.transfer.cancel()
            self.transfer = asyncio.create_task(self.covers())

    async def covers(self):
        for slot, (key, url) in self.wanted.items():
            if self.sent.get(slot) == key:
                continue
            try:
                raw = await asyncio.to_thread(artwork, url, 52 if slot else COVER)
            except (ValueError, OSError, http.client.HTTPException, Image.DecompressionBombError):
                continue
            for offset in range(0, len(raw), 896):
                header = f"@{slot}{key:08x}{offset:04x}"
                if not self.write((header + raw[offset:offset+896].hex() + "\n").encode()):
                    return
                # Yield to taps and avoid overrunning the ESP's 4096-byte receive ring.
                await asyncio.sleep(.012)
            if raw:
                self.sent[slot] = key

    async def run(self):
        SOCKET.unlink(missing_ok=True)
        async with await asyncio.start_unix_server(self.browser, path=SOCKET):
            self.launch(ensure_running=True)
            while True:
                self.screen = display_awake()
                if not self.player and self.screen and time.monotonic() - self.last_launch >= 60:
                    self.launch(ensure_running=True)
                if self.usb is None and time.monotonic() >= self.next_open:
                    self.next_open = time.monotonic() + 3
                    devices = [p for p in comports() if (p.vid, p.pid) == USB_ID]
                    if len(devices) == 1:
                        port = devices[0]
                        if self.usb_serial != port.serial_number:
                            self.usb_serial = port.serial_number
                            self.write_timeouts = 0
                        try:
                            self.usb = open_serial(port.device)
                            self.buffer.clear()
                            asyncio.get_running_loop().add_reader(self.usb.fileno(), self.read)
                            if self.write(b"\n"):
                                self.refresh(force=True)
                        except (PortError, OSError, serial.SerialException):
                            self.close_usb()
                self.refresh()
                await asyncio.sleep(1)


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    cg = ct.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cg.CGDisplayIsAsleep.restype = ct.c_bool
    asyncio.run(Remote(Dial(HOME / "library.json")).run())
