/* Desktop simulator for the round usage screen.
 *
 * Builds the firmware's real model.c and ui.c against LVGL on the Mac, feeds them
 * sample usage lines, and saves every page as a 412x412 PNG with the round mask
 * applied (pixels outside the glass are transparent).
 *
 * ui.c is included directly so the simulator can pick pages without adding test
 * hooks to the firmware.
 */
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

#include "lvgl.h"
#include "../firmware/main/ui.c"

#define W 412
#define H 412

int64_t sim_now_us = 1000000;

static bool saved_weather, saved_delhi;

void board_load_clock_face(bool *show_weather, bool *show_delhi)
{
    *show_weather = saved_weather;
    *show_delhi = saved_delhi;
}

void board_save_clock_face(bool show_weather, bool show_delhi)
{
    saved_weather = show_weather;
    saved_delhi = show_delhi;
}

static lv_display_t *disp;
static uint16_t framebuffer[W * H], stripe[W * 20];
static const char *out_dir = "sim/out";

static uint32_t tick_ms(void) { return (uint32_t)(sim_now_us / 1000); }

static void flush(lv_display_t *d, const lv_area_t *area, uint8_t *px)
{
    int width = lv_area_get_width(area);
    for (int y = area->y1; y <= area->y2; ++y) {
        memcpy(framebuffer + y * W + area->x1, px, width * 2);
        px += width * 2;
    }
    lv_display_flush_ready(d);
}

static void put32(unsigned char *p, uint32_t v)
{
    p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v;
}

static void chunk(FILE *f, const char *type, const unsigned char *data, uint32_t len)
{
    unsigned char head[8];
    put32(head, len);
    memcpy(head + 4, type, 4);
    fwrite(head, 1, 8, f);
    if (len) fwrite(data, 1, len, f);
    uint32_t crc = crc32(0, (const unsigned char *)type, 4);
    if (len) crc = crc32(crc, data, len);
    unsigned char c[4];
    put32(c, crc);
    fwrite(c, 1, 4, f);
}

/* Write the framebuffer as RGBA PNG, transparent outside the round glass. */
static void write_png(const char *name)
{
    size_t row = 1 + W * 4;
    unsigned char *raw = malloc(row * H);
    const double r = W / 2.0;
    for (int y = 0; y < H; ++y) {
        unsigned char *p = raw + y * row;
        *p++ = 0; /* filter: none */
        for (int x = 0; x < W; ++x) {
            uint16_t c = framebuffer[y * W + x];
            double dx = x + 0.5 - r, dy = y + 0.5 - r;
            double d = r - __builtin_sqrt(dx * dx + dy * dy); /* >0 inside */
            int a = d >= 1 ? 255 : d <= 0 ? 0 : (int)(d * 255);
            *p++ = ((c >> 11) & 0x1f) * 255 / 31;
            *p++ = ((c >> 5) & 0x3f) * 255 / 63;
            *p++ = (c & 0x1f) * 255 / 31;
            *p++ = a;
        }
    }
    uLongf zlen = compressBound(row * H);
    unsigned char *z = malloc(zlen);
    compress2(z, &zlen, raw, row * H, 9);

    char path[512];
    snprintf(path, sizeof(path), "%s/%s.png", out_dir, name);
    FILE *f = fopen(path, "wb");
    if (!f) { perror(path); exit(1); }
    static const unsigned char sig[8] = {0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'};
    fwrite(sig, 1, 8, f);
    unsigned char ihdr[13];
    put32(ihdr, W);
    put32(ihdr + 4, H);
    ihdr[8] = 8; ihdr[9] = 6; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
    chunk(f, "IHDR", ihdr, 13);
    chunk(f, "IDAT", z, (uint32_t)zlen);
    chunk(f, "IEND", NULL, 0);
    fclose(f);
    free(raw);
    free(z);
    printf("wrote %s\n", path);
}

static void render(const char *name)
{
    lv_obj_invalidate(lv_screen_active());
    lv_refr_now(disp);
    write_png(name);
}

/* Show one page the way the firmware would, with countdowns filled in. */
static void shoot_page(const char *scenario, int p)
{
    page = p;
    last_page_us = sim_now_us; /* keep tick() from auto-advancing */
    draw();
    tick(NULL);
    char name[128];
    snprintf(name, sizeof(name), "%s-p%d", scenario, p);
    render(name);
}

static void scenario(const char *name, const char *line, int64_t advance_s)
{
    if (line && !model_receive(line)) {
        fprintf(stderr, "scenario %s: model rejected the line\n", name);
        exit(1);
    }
    sim_now_us += advance_s * 1000000LL;
    tick(NULL);
    int pages = page_count() ? page_count() : 1;
    for (int style = 0; style < 2; ++style) {
        ui_set_overview_style(style);
        char variant[128];
        snprintf(variant, sizeof(variant), "%s%s", name, style ? "-week" : "");
        for (int p = 0; p < pages; ++p) shoot_page(variant, p);
    }
}

static bool screen_has_label(const char *value)
{
    lv_obj_t *screen = lv_screen_active();
    for (uint32_t i = 0; i < lv_obj_get_child_count(screen); ++i) {
        lv_obj_t *obj = lv_obj_get_child(screen, i);
        if (lv_obj_check_type(obj, &lv_label_class) && !strcmp(value, lv_label_get_text(obj))) return true;
    }
    return false;
}

static uint16_t rim_pixel(double turns, int radius)
{
    double angle = turns * 2 * M_PI;
    int x = W / 2 + lround(radius * sin(angle));
    int y = H / 2 - lround(radius * cos(angle));
    return framebuffer[y * W + x];
}

static void check_clock_layout(int count, int64_t step_seconds)
{
    for (int i = 0; i < count; ++i) {
        sim_now_us += step_seconds * 1000000;
        tick(NULL);
        lv_refr_now(disp);
        int minute = (model_now(&data) / 60 + (delhi ? 330 : data.tz / 60)) % 720;
        assert(rim_pixel(minute / 720.0, 177) == lv_color_to_u16(lv_color_hex(0xffba48)));
        assert(rim_pixel(minute % 60 / 60.0, 197) == lv_color_to_u16(lv_color_hex(0x54f6de)));

        // The sky reaches the edge of the glass. Check just the text layer
        // against the space reserved for the moving markers.
        lv_obj_t *dial = lv_obj_get_child(lv_screen_active(), 0);
        lv_obj_set_hidden(dial, true);
        lv_refr_now(disp);
        int ink = 0;
        for (int y = 0; y < H; ++y) {
            for (int x = 0; x < W; ++x) {
                if (!framebuffer[y * W + x]) continue;
                int dx = x - W / 2, dy = y - H / 2;
                int r2 = dx * dx + dy * dy;
                if (r2 >= 161 * 161) {
                    lv_obj_set_hidden(dial, false);
                    render("clock-collision");
                    fprintf(stderr, "bezel collision at (%d,%d) step %d, weather=%d delhi=%d\n",
                            x, y, i, weather, delhi);
                    exit(1);
                }
                if (abs(y - 184) < 49 && abs(dx) < 145) ++ink;
            }
        }
        // 11:11 has the fewest lit pixels of any time on the dial.
        assert(ink > 5000);
    }
}

int main(int argc, char **argv)
{
    if (argc > 1) out_dir = argv[1];

    lv_init();
    lv_tick_set_cb(tick_ms);
    disp = lv_display_create(W, H);
    lv_display_set_color_format(disp, LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(disp, stripe, NULL, sizeof(stripe), LV_DISPLAY_RENDER_MODE_PARTIAL);
    lv_display_set_flush_cb(disp, flush);

    model_init();
    ui_start();
    scenario("00-waiting", NULL, 0);

    scenario("01-two",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":88,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("02-one",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("03-three",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"claude\",\"label\":\"personal\",\"h5\":{\"left\":64,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":88,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("04-four",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"claude\",\"label\":\"personal\",\"h5\":{\"left\":100,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"c\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":88,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"d\",\"p\":\"codex\",\"label\":\"team\",\"h5\":{\"left\":52,\"reset\":1793591100},\"wk\":{\"left\":60,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("05-low",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":18,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":6,\"reset\":1793591100},\"wk\":{\"left\":9,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("06-status",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"signin\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":0,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"cooldown\"}]}", 0);
    scenario("07-empty",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[]}", 0);
    scenario("08-offline",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":88,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"ok\"}]}", 660);
    scenario("09-error-stale",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"error\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":88,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"stale\"}]}", 0);
    scenario("10-unknown",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"st\":\"ok\"}]}", 0);
    scenario("11-many",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"0\",\"p\":\"claude\",\"label\":\"account0\",\"h5\":{\"left\":50,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"1\",\"p\":\"codex\",\"label\":\"account1\",\"h5\":{\"left\":51,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"2\",\"p\":\"claude\",\"label\":\"account2\",\"h5\":{\"left\":52,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"3\",\"p\":\"codex\",\"label\":\"account3\",\"h5\":{\"left\":53,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"4\",\"p\":\"claude\",\"label\":\"account4\",\"h5\":{\"left\":54,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"5\",\"p\":\"codex\",\"label\":\"account5\",\"h5\":{\"left\":55,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"6\",\"p\":\"claude\",\"label\":\"account6\",\"h5\":{\"left\":56,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"7\",\"p\":\"codex\",\"label\":\"account7\",\"h5\":{\"left\":57,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"8\",\"p\":\"claude\",\"label\":\"account8\",\"h5\":{\"left\":58,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"9\",\"p\":\"codex\",\"label\":\"account9\",\"h5\":{\"left\":59,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("12-relative",
             "{\"v\":1,\"now\":1793584980,\"tz\":-28800,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793602980},\"st\":\"ok\"}]}", 0);
    scenario("13-no-tz",
             "{\"v\":1,\"now\":1793584980,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"h5\":{\"left\":72,\"reset\":1793591100},\"wk\":{\"left\":55,\"reset\":1793930400},\"st\":\"ok\"},{\"id\":\"b\",\"p\":\"codex\",\"label\":\"main\",\"h5\":{\"left\":88,\"reset\":1793591100},\"wk\":{\"left\":41,\"reset\":1793930400},\"st\":\"ok\"}]}", 0);
    scenario("14-minutes", "{\"v\":1,\"now\":1793584980,\"tz\":3600,\"accounts\":[{\"id\":\"a\",\"p\":\"claude\",\"label\":\"work\",\"st\":\"ok\",\"h5\":{\"left\":100,\"reset\":1793591100},\"wk\":{\"left\":100,\"reset\":1793899800}}]}", 0);
    /* Exercise the real event callback and tick-driven countdown without a board. */
    page = 0;
    ui_set_overview_style(false);
    lv_obj_send_event(lv_screen_active(), LV_EVENT_LONG_PRESSED, NULL);
    assert(week_style && page == 0);
    lv_obj_send_event(lv_screen_active(), LV_EVENT_SHORT_CLICKED, NULL);
    assert(page == 1);
    char before[96];
    snprintf(before, sizeof(before), "%s", lv_label_get_text(reset_h5));
    sim_now_us += 61 * 1000000LL;
    last_page_us = sim_now_us;
    tick(NULL);
    assert(strcmp(before, lv_label_get_text(reset_h5)) != 0);
    puts("verified overview long press, page navigation, and live countdown");

    assert(model_receive("{\"v\":1,\"now\":1797101160,\"tz\":-28800,\"clock\":true,\"accounts\":[]}"));
    tick(NULL);
    assert(data.clock && screen_has_label("Sat 12 Dec") && screen_has_label("00:16"));
    assert(!screen_has_label("Delhi"));
    assert(!model_receive("{\"v\":1,\"now\":1,\"clock\":true,\"accounts\":[]}"));
    render("clock-clean");
    lv_obj_send_event(lv_screen_active(), LV_EVENT_SHORT_CLICKED, NULL);
    assert(weather && saved_weather && screen_has_label("18°C") && !screen_has_label("00:16"));
    assert(!screen_has_label("Demo"));
    render("clock-weather");
    change_page(1);
    assert(saved_delhi && screen_has_label("Sun 13 Dec") && screen_has_label("10:46"));
    assert(screen_has_label("00") && screen_has_label("16") && !screen_has_label("Delhi"));
    render("clock-delhi");
    change_page(-1);
    lv_obj_send_event(lv_screen_active(), LV_EVENT_SHORT_CLICKED, NULL);
    sim_now_us += 74 * 60 * 1000000LL;
    tick(NULL);
    render("clock-noon");
    sim_now_us += 11LL * 3600 * 1000000 + 48LL * 60 * 1000000;
    tick(NULL);
    assert(screen_has_label("23") && screen_has_label("48") && screen_has_label("13:18"));
    render("clock-wide");
    sim_now_us += 12 * 60 * 1000000LL;
    tick(NULL);
    assert(screen_has_label("Sun 13 Dec") && screen_has_label("13:30"));
    assert(screen_has_label("00"));
    render("clock-midnight");
    sim_now_us += (11 * 3600LL + 11 * 60 + 11) * 1000000;
    tick(NULL);
    render("clock-narrow");
    sim_now_us += 6LL * 3600 * 1000000;
    tick(NULL);
    render("clock-sunrise");
    check_clock_layout(1440, 60);
    lv_obj_send_event(lv_screen_active(), LV_EVENT_SHORT_CLICKED, NULL);
    check_clock_layout(1440, 60);
    check_clock_layout(366, 86400);
    change_page(1);
    check_clock_layout(1440, 60);
    assert(model_receive("{\"v\":1,\"now\":1797101160,\"tz\":-25200,\"clock\":true,\"accounts\":[]}"));
    tick(NULL);
    assert(screen_has_label("11:46"));
    assert(model_receive("{\"v\":1,\"now\":1797101160,\"accounts\":[]}"));
    tick(NULL);
    assert(screen_has_label("No accounts yet"));
    puts("verified clock rollover, offset changes, 366 dates and all 1,440 minutes on each face");
    return 0;
}
