#include "usb_link.h"
#include "model.h"
#include "board.h"

#include <stdio.h>
#include <string.h>
#include "driver/usb_serial_jtag.h"
#include "esp_check.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static void reply(const char *text)
{
    usb_serial_jtag_write_bytes(text, strlen(text), pdMS_TO_TICKS(100));
}

void usb_music_command(const char *cmd, uint32_t rev, int row)
{
    char line[96];
    snprintf(line, sizeof(line), "{\"cmd\":\"%s\",\"rev\":%lu,\"row\":%d}\n",
             cmd, (unsigned long)rev, row);
    reply(line);
}

static void reader(void *arg)
{
    static char line[USB_LINE_SIZE];
    uint8_t chunk[128];
    size_t length = 0;
    bool dropping = false;
    reply("{\"hello\":1,\"fw\":\"0.1.0\"}\n");
    while (true) {
        int count = usb_serial_jtag_read_bytes(chunk, sizeof(chunk), pdMS_TO_TICKS(100));
        for (int i = 0; i < count; ++i) {
            uint8_t c = chunk[i];
            if (c == '\n') {
                if (dropping) reply("{\"error\":\"frame_too_long\"}\n");
                else if (length) {
                    line[length] = '\0';
                    if (line[0] == '@') {
                        if (!music_chunk(line)) reply("{\"error\":\"invalid_art\"}\n");
                    } else if (model_receive(line)) {
                        static usage_model_t snapshot;
                        model_snapshot(&snapshot);
                        char ack[80];
                        if (snapshot.music.rev) {
                            snprintf(ack, sizeof(ack), "{\"ack\":1,\"music\":%lu,\"duty\":%u}\n",
                                     (unsigned long)snapshot.music.rev, board_duty());
                        } else {
                            snprintf(ack, sizeof(ack), "{\"ack\":1,\"accounts\":%d,\"revision\":%lu}\n",
                                     snapshot.count, (unsigned long)snapshot.revision);
                        }
                        reply(ack);
                    } else reply("{\"error\":\"invalid_frame\"}\n");
                }
                length = 0;
                dropping = false;
            } else if (!dropping && c != '\r') {
                if (length + 1 >= sizeof(line) || c == 0) dropping = true;
                else line[length++] = (char)c;
            }
        }
    }
}

void usb_link_start(void)
{
    usb_serial_jtag_driver_config_t cfg = {.tx_buffer_size = 1024, .rx_buffer_size = 4096};
    ESP_ERROR_CHECK(usb_serial_jtag_driver_install(&cfg));
    configASSERT(xTaskCreate(reader, "usb_link", 12288, NULL, 4, NULL) == pdPASS);
}
