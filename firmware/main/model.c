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

static bool music_parse(const cJSON *root, music_state_t *m)
{
    const cJSON *rows = cJSON_GetObjectItemCaseSensitive(root, "rows");
    const cJSON *rev = cJSON_GetObjectItemCaseSensitive(root, "rev");
    const cJSON *screen = cJSON_GetObjectItemCaseSensitive(root, "screen");
    const cJSON *playing = cJSON_GetObjectItemCaseSensitive(root, "playing");
    if (!cJSON_IsBool(screen) || !cJSON_IsBool(playing) || !number(rev, 1, UINT32_MAX) ||
        !cJSON_IsArray(rows) || cJSON_GetArraySize(rows) > 3 ||
        !copy_string(m->view, sizeof(m->view), cJSON_GetObjectItemCaseSensitive(root, "view")) ||
        !copy_string(m->title, sizeof(m->title), cJSON_GetObjectItemCaseSensitive(root, "title"))) return false;
    if (strcmp(m->view, "player") && strcmp(m->view, "recents") && strcmp(m->view, "favorites") &&
        strcmp(m->view, "playlist") && strcmp(m->view, "queue")) return false;
    m->playing = cJSON_IsTrue(playing);
    m->screen = cJSON_IsTrue(screen);
    m->rev = rev->valuedouble;
    const cJSON *pos = cJSON_GetObjectItemCaseSensitive(root, "pos");
    const cJSON *duration = cJSON_GetObjectItemCaseSensitive(root, "duration");
    const cJSON *page = cJSON_GetObjectItemCaseSensitive(root, "page");
    const cJSON *pages = cJSON_GetObjectItemCaseSensitive(root, "pages");
    if (!number(pos, 0, 864000) || !number(duration, 0, 864000) ||
        !number(pages, 1, 10000) || !number(page, 0, pages->valueint - 1)) return false;
    m->pos = pos->valueint;
    m->duration = duration->valueint;
    m->page = page->valueint;
    m->pages = pages->valueint;
    copy_string(m->artist, sizeof(m->artist), cJSON_GetObjectItemCaseSensitive(root, "artist"));
    copy_string(m->status, sizeof(m->status), cJSON_GetObjectItemCaseSensitive(root, "status"));
    copy_string(m->heading, sizeof(m->heading), cJSON_GetObjectItemCaseSensitive(root, "heading"));
    const cJSON *art = cJSON_GetObjectItemCaseSensitive(root, "art");
    if (number(art, 0, UINT32_MAX)) m->art = art->valuedouble;
    const cJSON *row;
    cJSON_ArrayForEach(row, rows) {
        music_row_t *r = &m->rows[m->count++];
        if (!copy_string(r->title, sizeof(r->title), cJSON_GetObjectItemCaseSensitive(row, "title"))) return false;
        copy_string(r->artist, sizeof(r->artist), cJSON_GetObjectItemCaseSensitive(row, "artist"));
        r->active = cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(row, "active"));
        art = cJSON_GetObjectItemCaseSensitive(row, "art");
        if (number(art, 0, UINT32_MAX)) r->art = art->valuedouble;
    }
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
    if (cJSON_IsTrue(cJSON_GetObjectItemCaseSensitive(root, "music"))) {
        valid = number(version, 1, 1) && music_parse(root, &next.music);
        if (valid) goto accept;
    }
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
        valid = cJSON_IsObject(row) && cJSON_IsString(provider) &&
                (!strcmp(provider->valuestring, "claude") || !strcmp(provider->valuestring, "codex")) &&
                copy_string(a->id, sizeof(a->id), cJSON_GetObjectItemCaseSensitive(row, "id")) &&
                copy_string(a->label, sizeof(a->label), cJSON_GetObjectItemCaseSensitive(row, "label")) &&
                window_parse(cJSON_GetObjectItemCaseSensitive(row, "h5"), &a->h5) &&
                window_parse(cJSON_GetObjectItemCaseSensitive(row, "wk"), &a->wk) && cJSON_IsString(status);
        if (!valid) goto done;
        a->claude = !strcmp(provider->valuestring, "claude");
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
accept:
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
