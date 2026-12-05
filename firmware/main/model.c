#include "model.h"

#include <math.h>
#include <string.h>
#include "cJSON.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

static SemaphoreHandle_t mutex;
static usage_model_t current;

void model_init(void)
{
    mutex = xSemaphoreCreateMutex();
    configASSERT(mutex);
}

static bool number(const cJSON *item, double min, double max)
{
    return cJSON_IsNumber(item) && isfinite(item->valuedouble) &&
           item->valuedouble >= min && item->valuedouble <= max;
}

static int64_t timestamp(const cJSON *item)
{
    return number(item, 0, 4102444800LL) ? (int64_t)item->valuedouble : 0;
}

static bool window_parse(const cJSON *node, usage_window_t *window)
{
    if (!node || cJSON_IsNull(node)) return true;
    const cJSON *left = cJSON_GetObjectItemCaseSensitive(node, "left");
    if (!cJSON_IsObject(node) || !number(left, 0, 100)) return false;
    window->known = true;
    window->left = (int)left->valuedouble;
    window->reset = timestamp(cJSON_GetObjectItemCaseSensitive(node, "reset"));
    return true;
}

static bool copy_string(char *out, size_t size, const cJSON *item)
{
    if (!cJSON_IsString(item) || !item->valuestring[0]) return false;
    // The built-in font is Latin. Replace unsupported/control bytes instead of
    // allowing labels to inject line breaks or LVGL recolor markup.
    size_t i = 0;
    for (; i + 1 < size && item->valuestring[i]; ++i) {
        unsigned char c = item->valuestring[i];
        out[i] = c >= 32 && c < 127 ? c : '?';
    }
    out[i] = '\0';
    return true;
}

bool model_receive(const char *line)
{
    // Bound cJSON's recursive parser to this small protocol's stack budget.
    int depth = 0;
    bool quoted = false, escaped = false;
    for (const char *p = line; *p; ++p) {
        if (quoted) {
            if (escaped) escaped = false;
            else if (*p == '\\') escaped = true;
            else if (*p == '"') quoted = false;
        } else if (*p == '"') quoted = true;
        else if (*p == '{' || *p == '[') {
            if (++depth > 16) return false;
        } else if (*p == '}' || *p == ']') {
            if (--depth < 0) return false;
        }
    }
    if (depth || quoted) return false;
    const char *end;
    cJSON *root = cJSON_ParseWithOpts(line, &end, true);
    if (!root) return false;
    usage_model_t next = {0};
    const cJSON *version = cJSON_GetObjectItemCaseSensitive(root, "v");
    const cJSON *now = cJSON_GetObjectItemCaseSensitive(root, "now");
    const cJSON *tz = cJSON_GetObjectItemCaseSensitive(root, "tz");
    const cJSON *accounts = cJSON_GetObjectItemCaseSensitive(root, "accounts");
    bool valid = cJSON_IsObject(root) && number(version, 1, 1) &&
                 number(now, 1, 4102444800LL) && cJSON_IsArray(accounts) &&
                 cJSON_GetArraySize(accounts) <= MAX_ACCOUNTS;
    if (!valid) goto done;
    if (tz) {
        if (!number(tz, -86400, 86400) || trunc(tz->valuedouble) != tz->valuedouble) { valid = false; goto done; }
        next.tz_known = true;
        next.tz = (int)tz->valuedouble;
    }
    const cJSON *row;
    cJSON_ArrayForEach(row, accounts) {
        usage_account_t *a = &next.accounts[next.count];
        const cJSON *provider = cJSON_GetObjectItemCaseSensitive(row, "p");
        const cJSON *status = cJSON_GetObjectItemCaseSensitive(row, "st");
        const cJSON *group = cJSON_GetObjectItemCaseSensitive(row, "g");
        valid = cJSON_IsObject(row) && cJSON_IsString(provider) &&
                (!strcmp(provider->valuestring, "claude") || !strcmp(provider->valuestring, "codex") ||
                 !strcmp(provider->valuestring, "antigravity")) &&
                (!group || copy_string(a->group, sizeof(a->group), group)) &&
                copy_string(a->id, sizeof(a->id), cJSON_GetObjectItemCaseSensitive(row, "id")) &&
                copy_string(a->label, sizeof(a->label), cJSON_GetObjectItemCaseSensitive(row, "label")) &&
                window_parse(cJSON_GetObjectItemCaseSensitive(row, "h5"), &a->h5) &&
                window_parse(cJSON_GetObjectItemCaseSensitive(row, "wk"), &a->wk) && cJSON_IsString(status);
        if (!valid) goto done;
        a->provider = !strcmp(provider->valuestring, "claude") ? PROVIDER_CLAUDE
                      : !strcmp(provider->valuestring, "codex") ? PROVIDER_CODEX
                                                                 : PROVIDER_ANTIGRAVITY;
        if (!strcmp(status->valuestring, "ok")) a->status = STATUS_OK;
        else if (!strcmp(status->valuestring, "cooldown")) a->status = STATUS_COOLDOWN;
        else if (!strcmp(status->valuestring, "error")) a->status = STATUS_ERROR;
        else if (!strcmp(status->valuestring, "signin")) a->status = STATUS_SIGNIN;
        else if (!strcmp(status->valuestring, "stale")) a->status = STATUS_STALE;
        else { valid = false; goto done; }
        a->last = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(row, "last"));
        a->retry = timestamp(cJSON_GetObjectItemCaseSensitive(row, "retry"));
        next.count++;
    }
    next.now = (int64_t)now->valuedouble;
    next.received = true;
    next.received_us = esp_timer_get_time();
    xSemaphoreTake(mutex, portMAX_DELAY);
    next.revision = current.revision + 1;
    current = next;
    xSemaphoreGive(mutex);
done:
    cJSON_Delete(root);
    return valid;
}

void model_snapshot(usage_model_t *out)
{
    xSemaphoreTake(mutex, portMAX_DELAY);
    *out = current;
    xSemaphoreGive(mutex);
}

int64_t model_now(const usage_model_t *model)
{
    return model->now + (esp_timer_get_time() - model->received_us) / 1000000;
}

bool model_offline(const usage_model_t *model)
{
    return model->received && esp_timer_get_time() - model->received_us > 600LL * 1000000;
}
