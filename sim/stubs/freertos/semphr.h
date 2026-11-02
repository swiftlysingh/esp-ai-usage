#pragma once
/* Single-threaded simulator: mutexes are no-ops. */
typedef int *SemaphoreHandle_t;
static int sim_mutex_dummy;
static inline SemaphoreHandle_t xSemaphoreCreateMutex(void) { return &sim_mutex_dummy; }
#define xSemaphoreTake(m, t) ((void)(m), (void)(t), 1)
#define xSemaphoreGive(m) ((void)(m), 1)
