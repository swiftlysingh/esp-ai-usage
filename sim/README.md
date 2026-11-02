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
