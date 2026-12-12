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

The clock renders include the weather demo, the clean face, Delhi, midnight,
noon and wide and narrow digit pairs. The simulator checks each face across
1,440 minutes and checks 366 dates for overlap with the hands.

Each usage scenario renders every page twice. `01-two-p0.png` is overview A
(default, 5-hour only); `01-two-week-p0.png` is overview B (thin weekly rings).
The detail pages are p1 and p2 in either set. Long-press any overview to toggle
styles in RAM; `ui_set_overview_style(bool)` provides the same control to the
simulator. One account has an overview followed by its detail page too.
