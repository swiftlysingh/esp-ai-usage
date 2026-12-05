#pragma once

#include <stdbool.h>
#include <stdint.h>

#define MAX_ACCOUNTS 10
#define USB_LINE_SIZE 2048

typedef struct {
    bool known;
    int left;
    int64_t reset;
} usage_window_t;

typedef enum { STATUS_OK, STATUS_COOLDOWN, STATUS_ERROR, STATUS_SIGNIN, STATUS_STALE } account_status_t;
typedef enum { PROVIDER_CLAUDE, PROVIDER_CODEX, PROVIDER_ANTIGRAVITY } provider_t;

typedef struct {
    char id[33];
    char label[25];
    char group[13];
    provider_t provider;
    bool last;
    account_status_t status;
    int64_t retry;
    usage_window_t h5, wk;
} usage_account_t;

typedef struct {
    bool received;
    uint32_t revision;
    int count;
    bool tz_known;
    int tz;
    int64_t now;
    int64_t received_us;
    usage_account_t accounts[MAX_ACCOUNTS];
} usage_model_t;

void model_init(void);
bool model_receive(const char *line);
void model_snapshot(usage_model_t *out);
int64_t model_now(const usage_model_t *model);
bool model_offline(const usage_model_t *model);
