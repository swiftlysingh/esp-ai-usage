#pragma once

#include <stdbool.h>
#include <stdint.h>

void clock_face_draw(int64_t now, int tz, bool weather, bool delhi);
void clock_face_second(int64_t now);
