idf_component_register(
    SRCS "main.c" "board.c" "model.c" "usb_link.c" "ui.c" "clock_face.c"
         "font_clock_129.c" "font_clock_56.c" "font_digits_88.c" "font_digits_56.c"
    INCLUDE_DIRS "."
    PRIV_REQUIRES esp_driver_i2c esp_driver_spi esp_driver_ledc esp_driver_gpio
                  esp_driver_usb_serial_jtag esp_lcd esp_timer json nvs_flash
)
