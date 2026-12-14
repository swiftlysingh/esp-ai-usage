#pragma once
#include "lvgl.h"
lv_display_t *board_init(void);
void board_load_clock_face(bool *weather, bool *delhi);
void board_save_clock_face(bool weather, bool delhi);
