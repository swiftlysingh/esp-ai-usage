#pragma once
#include "lvgl.h"

/* Player cover edge in pixels. helper/music_helper.py sends covers at this size. */
#define MUSIC_COVER 176

typedef struct {
    char title[81], artist[65];
    bool active;
    uint32_t art;
} music_row_t;

typedef struct {
    bool playing, screen;
    char view[16], title[81], artist[65], status[48], heading[48];
    int pos, duration, page, pages, count;
    uint32_t rev, art;
    music_row_t rows[3];
} music_state_t;

const lv_image_dsc_t *music_art(uint32_t id);
bool music_chunk(const char *line);
unsigned music_art_revision(void);
