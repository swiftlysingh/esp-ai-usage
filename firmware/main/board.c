#include "board.h"
#include "nvs_flash.h"

#include "driver/i2c_master.h"
#include "driver/ledc.h"
#include "driver/spi_master.h"
#include "esp_check.h"
#include "esp_lcd_panel_io.h"
#include "esp_lcd_panel_ops.h"
#include "esp_lcd_spd2010.h"
#include "esp_lcd_touch_spd2010.h"
#include "esp_lvgl_port.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define LCD_SIZE 412
#define BUFFER_PIXELS (LCD_SIZE * 20)

static void expander_write(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t value)
{
    const uint8_t data[] = {reg, value};
    ESP_ERROR_CHECK(i2c_master_transmit(dev, data, sizeof(data), 100));
}

static void round_area(lv_area_t *area)
{
    // SPD2010 writes pixels in groups of four columns.
    area->x1 &= ~3;
    area->x2 |= 3;
}

lv_display_t *board_init(void)
{
    const i2c_master_bus_config_t bus_cfg = {
        .i2c_port = I2C_NUM_0, .sda_io_num = 11, .scl_io_num = 10,
        .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    i2c_master_bus_handle_t bus;
    ESP_ERROR_CHECK(i2c_new_master_bus(&bus_cfg, &bus));
    const i2c_device_config_t ex_cfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = 0x20, .scl_speed_hz = 400000,
    };
    i2c_master_dev_handle_t ex;
    ESP_ERROR_CHECK(i2c_master_bus_add_device(bus, &ex_cfg, &ex));
    // Only P0/P1 control touch and LCD reset. Leave unrelated expander pins alone.
    uint8_t reg = 1, outputs;
    ESP_ERROR_CHECK(i2c_master_transmit_receive(ex, &reg, 1, &outputs, 1, 100));
    outputs |= 3;
    expander_write(ex, 1, outputs);
    reg = 3;
    uint8_t config;
    ESP_ERROR_CHECK(i2c_master_transmit_receive(ex, &reg, 1, &config, 1, 100));
    expander_write(ex, 3, config & ~3);
    expander_write(ex, 1, outputs & ~2);
    vTaskDelay(pdMS_TO_TICKS(100));
    expander_write(ex, 1, outputs);
    vTaskDelay(pdMS_TO_TICKS(100));

    const spi_bus_config_t spi_cfg = SPD2010_PANEL_BUS_QSPI_CONFIG(40, 46, 45, 42, 41, BUFFER_PIXELS * 2);
    ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &spi_cfg, SPI_DMA_CH_AUTO));
    esp_lcd_panel_io_spi_config_t io_cfg = SPD2010_PANEL_IO_QSPI_CONFIG(21, NULL, NULL);
    io_cfg.spi_mode = 0; // Waveshare's factory settings for this PCB.
    io_cfg.pclk_hz = 40 * 1000 * 1000;
    esp_lcd_panel_io_handle_t io;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_spi((esp_lcd_spi_bus_handle_t)SPI2_HOST, &io_cfg, &io));
    const spd2010_vendor_config_t vendor = {.flags.use_qspi_interface = true};
    const esp_lcd_panel_dev_config_t panel_cfg = {
        .reset_gpio_num = -1, .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16, .vendor_config = (void *)&vendor,
    };
    esp_lcd_panel_handle_t panel;
    ESP_ERROR_CHECK(esp_lcd_new_panel_spd2010(io, &panel_cfg, &panel));
    ESP_ERROR_CHECK(esp_lcd_panel_reset(panel));
    ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(panel, true));

    expander_write(ex, 1, outputs & ~1);
    vTaskDelay(pdMS_TO_TICKS(50));
    expander_write(ex, 1, outputs);
    vTaskDelay(pdMS_TO_TICKS(50));
    esp_lcd_panel_io_i2c_config_t touch_io_cfg = ESP_LCD_TOUCH_IO_I2C_SPD2010_CONFIG();
    esp_lcd_panel_io_handle_t touch_io;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_i2c(bus, &touch_io_cfg, &touch_io));
    const esp_lcd_touch_config_t touch_cfg = {
        .x_max = LCD_SIZE, .y_max = LCD_SIZE,
        .rst_gpio_num = -1, .int_gpio_num = -1, // Poll so release events are always read.
    };
    esp_lcd_touch_handle_t touch;
    ESP_ERROR_CHECK(esp_lcd_touch_new_i2c_spd2010(touch_io, &touch_cfg, &touch));

    const lvgl_port_cfg_t lv_cfg = ESP_LVGL_PORT_INIT_CONFIG();
    ESP_ERROR_CHECK(lvgl_port_init(&lv_cfg));
    const lvgl_port_display_cfg_t disp_cfg = {
        .io_handle = io, .panel_handle = panel,
        .buffer_size = BUFFER_PIXELS, .double_buffer = true,
        .hres = LCD_SIZE, .vres = LCD_SIZE, .rounder_cb = round_area,
        .color_format = LV_COLOR_FORMAT_RGB565,
        .flags = {.buff_spiram = true, .swap_bytes = true},
    };
    lv_display_t *display = lvgl_port_add_disp(&disp_cfg);
    configASSERT(display);
    const lvgl_port_touch_cfg_t input_cfg = {.disp = display, .handle = touch};
    configASSERT(lvgl_port_add_touch(&input_cfg));

    const ledc_timer_config_t timer = {
        .speed_mode = LEDC_LOW_SPEED_MODE, .duty_resolution = LEDC_TIMER_13_BIT,
        .timer_num = LEDC_TIMER_0, .freq_hz = 5000, .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_ERROR_CHECK(ledc_timer_config(&timer));
    const ledc_channel_config_t backlight = {
        .gpio_num = 5, .speed_mode = LEDC_LOW_SPEED_MODE, .channel = LEDC_CHANNEL_0,
        .timer_sel = LEDC_TIMER_0, .duty = 4915,
    };
    ESP_ERROR_CHECK(ledc_channel_config(&backlight));
    return display;
}

static nvs_handle_t clock_prefs;

void board_load_clock_face(bool *weather, bool *delhi)
{
    // A failed preferences read must never erase the partition or prevent a boot.
    if (nvs_flash_init() != ESP_OK || nvs_open("desk_clock", NVS_READWRITE, &clock_prefs) != ESP_OK) return;
    uint8_t face;
    if (nvs_get_u8(clock_prefs, "face", &face) == ESP_OK) {
        *weather = face & 1;
        *delhi = face & 2;
    }
}

void board_save_clock_face(bool weather, bool delhi)
{
    if (clock_prefs && nvs_set_u8(clock_prefs, "face", weather | (delhi << 1)) == ESP_OK)
        nvs_commit(clock_prefs);
}
