#include "music.h"

#include <stdlib.h>
#include <string.h>
#include "esp_lvgl_port.h"
#ifdef ESP_PLATFORM
#include "esp_heap_caps.h"
#endif

// Slot 0 holds the player cover. Each browser row has a smaller slot.
// Assemble a full frame separately so LVGL never draws a partially received image.
static lv_image_dsc_t covers[4];
static uint32_t keys[4];
static unsigned revision;

unsigned music_art_revision(void) { return revision; }

const lv_image_dsc_t *music_art(uint32_t id)
{
    if (id) for (int i = 0; i < 4; ++i) if (keys[i] == id) return &covers[i];
    return NULL;
}

static uint8_t *pixels(size_t size)
{
#ifdef ESP_PLATFORM
    return heap_caps_malloc(size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
#else
    return malloc(size);
#endif
}

static int hex(char c)
{
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    return -1;
}

// @<slot><8 hex digits of image ID><4 hex digits of byte offset><RGB565 hex>
_Static_assert(MUSIC_COVER * MUSIC_COVER * 2 <= 0x10000, "cover offsets must fit in 4 hex digits");
bool music_chunk(const char *line)
{
    static uint8_t *buf;
    static int slot;
    static uint32_t key;
    static size_t used;
    size_t n = strlen(line);
    if (n <= 14 || n % 2 || line[0] != '@' || line[1] < '0' || line[1] > '3') return false;
    uint32_t id = 0, offset = 0;
    for (int i = 2; i < 14; ++i) {
        int digit = hex(line[i]);
        if (digit < 0) return false;
        if (i < 10) id = id * 16 + digit;
        else offset = offset * 16 + digit;
    }
    if (offset == 0) {
        key = id;
        slot = line[1] - '0';
        used = 0;
        if (!buf) buf = pixels(MUSIC_COVER * MUSIC_COVER * 2);
    }
    unsigned width = slot ? 52 : MUSIC_COVER;
    size_t size = 2 * width * width;
    if (!buf || !id || key != id || slot != line[1] - '0' || used != offset ||
        used + (n - 14) / 2 > size) return false;
    for (size_t i = 14; i < n; i += 2) {
        int a = hex(line[i]), b = hex(line[i + 1]);
        if (a < 0 || b < 0) return false;
        buf[used++] = a * 16 + b;
    }
    if (used == size) {
        lv_image_dsc_t *cover = &covers[slot];
        uint8_t *dest = (uint8_t *)cover->data;
        if (!dest) dest = pixels(size);
        if (!dest) return false;
        lvgl_port_lock(0);
        memcpy(dest, buf, size);
        *cover = (lv_image_dsc_t){
            .header = {.magic = LV_IMAGE_HEADER_MAGIC, .cf = LV_COLOR_FORMAT_RGB565,
                       .w = width, .h = width, .stride = width * 2},
            .data = dest, .data_size = size,
        };
        keys[slot] = key;
        ++revision;
        lvgl_port_unlock();
    }
    return true;
}
