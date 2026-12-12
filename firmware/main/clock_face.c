#include "clock_face.h"

#include <stdio.h>
#include <time.h>
#include "lvgl.h"

LV_FONT_DECLARE(font_digits_88);

#define WHITE 0xf8fcff
#define MINT  0x65f2d6
#define GOLD  0xffb343
#define DELHI_OFFSET (5 * 3600 + 30 * 60)

static lv_obj_t *second_dot;
static struct tm primary;
static bool preview;
static int time_y, colon_x;

static lv_point_t polar(int x, int y, int angle, int radius)
{
    return (lv_point_t){
        x + ((lv_trigo_sin(angle) * radius + 16384) >> LV_TRIGO_SHIFT),
        y - ((lv_trigo_cos(angle) * radius + 16384) >> LV_TRIGO_SHIFT),
    };
}

static lv_point_t radial(int angle, int radius)
{
    return polar(206, 206, angle, radius);
}

static void stroke(lv_layer_t *layer, lv_point_t a, lv_point_t b, int width, uint32_t color)
{
    lv_draw_line_dsc_t line;
    lv_draw_line_dsc_init(&line);
    line.p1 = (lv_point_precise_t){a.x, a.y};
    line.p2 = (lv_point_precise_t){b.x, b.y};
    line.color = lv_color_hex(color);
    line.width = width;
    line.round_start = line.round_end = true;
    lv_draw_line(layer, &line);
}

static void disc(lv_layer_t *layer, int x, int y, int radius, uint32_t color)
{
    lv_draw_rect_dsc_t rect;
    lv_draw_rect_dsc_init(&rect);
    rect.bg_color = lv_color_hex(color);
    rect.radius = LV_RADIUS_CIRCLE;
    lv_area_t area = {x - radius, y - radius, x + radius - 1, y + radius - 1};
    lv_draw_rect(layer, &rect, &area);
}

static void bezel(lv_event_t *event)
{
    lv_layer_t *layer = lv_event_get_layer(event);
    int minute = primary.tm_min * 6;
    int hour = primary.tm_hour % 12 * 30 + primary.tm_min / 2;

    lv_draw_arc_dsc_t arc;
    lv_draw_arc_dsc_init(&arc);
    arc.center = (lv_point_t){206, 206};
    arc.radius = 199;
    arc.width = 6;
    arc.color = lv_color_hex(0x213340);
    arc.start_angle = 0;
    arc.end_angle = 360;
    lv_draw_arc(layer, &arc);
    if (minute) {
        arc.color = lv_color_hex(MINT);
        arc.start_angle = 270;
        arc.end_angle = 270 + minute;
        arc.rounded = true;
        lv_draw_arc(layer, &arc);
    }
    for (int i = 0; i < 60; ++i) {
        int distance = (i * 6 - hour + 360) % 360;
        if (distance <= 5 || distance >= 355) continue;
        bool major = i % 5 == 0;
        stroke(layer, radial(i * 6, major ? 174 : 182), radial(i * 6, 186),
               major ? 6 : 3, major ? 0xb8c9d6 : 0x536577);
    }
    // The hour points inward, so the minute can still be read at noon.
    lv_draw_triangle_dsc_t hand;
    lv_draw_triangle_dsc_init(&hand);
    hand.color = lv_color_hex(GOLD);
    lv_point_t tip = radial(hour, 165);
    lv_point_t a = radial(hour - 5, 188), b = radial(hour + 5, 188);
    hand.p[0] = (lv_point_precise_t){a.x, a.y};
    hand.p[1] = (lv_point_precise_t){b.x, b.y};
    hand.p[2] = (lv_point_precise_t){tip.x, tip.y};
    lv_draw_triangle(layer, &hand);
    stroke(layer, radial(minute, 177), radial(minute, 196), 10, MINT);
    disc(layer, colon_x, time_y - 18, 8, WHITE);
    disc(layer, colon_x, time_y + 18, 8, WHITE);

    if (preview) {
        disc(layer, 144, 97, 18, GOLD);
        for (int angle = 0; angle < 360; angle += 45) {
            if (angle >= 135 && angle <= 180) continue;
            stroke(layer, polar(144, 97, angle, 25), polar(144, 97, angle, 31), 5, GOLD);
        }
        disc(layer, 159, 110, 16, 0xc2e1ff);
        stroke(layer, (lv_point_t){142, 116}, (lv_point_t){173, 116}, 22, 0xc2e1ff);
    }
}

static lv_obj_t *text(const char *value, int x, int y, const lv_font_t *font, uint32_t color)
{
    lv_obj_t *obj = lv_label_create(lv_screen_active());
    lv_label_set_text(obj, value);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_obj_align(obj, LV_ALIGN_CENTER, x - 206, y - 206);
    return obj;
}

static void digits(void)
{
    char pair[2][4];
    lv_point_t size[2];
    strftime(pair[0], sizeof(pair[0]), "%H", &primary);
    strftime(pair[1], sizeof(pair[1]), "%M", &primary);
    for (int i = 0; i < 2; ++i)
        lv_text_get_size(&size[i], pair[i], &font_digits_88, 2, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);

    // Center the whole time, including narrow pairs like 11.
    const int scale = 279;
    colon_x = 206 + (size[0].x - size[1].x) * scale / (2 * 256);
    for (int i = 0; i < 2; ++i) {
        lv_obj_t *obj = text(pair[i], colon_x, time_y, &font_digits_88, WHITE);
        lv_obj_align(obj, i ? LV_ALIGN_LEFT_MID : LV_ALIGN_RIGHT_MID,
                     i ? colon_x + 18 : colon_x - 18 - 412, time_y - 206);
        lv_obj_set_style_text_letter_space(obj, 2, 0);
        lv_obj_set_style_transform_pivot_x(obj, i ? 0 : lv_pct(100), 0);
        lv_obj_set_style_transform_pivot_y(obj, lv_pct(50), 0);
        lv_obj_set_style_transform_scale_x(obj, scale, 0);
        lv_obj_set_style_transform_scale_y(obj, 382, 0);
    }
}

void clock_face_second(int64_t now)
{
    lv_point_t p = radial(now % 60 * 6, 196);
    lv_obj_set_pos(second_dot, p.x - 7, p.y - 7);
}

void clock_face_draw(int64_t now, int tz, bool weather, bool delhi)
{
    time_t here = now + tz, there = now + DELHI_OFFSET;
    struct tm secondary;
    gmtime_r(delhi ? &there : &here, &primary);
    gmtime_r(delhi ? &here : &there, &secondary);
    preview = weather && !delhi;
    bool compact = preview || delhi;
    time_y = compact ? 194 : 206;

    lv_obj_t *dial = lv_obj_create(lv_screen_active());
    lv_obj_remove_style_all(dial);
    lv_obj_set_size(dial, 412, 412);
    lv_obj_set_clickable(dial, false);
    lv_obj_set_scrollable(dial, false);
    lv_obj_add_event_cb(dial, bezel, LV_EVENT_DRAW_MAIN, NULL);

    if (preview) {
        text("18°C", 243, 92, &lv_font_montserrat_48, WHITE);
        text("Demo", 244, 125, &lv_font_montserrat_20, 0xb8c9d6);
    } else if (delhi) {
        text("Delhi", 206, 99, &lv_font_montserrat_48, MINT);
    }
    digits();
    char date[32], other[32];
    strftime(date, sizeof(date), "%a %d %b", &primary);
    text(date, 206, compact ? 273 : 110, &lv_font_montserrat_36, WHITE);
    snprintf(other, sizeof(other), "%s %02d:%02d", delhi ? "Local" : "Delhi", secondary.tm_hour, secondary.tm_min);
    text(other, 206, compact ? 314 : 302, &lv_font_montserrat_36, MINT);

    second_dot = lv_obj_create(lv_screen_active());
    lv_obj_remove_style_all(second_dot);
    lv_obj_set_size(second_dot, 14, 14);
    lv_obj_set_style_radius(second_dot, LV_RADIUS_CIRCLE, 0);
    lv_obj_set_style_bg_color(second_dot, lv_color_hex(WHITE), 0);
    lv_obj_set_style_bg_opa(second_dot, LV_OPA_COVER, 0);
    lv_obj_set_clickable(second_dot, false);
    clock_face_second(now);
}
