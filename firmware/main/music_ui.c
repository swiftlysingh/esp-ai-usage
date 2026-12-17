#include "music_ui.h"
#include <stdio.h>
#include <string.h>
#include "lvgl.h"

#define FG 0xffffff
#define MUTED 0xa0a0a5
#define DIM 0x6d6d72
#define INK 0x121214
#define CORAL 0xff4052
#define RED 0xf25f5c
#define C 206 /* screen centre */

/* Shared by drawing and hit testing so taps always match what's on screen. */
#define ART_Y 100
#define ART 128
#define CTRL_Y 290
#define PREV_X 112
#define NEXT_X 300
#define SIDE_D 60
#define PLAY_D 80
#define HEAD_Y 60
#define ROW_Y 135
#define ROW_STEP 73
#define ROW_H 72
#define ROW_X1 40
#define ROW_X2 372
#define FOOT_Y 350

/* Only these survive between draws; the DELETE hook clears them whenever anyone
 * cleans the screen, so music_progress never touches a freed object. */
static lv_obj_t *ring_arc, *time_label;

static void forget(lv_event_t *e) { *(lv_obj_t **)lv_event_get_user_data(e) = NULL; }

static void keep(lv_obj_t **slot, lv_obj_t *obj)
{
    *slot = obj;
    lv_obj_add_event_cb(obj, forget, LV_EVENT_DELETE, slot);
}

/* Inert objects: input falls through to the screen, where ui.c handles it. */
static lv_obj_t *inert(lv_obj_t *obj)
{
    lv_obj_set_clickable(obj, false);
    lv_obj_set_scrollable(obj, false);
    return obj;
}

static lv_obj_t *box(lv_obj_t *parent, int x, int y, int w, int h, int radius, uint32_t color, lv_opa_t opa)
{
    lv_obj_t *obj = lv_obj_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_set_pos(obj, x, y);
    lv_obj_set_size(obj, w, h);
    lv_obj_set_style_radius(obj, radius, 0);
    lv_obj_set_style_bg_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_bg_opa(obj, opa, 0);
    return inert(obj);
}

static lv_obj_t *circle(lv_obj_t *parent, int cx, int cy, int d, uint32_t color, lv_opa_t opa)
{
    return box(parent, cx - d / 2, cy - d / 2, d, d, LV_RADIUS_CIRCLE, color, opa);
}

/* One line (or `lines` lines) of text, vertically centred on cy, ellipsized to width. */
static lv_obj_t *text(lv_obj_t *parent, const char *str, int x, int cy, int w, int lines,
                      const lv_font_t *font, uint32_t color, lv_text_align_t align)
{
    int lh = lv_font_get_line_height(font);
    lv_obj_t *obj = lv_label_create(parent);
    lv_label_set_text(obj, str);
    lv_label_set_long_mode(obj, LV_LABEL_LONG_MODE_DOTS);
    lv_obj_set_pos(obj, x, cy - lh * lines / 2);
    lv_obj_set_size(obj, w, lh * lines);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_obj_set_style_text_align(obj, align, 0);
    return inert(obj);
}

/* Montserrat ships one weight; a 1px doubled draw reads as bold on this panel. */
static void bold(lv_obj_t *parent, const char *str, int x, int cy, int w, const lv_font_t *font, uint32_t color)
{
    text(parent, str, x, cy, w, 1, font, color, LV_TEXT_ALIGN_CENTER);
    text(parent, str, x + 1, cy, w, 1, font, color, LV_TEXT_ALIGN_CENTER);
}

static lv_obj_t *arc(lv_obj_t *parent, int cx, int cy, int radius, int stroke)
{
    int size = 2 * radius + stroke; /* LVGL sizes include the stroke */
    lv_obj_t *obj = lv_arc_create(parent);
    lv_obj_remove_style_all(obj);
    lv_obj_set_pos(obj, cx - size / 2, cy - size / 2);
    lv_obj_set_size(obj, size, size);
    lv_arc_set_rotation(obj, 270);
    lv_obj_set_style_arc_width(obj, stroke, LV_PART_MAIN);
    lv_obj_set_style_arc_width(obj, stroke, LV_PART_INDICATOR);
    lv_obj_set_style_arc_rounded(obj, true, LV_PART_INDICATOR);
    return inert(obj);
}

/* Fallback cover: a vinyl record with grooves, a coral label and a sheen. */
static void record(lv_obj_t *parent, int cx, int cy, int size, int radius)
{
    lv_obj_t *tile = box(parent, cx - size / 2, cy - size / 2, size, size, radius, 0x2a1713, LV_OPA_COVER);
    lv_obj_set_style_bg_grad_color(tile, lv_color_hex(0x0e0e11), 0);
    lv_obj_set_style_bg_grad_dir(tile, LV_GRAD_DIR_VER, 0);
    int d = size * 84 / 100;
    circle(parent, cx, cy, d, 0x0a0a0c, LV_OPA_COVER);
    for (int pct = 88; pct >= 64; pct -= 12) {
        lv_obj_t *groove = circle(parent, cx, cy, d * pct / 100, 0, LV_OPA_TRANSP);
        lv_obj_set_style_border_width(groove, 1, 0);
        lv_obj_set_style_border_color(groove, lv_color_hex(0x2c2c31), 0);
    }
    if (size >= 96) {
        lv_obj_t *sheen = arc(parent, cx, cy, d * 38 / 100, 2);
        lv_arc_set_bg_angles(sheen, 200, 250);
        lv_obj_set_style_arc_color(sheen, lv_color_hex(FG), LV_PART_MAIN);
        lv_obj_set_style_arc_opa(sheen, LV_OPA_20, LV_PART_MAIN);
        lv_obj_set_style_arc_rounded(sheen, true, LV_PART_MAIN);
        lv_obj_set_style_arc_opa(sheen, LV_OPA_TRANSP, LV_PART_INDICATOR);
    }
    lv_obj_t *label = circle(parent, cx, cy, d * 36 / 100, CORAL, LV_OPA_COVER);
    lv_obj_set_style_bg_grad_color(label, lv_color_hex(0xd9473a), 0);
    lv_obj_set_style_bg_grad_dir(label, LV_GRAD_DIR_VER, 0);
    circle(parent, cx, cy, LV_MAX(d * 7 / 100, 3), 0x0a0a0c, LV_OPA_COVER);
}

static void cover(lv_obj_t *parent, uint32_t id, int cx, int cy, int size, int radius)
{
    const lv_image_dsc_t *dsc = id ? music_art(id) : NULL;
    if (!dsc) {
        record(parent, cx, cy, size, radius);
        return;
    }
    lv_obj_t *img = inert(lv_image_create(parent));
    lv_image_set_src(img, dsc);
    lv_obj_set_pos(img, cx - size / 2, cy - size / 2);
    lv_obj_set_size(img, size, size);
    if (dsc->header.w != size || dsc->header.h != size) lv_image_set_inner_align(img, LV_IMAGE_ALIGN_COVER);
    lv_obj_set_style_radius(img, radius, 0); /* lv_image clips its pixels to this radius */
}

static void backdrop(lv_obj_t *parent)
{
    lv_obj_t *glow = box(parent, 0, 0, 412, 412, LV_RADIUS_CIRCLE, 0x1f0d15, LV_OPA_COVER);
    lv_obj_set_style_bg_grad_color(glow, lv_color_hex(0x000000), 0);
    lv_obj_set_style_bg_grad_dir(glow, LV_GRAD_DIR_VER, 0);
    lv_obj_set_style_bg_main_stop(glow, 0, 0);
    lv_obj_set_style_bg_grad_stop(glow, 230, 0);
}

static void fmt_time(char *out, size_t size, int s)
{
    if (s < 0) s = 0;
    if (s >= 3600) snprintf(out, size, "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60);
    else snprintf(out, size, "%d:%02d", s / 60, s % 60);
}

void music_progress(int pos, int duration)
{
    if (pos < 0) pos = 0;
    if (duration > 0 && pos > duration) pos = duration;
    if (ring_arc) lv_arc_set_value(ring_arc, duration > 0 ? (int)((int64_t)pos * 1000 / duration) : 0);
    if (!time_label) return;
    char str[32] = "", a[12], b[12];
    fmt_time(a, sizeof(a), pos);
    if (duration > 0) {
        fmt_time(b, sizeof(b), duration);
        snprintf(str, sizeof(str), "%s / %s", a, b);
    } else if (pos > 0) snprintf(str, sizeof(str), "%s", a);
    /* Skip identical text so the 1 s tick doesn't invalidate the label for nothing. */
    if (strcmp(str, lv_label_get_text(time_label))) lv_label_set_text(time_label, str);
}

static void button(lv_obj_t *parent, int cx, int d, const char *symbol, const lv_font_t *font,
                        uint32_t bg, lv_opa_t opa, uint32_t fg, int nudge)
{
    lv_obj_t *b = circle(parent, cx, CTRL_Y, d, bg, opa);
    text(b, symbol, nudge, d / 2, d, 1, font, fg, LV_TEXT_ALIGN_CENTER);
}

static void player(lv_obj_t *scr, const music_state_t *m)
{
    lv_obj_t *track = arc(scr, C, C, 198, 6);
    lv_arc_set_bg_angles(track, 0, 360);
    lv_obj_set_style_arc_color(track, lv_color_hex(0x30222a), LV_PART_MAIN);
    lv_obj_set_style_arc_opa(track, LV_OPA_TRANSP, LV_PART_INDICATOR);

    lv_obj_t *ring = arc(scr, C, C, 198, 6);
    lv_arc_set_bg_angles(ring, 0, 360);
    lv_arc_set_range(ring, 0, 1000);
    lv_arc_set_value(ring, 0);
    lv_obj_set_style_arc_opa(ring, LV_OPA_TRANSP, LV_PART_MAIN);
    lv_obj_set_style_arc_color(ring, lv_color_hex(CORAL), LV_PART_INDICATOR);
    keep(&ring_arc, ring);

    lv_obj_t *glow = box(scr, C - ART / 2, ART_Y - ART / 2, ART, ART, 24, 0x000000, LV_OPA_COVER);
    lv_obj_set_style_shadow_width(glow, 64, 0);
    lv_obj_set_style_shadow_spread(glow, 2, 0);
    lv_obj_set_style_shadow_color(glow, lv_color_hex(CORAL), 0);
    lv_obj_set_style_shadow_opa(glow, LV_OPA_40, 0);
    cover(scr, m->art, C, ART_Y, ART, 24);

    bold(scr, m->title[0] ? m->title : "Nothing playing", 56, 200, 300, &lv_font_montserrat_28, FG);
    text(scr, m->title[0] ? m->artist : "Play a song on Mac", 66, 233, 280, 1, &lv_font_montserrat_16, MUTED,
         LV_TEXT_ALIGN_CENTER);

    button(scr, PREV_X, SIDE_D, LV_SYMBOL_PREV, &lv_font_montserrat_20, FG, LV_OPA_10, FG, 0);
    button(scr, C, PLAY_D, m->playing ? LV_SYMBOL_PAUSE : LV_SYMBOL_PLAY, &lv_font_montserrat_28, FG,
           LV_OPA_COVER, INK, m->playing ? 0 : 3);
    button(scr, NEXT_X, SIDE_D, LV_SYMBOL_NEXT, &lv_font_montserrat_20, FG, LV_OPA_10, FG, 0);

    if (m->status[0]) {
        text(scr, m->status, 86, FOOT_Y, 240, 1, &lv_font_montserrat_14, MUTED, LV_TEXT_ALIGN_CENTER);
    } else {
        keep(&time_label, text(scr, "", 106, FOOT_Y, 200, 1, &lv_font_montserrat_16, MUTED, LV_TEXT_ALIGN_CENTER));
    }
    music_progress(m->pos, m->duration);
}

static bool is_player(const music_state_t *m) { return !m->view[0] || !strcmp(m->view, "player"); }

static int visible_rows(const music_state_t *m)
{
    int n = 0;
    while (n < 3 && n < m->count && m->rows[n].title[0]) ++n;
    return n;
}

static int row_y(int i) { return ROW_Y + i * ROW_STEP; }

static lv_obj_t *flex_row(lv_obj_t *parent, int cy, int gap)
{
    lv_obj_t *row = lv_obj_create(parent);
    lv_obj_remove_style_all(row);
    lv_obj_set_size(row, LV_SIZE_CONTENT, LV_SIZE_CONTENT);
    lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
    lv_obj_set_flex_align(row, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
    lv_obj_set_style_pad_column(row, gap, 0);
    lv_obj_align(row, LV_ALIGN_CENTER, 0, cy - C);
    return inert(row);
}

static void header(lv_obj_t *scr, const music_state_t *m)
{
    static const struct { const char *view, *heading; } names[] = {
        {"recents", "Recents"}, {"favorites", "Favorites"}, {"playlist", "Playlist"}, {"queue", "Up next"}};
    const char *heading = m->heading;
    for (size_t i = 0; !heading[0] && i < sizeof(names) / sizeof(names[0]); ++i)
        if (!strcmp(m->view, names[i].view)) heading = names[i].heading;

    lv_obj_t *row = flex_row(scr, HEAD_Y, 8);
    lv_obj_t *icon = inert(lv_label_create(row));
    /* A playlist is opened from favorites, so it reads as a step back; the rest are top-level lists. */
    lv_label_set_text(icon, strcmp(m->view, "playlist") ? LV_SYMBOL_AUDIO : LV_SYMBOL_LEFT);
    lv_obj_set_style_text_font(icon, &lv_font_montserrat_16, 0);
    lv_obj_set_style_text_color(icon, lv_color_hex(RED), 0);
    lv_obj_t *title = inert(lv_label_create(row));
    lv_label_set_text(title, heading[0] ? heading : "Music");
    lv_label_set_long_mode(title, LV_LABEL_LONG_MODE_DOTS);
    lv_obj_set_height(title, lv_font_get_line_height(&lv_font_montserrat_20));
    lv_obj_set_style_max_width(title, 210, 0);
    lv_obj_set_style_text_font(title, &lv_font_montserrat_20, 0);
    lv_obj_set_style_text_color(title, lv_color_hex(FG), 0);
}

static void equalizer(lv_obj_t *parent, int x, int cy)
{
    static const int heights[] = {10, 18, 7};
    for (int i = 0; i < 3; ++i)
        box(parent, x + i * 7, cy + 9 - heights[i], 4, heights[i], 2, CORAL, LV_OPA_COVER);
}

static void list_row(lv_obj_t *scr, const music_row_t *r, int cy)
{
    if (r->active) box(scr, ROW_X1, cy - ROW_H / 2 + 2, ROW_X2 - ROW_X1, ROW_H - 4, 22, CORAL, LV_OPA_20);
    cover(scr, r->art, 82, cy, 52, 12);
    int w = r->active ? 192 : 222;
    text(scr, r->title, 120, cy - 10, w, 1, &lv_font_montserrat_16, FG, LV_TEXT_ALIGN_LEFT);
    text(scr, r->artist, 120, cy + 12, w, 1, &lv_font_montserrat_14, MUTED, LV_TEXT_ALIGN_LEFT);
    if (r->active) equalizer(scr, 326, cy);
}

static void pager(lv_obj_t *scr, int page, int pages)
{
    if (page < 0) page = 0;
    if (page >= pages) page = pages - 1;
    if (pages > 7) {
        char str[32];
        snprintf(str, sizeof(str), "%d / %d", page + 1, pages);
        text(scr, str, 106, FOOT_Y, 200, 1, &lv_font_montserrat_14, MUTED, LV_TEXT_ALIGN_CENTER);
        return;
    }
    lv_obj_t *row = flex_row(scr, FOOT_Y, 6);
    for (int i = 0; i < pages; ++i) box(row, 0, 0, i == page ? 18 : 6, 6, 3, i == page ? CORAL : DIM, LV_OPA_COVER);
}

static const char *empty_text(const music_state_t *m)
{
    if (m->status[0]) return m->status;
    if (!strcmp(m->view, "recents")) return "Play a song on Mac";
    if (!strcmp(m->view, "favorites")) return "Pin a playlist on Mac";
    if (!strcmp(m->view, "queue")) return "Queue is empty";
    if (!strcmp(m->view, "playlist")) return "This playlist is empty";
    return "Nothing here yet";
}

static void browser(lv_obj_t *scr, const music_state_t *m)
{
    header(scr, m);
    int n = visible_rows(m);
    if (!n) {
        record(scr, C, 172, 72, 18);
        text(scr, empty_text(m), 76, 250, 260, 2, &lv_font_montserrat_20, FG, LV_TEXT_ALIGN_CENTER);
        return;
    }
    for (int i = 0; i < n; ++i) list_row(scr, &m->rows[i], row_y(i));
    if (m->pages > 1) pager(scr, m->page, m->pages);
    else if (m->status[0]) text(scr, m->status, 86, FOOT_Y, 240, 1, &lv_font_montserrat_14, MUTED, LV_TEXT_ALIGN_CENTER);
}

void music_draw(const music_state_t *m)
{
    lv_obj_t *scr = lv_screen_active();
    lv_obj_clean(scr); /* children only; DELETE hooks have now cleared ring_arc/time_label */
    backdrop(scr);
    if (is_player(m)) player(scr, m);
    else browser(scr, m);
}

static bool near(int x, int y, int cx, int cy, int r) { return (x - cx) * (x - cx) + (y - cy) * (y - cy) <= r * r; }

const char *music_tap(const music_state_t *m, int x, int y, int *row)
{
    if (is_player(m)) {
        const int pad = 12;
        if (x >= C - ART / 2 - pad && x <= C + ART / 2 + pad && y >= ART_Y - ART / 2 - pad && y <= ART_Y + ART / 2 + pad)
            return "browse";
        if (near(x, y, C, CTRL_Y, PLAY_D / 2 + pad)) return "toggle";
        if (near(x, y, PREV_X, CTRL_Y, SIDE_D / 2 + pad)) return "prev";
        if (near(x, y, NEXT_X, CTRL_Y, SIDE_D / 2 + pad)) return "next";
        return NULL;
    }
    if (y < row_y(0) - ROW_H / 2) return y >= HEAD_Y - 40 && x >= C - 140 && x <= C + 140 ? "back" : NULL;
    int n = visible_rows(m);
    for (int i = 0; i < n; ++i) {
        if (x >= ROW_X1 - 10 && x <= ROW_X2 + 10 && y >= row_y(i) - ROW_H / 2 && y <= row_y(i) + ROW_H / 2) {
            if (row) *row = i;
            return "select";
        }
    }
    return NULL;
}
