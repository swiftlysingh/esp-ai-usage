#include "ui.h"
#include "model.h"
#include "board.h"
#include "music_ui.h"
#include "usb_link.h"
#include <string.h>
#include <stdio.h>
#include <time.h>
#include "esp_lvgl_port.h"
#include "esp_timer.h"
#include "lvgl.h"

#define FG 0xffffff
#define MUTED 0xa0a0a5
#define DIM 0x6d6d72
#define BG 0x000000
#define AMBER 0xf2c46d
#define RED 0xf17878
#define PER_OVERVIEW 4
LV_FONT_DECLARE(font_digits_88);
LV_FONT_DECLARE(font_digits_56);

static usage_model_t data;
static int page;
static uint32_t revision;
static bool offline, week_style;
static int64_t last_page_us;
static lv_obj_t *reset_h5, *reset_wk;

static lv_obj_t *label(const char *str, int x, int y, int width, const lv_font_t *font, uint32_t color)
{
    lv_obj_t *obj = lv_label_create(lv_screen_active());
    lv_label_set_text(obj, str);
    lv_label_set_long_mode(obj, LV_LABEL_LONG_DOT);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_width(obj, width);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(obj, LV_TEXT_ALIGN_CENTER, 0);
    lv_obj_set_clickable(obj, false);
    return obj;
}

static int overview_pages(void) { return (data.count + PER_OVERVIEW - 1) / PER_OVERVIEW; }
static int page_count(void) { return overview_pages() + data.count; }
static int provider_count(bool claude)
{
    int n = 0;
    for (int i = 0; i < data.count; ++i) n += data.accounts[i].claude == claude;
    return n;
}

static uint32_t account_color(int index, bool week)
{
    static const uint32_t claude[] = {0xe0784f, 0xf2a57f, 0xc25a35};
    static const uint32_t codex[] = {0x19c39c, 0x6fe0c3, 0x0e9c7c};
    const usage_account_t *a = &data.accounts[index];
    int shade = 0;
    for (int i = 0; i < index; ++i) shade += data.accounts[i].claude == a->claude;
    uint32_t c = (a->claude ? claude : codex)[shade % 3];
    if (!week) return c;
    if (!shade) return a->claude ? 0xb85f3e : 0x12927a;
    return lv_color_to_u32(lv_color_mix(lv_color_hex(c), lv_color_black(), 194)) & 0xffffff;
}

static uint32_t level_color(const usage_account_t *a, usage_window_t w, uint32_t base)
{
    if (offline || a->status != STATUS_OK || !w.known) return DIM;
    if (w.left < 10) return RED;
    if (w.left < 25) return AMBER;
    return base;
}

/* LVGL sizes include the stroke; radius here is the stroke's centre. */
static void ring(int radius, int stroke, usage_window_t w, uint32_t color, uint32_t track)
{
    int size = 2 * radius + stroke;
    lv_obj_t *arc = lv_arc_create(lv_screen_active());
    lv_obj_set_pos(arc, 206 - size / 2, 206 - size / 2);
    lv_obj_set_size(arc, size, size);
    lv_arc_set_rotation(arc, 270);
    lv_arc_set_bg_angles(arc, 0, 360);
    lv_arc_set_range(arc, 0, 100);
    lv_arc_set_value(arc, w.known ? w.left : 0);
    lv_obj_set_style_arc_width(arc, stroke, LV_PART_MAIN);
    lv_obj_set_style_arc_width(arc, stroke, LV_PART_INDICATOR);
    lv_obj_set_style_arc_color(arc, lv_color_hex(track), LV_PART_MAIN);
    lv_obj_set_style_arc_color(arc, lv_color_hex(color), LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(arc, true, LV_PART_INDICATOR);
    lv_obj_set_style_bg_opa(arc, LV_OPA_TRANSP, LV_PART_KNOB);
    lv_obj_set_clickable(arc, false);
}

static void account_ring(int idx, int radius, int stroke, bool week)
{
    const usage_account_t *a = &data.accounts[idx];
    usage_window_t w = week ? a->wk : a->h5;
    uint32_t track = a->claude ? (week ? 0x2a1a14 : 0x3a2219) : 0x10302a;
    if (offline || a->status != STATUS_OK) track = 0x222225;
    ring(radius, stroke, w, level_color(a, w, account_color(idx, week)), track);
}

static const char *status_text(const usage_account_t *a)
{
    if (offline) return "Mac helper offline";
    switch (a->status) {
    case STATUS_COOLDOWN: return "Cooling down";
    case STATUS_ERROR: return "Usage unavailable";
    case STATUS_SIGNIN: return "Sign in on your Mac";
    case STATUS_STALE: return "Waiting for fresh usage";
    default: return "left this session";
    }
}

static void fmt_until(char *out, size_t size, int64_t seconds)
{
    long long m = seconds > 0 ? (seconds + 59) / 60 : 0;
    if (m >= 1440) snprintf(out, size, "in %lldd %lldh", m / 1440, m / 60 % 24);
    else if (m >= 60) snprintf(out, size, "in %lldh %lldm", m / 60, m % 60);
    else snprintf(out, size, "in %lldm", m);
}

static void reset_text(char *out, size_t size, usage_window_t w, bool week)
{
    int64_t now = model_now(&data);
    if (!w.known || !w.reset) snprintf(out, size, "reset unknown");
    else if (w.reset <= now) snprintf(out, size, "awaiting refresh");
    else if (week && data.tz_known && w.reset - now > 86400) {
        time_t local = w.reset + data.tz;
        struct tm t;
        gmtime_r(&local, &t);
        static const char *days[] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
        int h = t.tm_hour % 12;
        if (!h) h = 12;
        if (t.tm_min) snprintf(out, size, "resets %s %d:%02d %s", days[t.tm_wday], h, t.tm_min, t.tm_hour < 12 ? "AM" : "PM");
        else snprintf(out, size, "resets %s %d %s", days[t.tm_wday], h, t.tm_hour < 12 ? "AM" : "PM");
    } else {
        char when[32];
        fmt_until(when, sizeof(when), w.reset - now);
        snprintf(out, size, "resets %s", when);
    }
}

static void update_countdowns(const usage_account_t *a)
{
    char when[64], str[96], value[12];
    reset_text(when, sizeof(when), a->h5, false);
    if (reset_h5) lv_label_set_text(reset_h5, when);
    reset_text(when, sizeof(when), a->wk, true);
    if (a->wk.known) snprintf(value, sizeof(value), "%d%%", a->wk.left);
    else snprintf(value, sizeof(value), "--");
    snprintf(str, sizeof(str), "week %s • %s", value, when);
    if (reset_wk) lv_label_set_text(reset_wk, str);
}

static void dots(void)
{
    int n = page_count();
    int spacing = n > 10 ? 7 : 14;
    int y = 337;
    if (page < overview_pages()) {
        int accounts = data.count - page * PER_OVERVIEW;
        if (accounts > PER_OVERVIEW) accounts = PER_OVERVIEW;
        y = accounts > 2 ? 303 : accounts == 2 ? 320 : 337;
    }
    for (int i = 0; i < n; ++i) {
        lv_obj_t *dot = lv_obj_create(lv_screen_active());
        lv_obj_remove_style_all(dot);
        lv_obj_set_size(dot, 6, 6);
        lv_obj_set_pos(dot, 203 + (2 * i - n + 1) * spacing / 2, y);
        lv_obj_set_style_radius(dot, LV_RADIUS_CIRCLE, 0);
        lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
        lv_obj_set_style_bg_color(dot, lv_color_hex(i == page ? FG : 0x555555), 0);
        lv_obj_set_clickable(dot, false);
    }
}

static void overview(int index)
{
    int first = index * PER_OVERVIEW;
    int n = data.count - first;
    if (n > PER_OVERVIEW) n = PER_OVERVIEW;
    int step = week_style ? (n > 2 ? 18 : 30) : 23;
    int stroke = week_style ? (n > 2 ? 12 : 18) : 18;
    for (int k = 0; k < n; ++k) {
        int r = 182 - k * step;
        account_ring(first + k, r, stroke, false);
        if (week_style) account_ring(first + k, r - stroke / 2 - 5, 4, true);
    }
    int top = n > 2 ? 142 : 155;
    lv_obj_t *caption = label(offline ? "MAC OFFLINE" : "5-HOUR LEFT", 100, n > 2 ? 116 : 126, 212, &lv_font_montserrat_14, offline ? AMBER : MUTED);
    lv_obj_set_style_text_letter_space(caption, 2, 0);
    for (int k = 0; k < n; ++k) {
        int idx = first + k;
        const usage_account_t *a = &data.accounts[idx];
        int width = n == 1 ? 220 : n > 2 ? 112 : 144;
        int x = n == 1 ? 96 : n > 2 ? 94 + (k % 2) * 112 : 62 + (k % 2) * 144;
        int y = top + (n > 2 ? k / 2 * 80 : 0);
        char str[32];
        bool numeric = offline || a->status == STATUS_OK || a->status == STATUS_STALE;
        if (numeric) {
            if (a->h5.known) snprintf(str, sizeof(str), "%d%%", a->h5.left);
            else snprintf(str, sizeof(str), "--");
        } else snprintf(str, sizeof(str), "%s", a->status == STATUS_COOLDOWN ? "cooling" : a->status == STATUS_SIGNIN ? "sign in" : "error");
        label(str, x, y, width, numeric ? (n > 2 ? &lv_font_montserrat_40 : &font_digits_56) : &lv_font_montserrat_20,
              numeric ? level_color(a, a->h5, account_color(idx, false)) : a->status == STATUS_ERROR ? RED : AMBER);
        label(provider_count(a->claude) == 1 ? (a->claude ? "Claude" : "Codex") : a->label,
              x, y + (n > 2 ? 40 : 53), width, &lv_font_montserrat_14, MUTED);
        if (week_style) {
            if (a->wk.known) snprintf(str, sizeof(str), "week %d%%", a->wk.left);
            else snprintf(str, sizeof(str), "week --");
            label(str, x, y + (n > 2 ? 57 : 70), width, &lv_font_montserrat_14, level_color(a, a->wk, account_color(idx, true)));
        }
    }
}

static void draw(void)
{
    lv_obj_clean(lv_screen_active());
    reset_h5 = reset_wk = NULL;
    if (!data.received || !data.count) {
        ring(180, 10, (usage_window_t){0}, DIM, 0x222225);
        label(!data.received ? "Waiting for Mac" : "No accounts yet", 66, 165, 280, &lv_font_montserrat_28, FG);
        label(!data.received ? "Connect the USB helper" : "Add Claude or Codex\non your Mac", 76, 211, 260, &lv_font_montserrat_16, MUTED);
        return;
    }
    if (page < overview_pages()) overview(page);
    else {
        int idx = page - overview_pages();
        const usage_account_t *a = &data.accounts[idx];
        account_ring(idx, 180, 22, false);
        account_ring(idx, 152, 10, true);
        lv_obj_t *title = label(a->claude ? "CLAUDE" : "CODEX", 100, 104, 212, &lv_font_montserrat_20, offline || a->status == STATUS_STALE ? DIM : account_color(idx, false));
        lv_obj_set_style_text_letter_space(title, 2, 0);
        if (provider_count(a->claude) > 1) label(a->label, 106, 130, 200, &lv_font_montserrat_14, MUTED);
        char str[16];
        if (a->h5.known) snprintf(str, sizeof(str), "%d%%", a->h5.left);
        else snprintf(str, sizeof(str), "--");
        label(str, 66, 147, 280, &font_digits_88, level_color(a, a->h5, FG));
        label(status_text(a), 76, 228, 260, &lv_font_montserrat_16,
              offline || a->status == STATUS_OK ? MUTED : a->status == STATUS_ERROR ? RED : AMBER);
        reset_h5 = label("", 66, 256, 280, &lv_font_montserrat_20, offline ? DIM : FG);
        reset_wk = label("", 61, 286, 290, &lv_font_montserrat_14, level_color(a, a->wk, account_color(idx, true)));
        update_countdowns(a);
    }
    dots();
}

void ui_set_overview_style(bool show_week)
{
    week_style = show_week;
    draw();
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
    if (data.music.rev) {
        if (offline) return;
        lv_indev_t *indev = lv_indev_active();
        const char *cmd = NULL;
        int row = -1;
        if (lv_event_get_code(event) == LV_EVENT_GESTURE) {
            switch (lv_indev_get_gesture_dir(indev)) {
            case LV_DIR_LEFT: cmd = "left"; break;
            case LV_DIR_RIGHT: cmd = "right"; break;
            case LV_DIR_TOP: cmd = "up"; break;
            case LV_DIR_BOTTOM: cmd = "down"; break;
            default: break;
            }
            lv_indev_wait_release(indev);
        } else if (lv_event_get_code(event) == LV_EVENT_SHORT_CLICKED) {
            lv_point_t p;
            lv_indev_get_point(indev, &p);
            cmd = music_tap(&data.music, p.x, p.y, &row);
        }
        if (cmd) usb_music_command(cmd, data.music.rev, row);
        return;
    }
    if (lv_event_get_code(event) == LV_EVENT_GESTURE) {
        lv_indev_t *indev = lv_indev_active();
        lv_dir_t direction = lv_indev_get_gesture_dir(indev);
        if (direction == LV_DIR_LEFT || direction == LV_DIR_RIGHT) change_page(direction == LV_DIR_LEFT ? 1 : -1);
        lv_indev_wait_release(indev);
    } else if (lv_event_get_code(event) == LV_EVENT_LONG_PRESSED && page < overview_pages()) {
        ui_set_overview_style(!week_style);
        last_page_us = esp_timer_get_time();
    } else if (lv_event_get_code(event) == LV_EVENT_SHORT_CLICKED) change_page(1);
}

static void tick(lv_timer_t *timer)
{
    static music_state_t previous;
    static unsigned art_revision;
    static int last_pos;
    model_snapshot(&data);
    music_state_t *m = &data.music;
    if (m->rev) {
        int elapsed = (esp_timer_get_time() - data.received_us) / 1000000;
        offline = elapsed >= 12;
        board_dim(offline || !m->screen);
        if (offline) {
            m->playing = false;
            strcpy(m->status, "Mac offline");
        }
        int pos = m->pos + (m->playing ? elapsed : 0);
        if (m->duration && pos > m->duration) pos = m->duration;
        previous.pos = m->pos;
        if (memcmp(&previous, m, sizeof(previous)) || art_revision != music_art_revision()) {
            previous = *m;
            art_revision = music_art_revision();
            music_draw(m);
            last_pos = -1;
        }
        if (pos != last_pos) music_progress(pos, m->duration);
        last_pos = pos;
        return;
    }
    board_dim(!data.received && esp_timer_get_time() >= 12000000);
    if (previous.rev) {
        previous.rev = 0;
        revision = 0;
    }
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
        update_countdowns(a);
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
    lv_obj_add_event_cb(screen, input, LV_EVENT_LONG_PRESSED, NULL);
    last_page_us = esp_timer_get_time();
    draw();
    lv_timer_create(tick, 80, NULL);
    lvgl_port_unlock();
}
