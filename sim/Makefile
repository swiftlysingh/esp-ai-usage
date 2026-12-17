# Desktop simulator for the round screen. Run from the repo root:
#   make -C sim && sim/build/sim sim/out
# Uses the LVGL copy the firmware build downloaded and cJSON from ESP-IDF.

ROOT     := ..
LVGL_DIR ?= $(ROOT)/firmware/managed_components/lvgl__lvgl
IDF_PATH ?= $(HOME)/esp/esp-idf
CJSON    := $(IDF_PATH)/components/json/cJSON

CC      := clang
CFLAGS  := -O2 -g -w -DLV_CONF_INCLUDE_SIMPLE \
           -I. -Istubs -I$(LVGL_DIR) -I$(CJSON) -I$(ROOT)/firmware/main
LDLIBS  := -lz -lm

LVGL_SRC := $(shell find $(LVGL_DIR)/src -name '*.c')
LVGL_OBJ := $(patsubst $(LVGL_DIR)/%.c,build/lvgl/%.o,$(LVGL_SRC))
APP_OBJ  := build/music_ui.o build/music_art.o build/sim_main.o build/model.o build/cJSON.o build/font_digits_88.o build/font_digits_56.o

build/sim: $(LVGL_OBJ) $(APP_OBJ)
	$(CC) -o $@ $^ $(LDLIBS)

build/lvgl/%.o: $(LVGL_DIR)/%.c lv_conf.h
	@mkdir -p $(dir $@)
	@$(CC) $(CFLAGS) -c $< -o $@

build/sim_main.o: sim_main.c $(ROOT)/firmware/main/ui.c $(ROOT)/firmware/main/model.h $(ROOT)/firmware/main/music.h $(ROOT)/firmware/main/music_ui.h lv_conf.h
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

build/music_%.o: $(ROOT)/firmware/main/music_%.c $(ROOT)/firmware/main/music.h $(ROOT)/firmware/main/music_ui.h lv_conf.h
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

build/model.o: $(ROOT)/firmware/main/model.c $(ROOT)/firmware/main/model.h $(ROOT)/firmware/main/music.h
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

build/cJSON.o: $(CJSON)/cJSON.c
	@mkdir -p build
	$(CC) $(CFLAGS) -c $< -o $@

run: build/sim
	@mkdir -p out
	./build/sim out

clean:
	rm -rf build out

.PHONY: run clean

build/font_digits_%.o: $(ROOT)/firmware/main/font_digits_%.c
	$(CC) $(CFLAGS) -c $< -o $@
