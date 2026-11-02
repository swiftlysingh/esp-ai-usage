#include "board.h"
#include "model.h"
#include "ui.h"
#include "usb_link.h"

void app_main(void)
{
    model_init();
    board_init();
    ui_start();
    usb_link_start();
}
