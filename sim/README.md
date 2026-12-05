# Screen simulator

Builds the firmware's real `ui.c` and `model.c` against LVGL on the Mac (no board
needed), feeds them sample usage lines, and saves every page as a round 412×412 PNG.

```sh
make -C sim run          # renders into sim/out/
open sim/out
```

Needs the firmware to have been built once (it reuses
`firmware/managed_components/lvgl__lvgl`) and ESP-IDF at `~/esp/esp-idf` for cJSON.
Scenarios live at the bottom of `sim_main.c`; add one to try a new layout or state.

Every scenario renders each page once: `01-two-p0.png` is the first account and
`01-two-p1.png` the second. `15-antigravity` has Claude, Codex and two Antigravity
accounts, one with both quota groups (p2 and p3) and one with Gemini only (p4).
The run ends by checking that bad quota groups are rejected, that a tap moves to
the next page, and that the reset countdown ticks.
