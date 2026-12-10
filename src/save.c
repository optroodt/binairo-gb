// Save data: shared defaults + the battery-backed SRAM backend.
// The flash (batteryless) backend lives in save_flash.c; pick one with SAVE_BACKEND.
#include "common.h"
#include "config.h"

save_t sv;
const uint8_t SAVE_MAGIC[4] = {'B', 'N', 'R', '2'};

void save_defaults(void) {
    memset(&sv, 0, sizeof(save_t));
    memcpy(sv.magic, SAVE_MAGIC, 4);
    sv.sfx = 1;
}

#if SAVE_BACKEND == SAVE_SRAM

static uint8_t checksum(void) {
    uint8_t *p = (uint8_t *)&sv;
    uint16_t n = sizeof(save_t) - 1;
    uint8_t c = 0x5A;
    while (n--) c = (c << 1 | c >> 7) ^ *p++;
    return c;
}

void save_load(void) {
    ENABLE_RAM;
    SWITCH_RAM(0);
    memcpy(&sv, (uint8_t *)0xA000, sizeof(save_t));
    DISABLE_RAM;
    if (memcmp(sv.magic, SAVE_MAGIC, 4) != 0 || sv.check != checksum()) {
        save_defaults();
        save_write();
    }
    if (sv.theme >= 4) sv.theme = 0;
}

void save_write(void) {
    sv.check = checksum();
    ENABLE_RAM;
    SWITCH_RAM(0);
    memcpy((uint8_t *)0xA000, &sv, sizeof(save_t));
    DISABLE_RAM;
}

// SRAM writes are cheap: save every move, as before.
void save_dirty(void) { save_write(); }
void save_tick(void) {}
uint8_t save_available(void) { return 1; }

#endif
