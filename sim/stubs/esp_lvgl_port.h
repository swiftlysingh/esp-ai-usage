#pragma once
#include <stdbool.h>
#include <stdint.h>
/* Single-threaded simulator: no locking needed. */
static inline bool lvgl_port_lock(uint32_t timeout_ms) { (void)timeout_ms; return true; }
static inline void lvgl_port_unlock(void) {}
