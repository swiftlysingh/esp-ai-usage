#pragma once
#include "lvgl.h"
lv_display_t *board_init(void);
unsigned board_duty(void);
void board_dim(bool dim);
