#include "ui.h"
#include "model.h"

#include <math.h>
#include <stdio.h>
#include <string.h>
#include "esp_lvgl_port.h"
#include "esp_timer.h"
#include "lvgl.h"

#define FG 0xf2f0eb
#define MUTED 0xa4abb4
#define TRACK 0x232831
#define BG 0x0e1116

static usage_model_t data;
static int page;
static uint32_t revision;
static bool offline;
static int64_t last_page_us;
static lv_obj_t *reset_h5, *reset_wk;

static lv_obj_t *label(const char *text, int x, int y, int width, const lv_font_t *font, uint32_t color)
{
    lv_obj_t *obj = lv_label_create(lv_screen_active());
    lv_label_set_text(obj, text);
    lv_label_set_long_mode(obj, LV_LABEL_LONG_DOT);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_width(obj, width);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(obj, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_clickable(obj, false);
    return obj;
}

static lv_obj_t *text(const char *str, int x, int y, int width, const lv_font_t *font, uint32_t color,
                      lv_text_align_t align)
{
    lv_obj_t *obj = label(str, x, y, width, font, color);
    lv_obj_set_style_text_align(obj, align, 0);
    lv_obj_set_height(obj, lv_font_get_line_height(font));
    return obj;
}

static uint32_t window_color(const usage_account_t *a, usage_window_t w)
{
    if (offline || a->status == STATUS_STALE || !w.known) return MUTED;
    if (w.left < 10) return 0xf17878;
    if (w.left < 25) return 0xf2c46d;
    return a->claude ? 0xe7a17c : 0x85d9b2;
}

static lv_obj_t *ring(int x, int y, int size, int stroke, usage_window_t w, uint32_t color)
{
    lv_obj_t *arc = lv_arc_create(lv_screen_active());
    lv_obj_set_pos(arc, x, y);
    lv_obj_set_size(arc, size, size);
    lv_arc_set_rotation(arc, 135);
    lv_arc_set_bg_angles(arc, 0, 270);
    lv_arc_set_range(arc, 0, 100);
    lv_arc_set_value(arc, w.known ? w.left : 0);
    lv_obj_set_style_arc_width(arc, stroke, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, stroke, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(arc, lv_color_hex(TRACK), LV_PART_MAIN);
    lv_obj_set_style_arc_color(arc, lv_color_hex(color), LV_PART_INDICATOR);
    lv_obj_set_style_bg_opa(arc, LV_OPA_TRANSP, LV_PART_KNOB);
    lv_obj_set_clickable(arc, false);
    return arc;
}

static const char *status_text(const usage_account_t *a)
{
    if (offline) return "Mac helper offline";
    switch (a->status) {
    case STATUS_COOLDOWN: return "Cooling down";
    case STATUS_ERROR: return "Usage unavailable";
    case STATUS_SIGNIN: return "Sign in on your Mac";
    case STATUS_STALE: return "Waiting for fresh usage";
    default: return a->last ? "Last used" : "Up to date";
    }
}

static void countdown(lv_obj_t *obj, const char *name, usage_window_t w, int64_t now)
{
    if (!obj) return;
    char text[80];
    if (!w.known || !w.reset) snprintf(text, sizeof(text), "%s reset unknown", name);
    else if (w.reset <= now) snprintf(text, sizeof(text), "%s awaiting refresh", name);
    else {
        long long minutes = (w.reset - now + 59) / 60;
        if (minutes >= 1440) snprintf(text, sizeof(text), "%s resets in %lldd %lldh", name, minutes / 1440, minutes / 60 % 24);
        else if (minutes >= 60) snprintf(text, sizeof(text), "%s resets in %lldh %lldm", name, minutes / 60, minutes % 60);
        else snprintf(text, sizeof(text), "%s resets in %lldm", name, minutes);
    }
    lv_label_set_text(obj, text);
}

#define PER_OVERVIEW 4
#define CLAUDE_COLOR 0xe7a17c
#define CODEX_COLOR 0x85d9b2
#define AMBER 0xf2c46d

static int overview_pages(void) { return data.count > 1 ? (data.count + PER_OVERVIEW - 1) / PER_OVERVIEW : 0; }
/* Spread accounts evenly across overview pages (5 -> 3 + 2, not 4 + 1). */
static int per_overview(void)
{
    int pages = overview_pages();
    return pages ? (data.count + pages - 1) / pages : 0;
}
static int page_count(void) { return data.count ? overview_pages() + data.count : 0; }

/* Each account's color: provider hue, a different shade per account of that provider. */
static uint32_t account_color(int index)
{
    static const uint32_t claude[] = {0xe7a17c, 0xc9774f, 0xf3c6a8};
    static const uint32_t codex[] = {0x85d9b2, 0x4cb487, 0xb8ecd3};
    const usage_account_t *a = &data.accounts[index];
    int k = 0;
    for (int i = 0; i < index; ++i) k += data.accounts[i].claude == a->claude;
    return (a->claude ? claude : codex)[k % 3];
}

static uint32_t level_color(const usage_account_t *a, usage_window_t w, uint32_t base)
{
    if (offline || a->status == STATUS_STALE || !w.known) return MUTED;
    if (w.left < 10) return 0xf17878;
    if (w.left < 25) return AMBER;
    return base;
}

static uint32_t dim(uint32_t color)
{
    return lv_color_to_u32(lv_color_mix(lv_color_hex(color), lv_color_hex(BG), 150)) & 0xffffff;
}

/* Arc covering part of the circle: `span` degrees clockwise from `start`
 * (LVGL angles: 0 = 3 o'clock). Filled in proportion to the percent left. */
static void sector_arc(int radius, int stroke, int start, int span, usage_window_t w, uint32_t color)
{
    lv_obj_t *arc = ring(206 - radius, 206 - radius, radius * 2, stroke, w, color);
    lv_arc_set_rotation(arc, start);
    lv_arc_set_bg_angles(arc, 0, span);
    lv_obj_set_style_arc_color(arc, lv_color_hex(0x181c22), LV_PART_MAIN);
}

static bool shows_numbers(const usage_account_t *a)
{
    return offline || a->status == STATUS_OK || a->status == STATUS_STALE;
}

static const char *short_status(const usage_account_t *a)
{
    return a->status == STATUS_COOLDOWN ? "cooling" : a->status == STATUS_SIGNIN ? "sign in" : "error";
}

/* "2h 05m", "45m", "3d 4h" */
static void fmt_until(char *out, size_t size, int64_t seconds)
{
    long long m = seconds > 0 ? (seconds + 59) / 60 : 0;
    if (m >= 1440) snprintf(out, size, "%lldd %lldh", m / 1440, m / 60 % 24);
    else if (m >= 60) snprintf(out, size, "%lldh %02lldm", m / 60, m % 60);
    else snprintf(out, size, "%lldm", m);
}

/* Overview: the circle is split into one slice per account. Each slice has its own
 * arc pair on the rim (thick = 5-hour, thin = weekly) and a big number inside.
 * The bottom stays open for the page number. */
static void overview_slices(int first, int n)
{
    const int start0 = 120, total = 300;
    /* Slices run clockwise from bottom-left. Map them so accounts read naturally:
     * 3 -> top, left, right; 4 -> top-left, top-right, bottom-left, bottom-right. */
    static const int order2[] = {0, 1}, order3[] = {1, 0, 2}, order4[] = {2, 0, 1, 3};
    const int *order = n == 4 ? order4 : n == 3 ? order3 : order2;
    int gap = n > 1 ? 8 : 0;
    int span = (total - gap * (n - 1)) / n;
    int d = n == 2 ? 88 : n == 3 ? 106 : 104;
    int bw = n <= 2 ? 176 : n == 3 ? 150 : 128;
    const lv_font_t *big = n <= 3 ? &lv_font_montserrat_48 : &lv_font_montserrat_40;
    int big_h = n <= 3 ? 50 : 42;
    int64_t now = model_now(&data);
    for (int k = 0; k < n; ++k) {
        int idx = first + order[k];
        const usage_account_t *a = &data.accounts[idx];
        uint32_t base = account_color(idx);
        int s0 = start0 + k * (span + gap);
        sector_arc(201, 14, s0 % 360, span, a->h5, level_color(a, a->h5, base));
        sector_arc(201 - 14 - 3, 6, s0 % 360, span, a->wk, dim(level_color(a, a->wk, base)));

        double mid = (s0 + span / 2.0) * M_PI / 180.0;
        int cx = 206 + (int)lround(d * cos(mid)), cy = 206 + (int)lround(d * sin(mid));
        int h = 22 + big_h + 20 + 20, y = cy - h / 2, x = cx - bw / 2;
        char str[48], when[24];
        snprintf(str, sizeof(str), "%s%s", a->label, a->last ? " \xE2\x80\xA2" : "");
        text(str, x, y, bw, &lv_font_montserrat_20, base, LV_TEXT_ALIGN_CENTER);

        if (shows_numbers(a)) {
            if (a->h5.known) snprintf(str, sizeof(str), "%d%%", a->h5.left); else snprintf(str, sizeof(str), "--");
            text(str, x, y + 20, bw, big, level_color(a, a->h5, FG), LV_TEXT_ALIGN_CENTER);
        } else {
            text(short_status(a), x, y + 26, bw, &lv_font_montserrat_28,
                 a->status == STATUS_ERROR ? 0xf17878 : AMBER, LV_TEXT_ALIGN_CENTER);
        }
        int line3 = y + 20 + big_h;
        if (a->wk.known || shows_numbers(a)) {
            if (a->wk.known) snprintf(str, sizeof(str), "week %d%%", a->wk.left); else snprintf(str, sizeof(str), "week --");
            text(str, x, line3, bw, &lv_font_montserrat_16, level_color(a, a->wk, MUTED), LV_TEXT_ALIGN_CENTER);
        }

        /* Line 4: when this account's 5-hour window resets, or when a cooldown ends. */
        str[0] = '\0';
        if (a->status == STATUS_COOLDOWN && a->retry > now) {
            fmt_until(when, sizeof(when), a->retry - now);
            snprintf(str, sizeof(str), "back in %s", when);
        } else if (shows_numbers(a) && a->h5.known && a->h5.reset > now) {
            fmt_until(when, sizeof(when), a->h5.reset - now);
            snprintf(str, sizeof(str), LV_SYMBOL_REFRESH " %s", when);
        }
        if (str[0]) text(str, x, line3 + 20, bw, &lv_font_montserrat_16, MUTED, LV_TEXT_ALIGN_CENTER);
    }
}

static void overview(int index)
{
    int first = index * per_overview();
    int n = data.count - first;
    if (n > per_overview()) n = per_overview();
    overview_slices(first, n);
    if (offline) label("helper offline", 126, 338, 160, &lv_font_montserrat_16, AMBER);
}

static void draw(void)
{
    lv_obj_t *screen = lv_screen_active();
    lv_obj_clean(screen);
    reset_h5 = reset_wk = NULL;
    if (!data.received || !data.count) {
        ring(56, 56, 300, 8, (usage_window_t){0}, MUTED);
        label(!data.received ? "Waiting for Mac" : "No accounts yet", 66, 151, 280, &lv_font_montserrat_28, FG);
        label(!data.received ? "Connect the USB helper" : "Add Claude or Codex\nin CLIProxyAPI on your Mac", 76, 200, 260, &lv_font_montserrat_16, MUTED);
        if (offline) label("Mac helper offline", 76, 260, 260, &lv_font_montserrat_14, MUTED);
        return;
    }
    if (page < overview_pages()) overview(page);
    else {
        const usage_account_t *a = &data.accounts[page - overview_pages()];
        ring(26, 26, 360, 14, a->h5, window_color(a, a->h5));
        ring(48, 48, 316, 10, a->wk, window_color(a, a->wk));
        label(a->claude ? "CLAUDE" : "CODEX", 110, 100, 192, &lv_font_montserrat_20, window_color(a, a->h5));
        label(a->label, 106, 128, 200, &lv_font_montserrat_16, MUTED);
        char text[64];
        if (a->h5.known) snprintf(text, sizeof(text), "%d%%", a->h5.left);
        else snprintf(text, sizeof(text), "--");
        label(text, 96, 153, 220, &lv_font_montserrat_48, FG);
        label("5-hour left", 106, 206, 200, &lv_font_montserrat_16, MUTED);
        if (a->wk.known) snprintf(text, sizeof(text), "Weekly %d%% left", a->wk.left);
        else snprintf(text, sizeof(text), "Weekly unknown");
        label(text, 86, 234, 240, &lv_font_montserrat_20, FG);
        reset_h5 = label("", 80, 268, 252, &lv_font_montserrat_14, MUTED);
        reset_wk = label("", 80, 288, 252, &lv_font_montserrat_14, MUTED);
        label(status_text(a), 76, 322, 260, &lv_font_montserrat_14, MUTED);
    }
    char footer[64];
    snprintf(footer, sizeof(footer), "%d / %d", page + 1, page_count());
    label(footer, 156, 370, 100, &lv_font_montserrat_14, MUTED);
}

static void change_page(int direction)
{
    if (!data.count) return;
    page = (page + direction + page_count()) % page_count();
    last_page_us = esp_timer_get_time();
    draw();
}

static void input(lv_event_t *event)
{
    if (lv_event_get_code(event) == LV_EVENT_GESTURE) {
        lv_indev_t *indev = lv_indev_active();
        lv_dir_t direction = lv_indev_get_gesture_dir(indev);
        if (direction == LV_DIR_LEFT || direction == LV_DIR_RIGHT) change_page(direction == LV_DIR_LEFT ? 1 : -1);
        lv_indev_wait_release(indev);
    } else if (lv_event_get_code(event) == LV_EVENT_SHORT_CLICKED) change_page(1);
}

static void tick(lv_timer_t *timer)
{
    model_snapshot(&data);
    bool new_offline = model_offline(&data);
    bool changed = revision != data.revision || offline != new_offline;
    revision = data.revision;
    offline = new_offline;
    if (page >= page_count()) page = 0;
    int64_t now_us = esp_timer_get_time();
    if (data.count && now_us - last_page_us >= 10000000) change_page(1);
    else if (changed) draw();
    if (data.count && page >= overview_pages()) {
        const usage_account_t *a = &data.accounts[page - overview_pages()];
        countdown(reset_h5, "5-hour", a->h5, model_now(&data));
        countdown(reset_wk, "Weekly", a->wk, model_now(&data));
    }
}

void ui_start(void)
{
    lvgl_port_lock(0);
    lv_obj_t *screen = lv_screen_active();
    lv_obj_set_style_bg_color(screen, lv_color_hex(BG), 0);
    lv_obj_set_scrollable(screen, false);
    lv_obj_set_clickable(screen, true);
    lv_obj_add_event_cb(screen, input, LV_EVENT_SHORT_CLICKED, NULL);
    lv_obj_add_event_cb(screen, input, LV_EVENT_GESTURE, NULL);
    last_page_us = esp_timer_get_time();
    draw();
    lv_timer_create(tick, 250, NULL);
    lvgl_port_unlock();
}
