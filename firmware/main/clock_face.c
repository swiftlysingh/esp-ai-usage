#include "clock_face.h"

#include <math.h>
#include <time.h>
#include "lvgl.h"

LV_FONT_DECLARE(font_clock_129);
LV_FONT_DECLARE(font_clock_56);

#define WHITE 0xf8fcff
#define LILAC 0xc5baff
#define GOLD  0xffba48
#define MINT  0x54f6de
#define CORAL 0xe18a81
#define DELHI_OFFSET (5 * 3600 + 30 * 60)
#define SKY_TOP 276
#define SKY_RADIUS 240
#define SUNRISE_DEG (-0.833f)

static struct tm primary, secondary;
static float primary_sun, secondary_sun;
static bool preview;
static lv_point_precise_t inner, outer;

// NOAA's fractional-year approximation. UTC keeps the sun independent of DST.
static float elevation(const struct tm *utc, float lat, float lon)
{
    const float rad = M_PI / 180.0f;
    int year = utc->tm_year + 1900;
    bool leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    float minutes = utc->tm_hour * 60 + utc->tm_min;
    float g = 2 * M_PI / (leap ? 366 : 365) * (utc->tm_yday + minutes / 1440 - 0.5f);
    float eq = 229.18f * (0.000075f + 0.001868f * cosf(g) - 0.032077f * sinf(g)
                          - 0.014615f * cosf(2 * g) - 0.040849f * sinf(2 * g));
    float decl = 0.006918f - 0.399912f * cosf(g) + 0.070257f * sinf(g)
                 - 0.006758f * cosf(2 * g) + 0.000907f * sinf(2 * g)
                 - 0.002697f * cosf(3 * g) + 0.00148f * sinf(3 * g);
    float angle = (minutes + 4 * lon + eq - 720) * rad / 4;
    return asinf(sinf(lat * rad) * sinf(decl) + cosf(lat * rad) * cosf(decl) * cosf(angle)) / rad;
}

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

static uint32_t light_color(float sun, uint32_t night, uint32_t twilight, uint32_t day)
{
    // Warm at the horizon, fading to violet 9° below it or daylight 18° above it.
    float blend = (sun - SUNRISE_DEG) / (sun < SUNRISE_DEG ? -9 : 18);
    lv_color_t color = lv_color_hex(sun < SUNRISE_DEG ? night : day);
    return lv_color_to_int(lv_color_mix(color, lv_color_hex(twilight), 255 * fminf(1, blend)));
}

static void gradient(lv_layer_t *layer, int x, int y, int radius, uint32_t top, uint32_t bottom, uint8_t stop)
{
    lv_draw_rect_dsc_t rect;
    lv_draw_rect_dsc_init(&rect);
    rect.radius = LV_RADIUS_CIRCLE;
    lv_color_t colors[] = {lv_color_hex(top), lv_color_hex(bottom)};
    lv_grad_init_stops(&rect.bg_grad, colors, NULL, (uint8_t[]){0, stop}, 2);
    lv_grad_vertical_init(&rect.bg_grad);
    lv_area_t area = {x - radius, y - radius, x + radius - 1, y + radius - 1};
    lv_draw_rect(layer, &rect, &area);
}

static void sky(lv_layer_t *layer)
{
    float sun = secondary_sun;
    if (preview) {
        sun = 30;
        disc(layer, 194, 263, 19, GOLD);
        disc(layer, 194, 275, 13, WHITE);
        disc(layer, 210, 269, 17, WHITE);
        disc(layer, 226, 275, 12, WHITE);
    }

    // Only the upper edge of this circle is visible through the round glass.
    gradient(layer, 206, SKY_TOP + SKY_RADIUS, SKY_RADIUS,
             light_color(sun, 0x7854ff, 0xf65030, 0x009bd4),
             light_color(sun, 0x08051c, 0x220828, 0x021229), 49);
    arc(layer, SKY_TOP + SKY_RADIUS, SKY_RADIUS, 3, 210, 330,
        light_color(sun, 0xcab8ff, 0xffb656, 0x65e8ff));
}

static bool near_index(int index, int angle)
{
    int delta = (index * 30 - angle + 360) % 360;
    return delta <= 6 || delta >= 354;
}

static void hour_marker(lv_layer_t *layer, int hour)
{
    lv_point_t p = radial(hour, 176);
    uint32_t top = light_color(primary_sun, 0xf5fbff, 0xffedaf, 0xfffad6);
    uint32_t bottom = light_color(primary_sun, 0x9582ff, 0xff593c, 0xffac17);
    disc(layer, p.x, p.y, 15, 0);
    if (primary_sun < SUNRISE_DEG) {
        gradient(layer, p.x, p.y, 13, top, bottom, 255);
        disc(layer, p.x + 6, p.y - 5, 11, 0);
    } else {
        gradient(layer, p.x, p.y, 9, top, bottom, 255);
        for (int i = 0; i < 360; i += 45) {
            lv_point_t ray = radial(i, 13);
            disc(layer, p.x + ray.x - 206, p.y + ray.y - 206, 2, top);
        }
    }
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

    lv_draw_line_dsc_t hand;
    lv_draw_line_dsc_init(&hand);
    hand.p1 = inner;
    hand.p2 = outer;
    hand.color = lv_color_hex(CORAL);
    hand.width = 3;
    hand.round_start = hand.round_end = true;
    lv_draw_line(layer, &hand);

    // The seconds tip stays visible even when all three hands line up.
    hour_marker(layer, hour);
    arc(layer, 206, 198, 7, 270 + minute - 4, 270 + minute + 4, MINT);
}

static void invalidate_hand(void)
{
    int x = (inner.x + outer.x) / 2, y = (inner.y + outer.y) / 2;
    lv_area_t area = {x - 10, y - 10, x + 10, y + 10};
    lv_obj_invalidate_area(lv_screen_active(), &area);
}

void clock_face_sweep(int ms)
{
    // A whole degree skips over three pixels at the rim. Use the subsecond
    // angle and only ask the LCD for a refresh when a pixel actually moves.
    float angle = ms * (float)(M_PI / 30000);
    float x = sinf(angle), y = -cosf(angle);
    lv_point_precise_t a = {206 + lroundf(188 * x), 206 + lroundf(188 * y)};
    lv_point_precise_t b = {206 + lroundf(202 * x), 206 + lroundf(202 * y)};
    if (inner.x == a.x && inner.y == a.y && outer.x == b.x && outer.y == b.y) return;
    invalidate_hand();
    inner = a;
    outer = b;
    invalidate_hand();
}

static lv_obj_t *text(const char *value, int y, const lv_font_t *font, uint32_t color)
{
    lv_obj_t *obj = lv_label_create(lv_screen_active());
    lv_label_set_text(obj, value);
    lv_obj_set_style_text_font(obj, font, 0);
    lv_obj_set_style_text_color(obj, lv_color_hex(color), 0);
    lv_obj_align(obj, LV_ALIGN_CENTER, 0, y - 206);
    return obj;
}

void clock_face_draw(int64_t now_ms, int tz, bool weather, bool delhi)
{
    time_t epoch = now_ms / 1000, here = epoch + tz, there = epoch + DELHI_OFFSET;
    struct tm utc;
    gmtime_r(&epoch, &utc);
    gmtime_r(delhi ? &there : &here, &primary);
    gmtime_r(delhi ? &here : &there, &secondary);
    float sacramento = elevation(&utc, 38.58f, -121.49f);
    float delhi_sun = elevation(&utc, 28.61f, 77.21f);
    primary_sun = delhi ? delhi_sun : sacramento;
    secondary_sun = delhi ? sacramento : delhi_sun;
    preview = weather && !delhi;
    clock_face_sweep(now_ms % 60000);

    lv_obj_t *dial = lv_obj_create(lv_screen_active());
    lv_obj_remove_style_all(dial);
    lv_obj_set_size(dial, 412, 412);
    lv_obj_set_clickable(dial, false);
    lv_obj_set_scrollable(dial, false);
    lv_obj_add_event_cb(dial, bezel, LV_EVENT_DRAW_MAIN, NULL);

    char date[32], local[8], other[8];
    strftime(date, sizeof(date), "%a %d %b", &primary);
    strftime(local, sizeof(local), "%H:%M", &primary);
    strftime(other, sizeof(other), "%H:%M", &secondary);
    lv_obj_t *calendar = text(date, 100, &lv_font_montserrat_36, 0xc4cfdd);
    lv_obj_set_style_text_letter_space(calendar, -1, 0);
    text(local, 184, &font_clock_129, delhi ? LILAC : WHITE);
    if (preview) text("18°C", 318, &lv_font_montserrat_48, WHITE);
    else text(other, 318, &font_clock_56, WHITE);
}
