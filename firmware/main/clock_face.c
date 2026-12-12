#include "clock_face.h"

#include <time.h>
#include "lvgl.h"

LV_FONT_DECLARE(font_digits_88);

#define WHITE 0xf8fcff
#define LILAC 0xc5baff
#define GOLD  0xffba48
#define MINT  0x54f6de
#define DELHI_OFFSET (5 * 3600 + 30 * 60)
#define TIME_Y 184
#define SKY_TOP 290
#define SKY_RADIUS 240

static struct tm primary, secondary;
static bool preview;
static int colon_x;
static uint32_t time_color;

static lv_point_t radial(int angle, int radius)
{
    return (lv_point_t){
        206 + ((lv_trigo_sin(angle) * radius + 16384) >> LV_TRIGO_SHIFT),
        206 - ((lv_trigo_cos(angle) * radius + 16384) >> LV_TRIGO_SHIFT),
    };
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

static void arc(lv_layer_t *layer, int y, int radius, int width, int start, int end, uint32_t color)
{
    lv_draw_arc_dsc_t dsc;
    lv_draw_arc_dsc_init(&dsc);
    dsc.center = (lv_point_t){206, y};
    dsc.radius = radius;
    dsc.width = width;
    dsc.start_angle = start;
    dsc.end_angle = end;
    dsc.rounded = true;
    dsc.color = lv_color_hex(color);
    lv_draw_arc(layer, &dsc);
}

// The sky belongs to the smaller time. The sun and moon each cross it in 12 hours.
static void sky(lv_layer_t *layer)
{
    int hour = secondary.tm_hour;
    bool night = !preview && (hour < 6 || hour >= 18);
    bool twilight = !preview && (hour == 6 || hour == 7 || hour == 16 || hour == 17);
    int minutes = (hour + 6) % 12 * 60 + secondary.tm_min;
    int x = 206 + (preview ? 0 : (minutes - 360) / 4);
    // Approximate the shallow part of the horizon without floating-point math.
    int y = SKY_TOP - 5 + (x - 206) * (x - 206) / (2 * SKY_RADIUS);

    if (preview) {
        disc(layer, 194, 274, 22, GOLD);
        disc(layer, 194, 289, 15, WHITE);
        disc(layer, 212, 282, 20, WHITE);
        disc(layer, 230, 288, 13, WHITE);
    } else if (night) {
        disc(layer, x, y - 6, 21, 0xece8ff);
        disc(layer, x + 10, y - 15, 19, 0x000000);
        disc(layer, x + 15, y - 18, 3, LILAC);
        disc(layer, x + 27, y - 30, 2, WHITE);
    } else {
        disc(layer, x, y, 28, GOLD);
    }

    // Only the upper edge of this circle is visible through the round glass.
    lv_draw_rect_dsc_t land;
    lv_draw_rect_dsc_init(&land);
    land.radius = LV_RADIUS_CIRCLE;
    lv_color_t colors[] = {
        lv_color_hex(night ? 0x7854ff : twilight ? 0xf65030 : 0x009bd4),
        lv_color_hex(night ? 0x08051c : twilight ? 0x220828 : 0x021229)
    };
    lv_grad_init_stops(&land.bg_grad, colors, NULL, (uint8_t[]){0, 49}, 2);
    lv_grad_vertical_init(&land.bg_grad);
    lv_area_t planet = {206 - SKY_RADIUS, SKY_TOP, 206 + SKY_RADIUS - 1, SKY_TOP + 2 * SKY_RADIUS - 1};
    lv_draw_rect(layer, &land, &planet);
    arc(layer, SKY_TOP + SKY_RADIUS, SKY_RADIUS, 3, 210, 330,
        night ? 0xcab8ff : twilight ? 0xffb656 : 0x65e8ff);
}

static bool near_index(int index, int angle)
{
    int delta = (index * 30 - angle + 360) % 360;
    return delta <= 6 || delta >= 354;
}

static void bezel(lv_event_t *event)
{
    lv_layer_t *layer = lv_event_get_layer(event);
    sky(layer);
    int minute = primary.tm_min * 6;
    int hour = primary.tm_hour % 12 * 30 + primary.tm_min / 2;
    for (int i = 0; i < 12; ++i) {
        if (near_index(i, hour) || near_index(i, minute)) continue;
        lv_point_t p = radial(i * 30, 190);
        disc(layer, p.x, p.y, i % 3 ? 4 : 5, 0x63717e);
    }
    lv_point_t h = radial(hour, 177);
    disc(layer, h.x, h.y, 11, GOLD);
    // Separate radii keep both markers visible even at noon.
    arc(layer, 206, 202, 9, 270 + minute - 4, 270 + minute + 4, MINT);
    disc(layer, colon_x, TIME_Y - 20, 8, time_color);
    disc(layer, colon_x, TIME_Y + 20, 8, time_color);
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
        lv_obj_t *obj = text(pair[i], colon_x, TIME_Y, &font_digits_88, time_color);
        lv_obj_align(obj, i ? LV_ALIGN_LEFT_MID : LV_ALIGN_RIGHT_MID,
                     i ? colon_x + 18 : colon_x - 18 - 412, TIME_Y - 206);
        lv_obj_set_style_text_letter_space(obj, 2, 0);
        lv_obj_set_style_transform_pivot_x(obj, i ? 0 : lv_pct(100), 0);
        lv_obj_set_style_transform_pivot_y(obj, lv_pct(50), 0);
        lv_obj_set_style_transform_scale_x(obj, scale, 0);
        lv_obj_set_style_transform_scale_y(obj, 410, 0);
    }
}

void clock_face_draw(int64_t now, int tz, bool weather, bool delhi)
{
    time_t here = now + tz, there = now + DELHI_OFFSET;
    gmtime_r(delhi ? &there : &here, &primary);
    gmtime_r(delhi ? &here : &there, &secondary);
    preview = weather && !delhi;

    lv_obj_t *dial = lv_obj_create(lv_screen_active());
    lv_obj_remove_style_all(dial);
    lv_obj_set_size(dial, 412, 412);
    lv_obj_set_clickable(dial, false);
    lv_obj_set_scrollable(dial, false);
    lv_obj_add_event_cb(dial, bezel, LV_EVENT_DRAW_MAIN, NULL);

    char date[32], other[8];
    strftime(date, sizeof(date), "%a %d %b", &primary);
    strftime(other, sizeof(other), "%H:%M", &secondary);
    lv_obj_t *calendar = text(date, 206, 100, &lv_font_montserrat_36, 0xc4cfdd);
    lv_obj_set_style_text_letter_space(calendar, -1, 0);
    time_color = delhi ? LILAC : WHITE;
    digits();
    text(preview ? "18°C" : other, 206, 331, &lv_font_montserrat_48, WHITE);
}
