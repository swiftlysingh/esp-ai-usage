#pragma once
#include "music.h"

/* Rebuilds the music screen on the active LVGL screen (clears its children). */
void music_draw(const music_state_t *m);
/* Cheap 1 s update of the player's ring and time; no-op when the player isn't shown. */
void music_progress(int pos, int duration);
/* Maps a tap in 412x412 screen coordinates to a command, or NULL. "select" sets *row (0-based). */
const char *music_tap(const music_state_t *m, int x, int y, int *row);
