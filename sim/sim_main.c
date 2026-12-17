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
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

#include "lvgl.h"
#include "../firmware/main/ui.c"

static bool dimmed;
void board_dim(bool dim) { dimmed = dim; }
void usb_music_command(const char *cmd, uint32_t rev, int row) { (void)cmd; (void)rev; (void)row; }

#define W 412
#define H 412

int64_t sim_now_us = 1000000;

static lv_display_t *disp;
static uint16_t framebuffer[W * H];
static const char *out_dir = "sim/out";

static uint32_t tick_ms(void) { return (uint32_t)(sim_now_us / 1000); }

static void flush(lv_display_t *d, const lv_area_t *area, uint8_t *px)
{
    (void)area;
    (void)px;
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

static void music_scenarios(void)
{
    const char *player = "{\"v\":1,\"music\":true,\"view\":\"player\",\"screen\":true,\"playing\":true,"
                         "\"title\":\"Midnight City\",\"artist\":\"M83\",\"rev\":12,\"pos\":88,\"duration\":243,"
                         "\"page\":0,\"pages\":1,\"rows\":[],\"art\":42}";
    assert(model_receive(player));
    tick(NULL);
    assert(!dimmed && data.music.rev == 12);
    int row = -1;
    // No buttons on the player: every tap plays or pauses.
    assert(!strcmp(music_tap(&data.music, 206, 290, &row), "toggle"));
    assert(!strcmp(music_tap(&data.music, 206, 144, &row), "toggle"));
    assert(!strcmp(music_tap(&data.music, 60, 206, &row), "toggle"));
    render("music-player");
    assert(!music_chunk("@00000002a0100ffff"));
    assert(!music_chunk("@00000002a0000oops"));
    // The same RGB565 transfer used by the helper, with synthetic test pixels.
    for (int y = 0; y < MUSIC_COVER; ++y) {
        char line[16 + MUSIC_COVER * 4];
        snprintf(line, sizeof(line), "@00000002a%04x", y * MUSIC_COVER * 2);
        for (int x = 0; x < MUSIC_COVER; ++x) {
            uint16_t pixel = (y * 31 / MUSIC_COVER << 11) | (x * 63 / MUSIC_COVER << 5) | 20;
            snprintf(line + 14 + x * 4, 5, "%02x%02x", pixel & 255, pixel >> 8);
        }
        assert(music_chunk(line));
        if (y < MUSIC_COVER - 1) assert(!music_art(42));
    }
    assert(music_art(42) && music_art(42)->data_size == MUSIC_COVER * MUSIC_COVER * 2);
    tick(NULL);
    render("music-cover");
    assert(model_receive("{\"v\":1,\"music\":true,\"view\":\"player\",\"screen\":true,\"playing\":false,"
                         "\"title\":\"Midnight City\",\"artist\":\"M83\",\"rev\":12,\"pos\":88,\"duration\":243,"
                         "\"page\":0,\"pages\":1,\"rows\":[],\"art\":42}"));
    tick(NULL);
    render("music-paused");
    sim_now_us += 13000000;
    tick(NULL);
    assert(dimmed && offline);
    assert(model_receive(player));
    tick(NULL);
    assert(!dimmed && !offline);
    assert(model_receive("{\"v\":1,\"music\":true,\"view\":\"recents\",\"screen\":false,\"playing\":false,"
                         "\"title\":\"Husn\",\"heading\":\"Recents\",\"rev\":13,\"pos\":9,\"duration\":202,"
                         "\"page\":0,\"pages\":3,\"rows\":[{\"title\":\"Midnight City\",\"artist\":\"M83\"},"
                         "{\"title\":\"Husn\",\"artist\":\"Anuv Jain\",\"active\":true},"
                         "{\"title\":\"Kerala\",\"artist\":\"Bonobo\"}]}"));
    tick(NULL);
    assert(dimmed && !offline);
    assert(!strcmp(music_tap(&data.music, 150, 208, &row), "select") && row == 1);
    assert(!strcmp(music_tap(&data.music, 206, 60, &row), "back"));
    render("music-recents");
    assert(!model_receive("{\"v\":1,\"music\":true,\"rows\":[]}"));
    assert(model_receive("{\"v\":1,\"now\":1793584980,\"accounts\":[]}"));
    tick(NULL);
    assert(!dimmed && !data.music.rev);
    puts("verified player, cover transfer, browse, display sleep, heartbeat timeout and recovery");
}

int main(int argc, char **argv)
{
    if (argc > 1) out_dir = argv[1];

    lv_init();
    lv_tick_set_cb(tick_ms);
    disp = lv_display_create(W, H);
    lv_display_set_color_format(disp, LV_COLOR_FORMAT_RGB565);
    lv_display_set_buffers(disp, framebuffer, NULL, sizeof(framebuffer), LV_DISPLAY_RENDER_MODE_DIRECT);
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
    music_scenarios();
    return 0;
}
