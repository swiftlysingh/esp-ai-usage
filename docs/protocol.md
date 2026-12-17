# USB protocol v1

In usage mode the helper sends one compact JSON record followed by LF every sixty seconds,
on connection, and after the board's hello. Maximum line size is 2000 bytes
including LF. The firmware buffer holds 2048 bytes and discards oversized frames
through the next newline. Up to ten accounts are accepted.

```json
{"v":1,"now":1793590000,"accounts":[{"id":"a1b2c3d4","p":"claude","label":"work","h5":{"left":72,"reset":1793596000},"wk":{"left":55,"reset":1794000000},"st":"ok","last":true}]}
```

`v`, `now`, and the `accounts` array are required. Optional top-level `tz` is an
integer offset in seconds east of UTC, for example `3600` or `-18000`. Missing
means unknown. The helper sends the Mac's current local offset. The display uses
it for weekly reset day and time; it does not infer future daylight-saving changes. Each account needs `id`,
`p` (`claude` or `codex`), `label`, and `st` (`ok`, `cooldown`, `error`, `signin`,
or `stale`). `h5` and `wk` are optional. Missing or null windows mean unknown,
never 100% remaining. A supplied window needs `left` between 0 and 100; `reset`
is an optional Unix timestamp. `retry` and `last` are optional. Account IDs are
short local identifiers; labels (the CLIProxyAPI note if set, else the email's
local part) are capped at twelve ASCII characters by the helper. No token, full email address, domain, or API key belongs in this frame.

The board accepts the entire snapshot atomically. Invalid messages leave the
previous snapshot intact. It uses the supplied clock plus monotonic elapsed
time for countdowns. Reset times in the past say "awaiting refresh" instead of
assuming the quota is full. Ten minutes without a valid frame marks the helper
offline. The helper independently marks account quotas stale fifteen minutes
after the last successful parse, or the first failure if no parse succeeded.

Board replies, each followed by LF:

```json
{"hello":1,"fw":"0.1.0"}
{"ack":1,"accounts":1,"revision":7}
{"error":"invalid_frame"}
{"error":"frame_too_long"}
```

The hello is sent once after board, LVGL, and USB setup. `revision` increments
only for accepted data frames and starts over after reboot. Acknowledgments
support hardware checks; the helper ignores them. ROM and bootloader text may
arrive before hello and must be ignored. The helper resends on hello, allowing
recovery when the board starts while its USB port is already open.

## Music mode

The Mac sends a snapshot on changes, on hello and at least every four seconds.
Each record fits the existing 2000-byte line limit. The board advances the
progress ring locally between snapshots.

```json
{"v":1,"music":true,"screen":true,"rev":12,"view":"player","title":"Kerala","artist":"Bonobo","playing":true,"pos":9,"duration":237,"page":0,"pages":1,"rows":[]}
{"ack":1,"music":12,"duty":4915}
{"cmd":"toggle","rev":12,"row":-1}
```

`screen` is true if any Mac display is awake. The acknowledgment reports the
current 13-bit backlight duty. The UI applies a new level on its next tick.
`pos` and `duration` are seconds. `view` can also be `recents`, `favorites`,
`playlist` or `queue`. The Mac sends a `heading`, optional `status` and up to
three rows with `title`, `artist`, `active` and a numeric `art` key.

Commands include `toggle`, `prev`, `next`, `browse`, `back`, `select`, `left`,
`right`, `up` and `down`. The Mac rejects stale revisions before resolving the
zero-based row against its own list. Video IDs and playback URLs stay on the Mac.

Artwork records begin with `@`, a one-digit slot, an eight-digit hex key and
a four-digit hex byte offset. The rest is lowercase hex for little-endian
RGB565 pixels followed by LF. Slot 0 is 128×128. Slots 1 through 3 are 52×52.
An offset of zero starts a transfer. The board displays only complete images.
