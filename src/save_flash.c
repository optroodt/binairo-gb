// Batteryless save: records are appended to two regions of the cartridge's own
// flash chip (see config.h for the layout). Only built when SAVE_BACKEND == SAVE_FLASH.
//
// Record (128 bytes):
//   [0]      'B' marker          [1]     format version (1)
//   [2..3]   sequence number     [4..116] payload (save_t, packed)
//   [117..125] 0xFF              [126]   checksum of bytes 0..125
//   [127]    commit byte, programmed to 0x00 last. A record without it is ignored,
//            so a power cut in the middle of a save leaves the previous one in place.
#include "common.h"
#include "config.h"

#if SAVE_BACKEND == SAVE_FLASH

#if FLASH_AUTOSAVE_SECS > 255
#error "FLASH_AUTOSAVE_SECS must be 0 (off) or 1..255"
#endif

#define REC 128
#define HEAD_LEN 49                 // save_t fields from theme to res_time
#define PAYLOAD (HEAD_LEN + 64)     // + resume boards, 2 bits per cell
#define REC_MARK 'B'
#define REC_VER 1

#if FLASH_SIM
#define SLOTS 32u                   // simulated: 2 x 4 KB regions in cartridge RAM
#else
#define SLOTS ((uint16_t)FLASH_DATA_BANKS * 128u)
#endif

// save_t layout this packing relies on: magic[4], 49 bytes of fields, res_cells, check
typedef char save_layout_check[(sizeof(save_t) == 4 + HEAD_LEN + 256 + 1) ? 1 : -1];

extern const uint8_t SAVE_MAGIC[4];
void save_defaults(void);

// ---- parameters shared with flash_ram.s
uint16_t fl_a1, fl_a2;
uint8_t fl_d1, fl_d2, fl_bank, fl_len, fl_ret_bank, fl_result;
uint8_t *fl_dst;
const uint8_t *fl_src;
uint8_t fl_id[4], fl_chk[4];

static uint8_t flash_ok;            // chip found and writable
static uint8_t act;                 // region receiving records (0 = A, 1 = B)
static uint16_t next_slot;          // next free slot in the active region
static uint16_t seq;                // sequence number of the newest record
static uint8_t last_ok;             // a record exists (last_region / last_slot)
static uint8_t last_region;
static uint16_t last_slot;
static uint8_t dirty, since;
static uint8_t rec[REC];

static uint8_t rec_sum(const uint8_t *r) {
    uint8_t i, c = 0x5A;
    for (i = 0; i < REC - 2; i++) c = (c << 1 | c >> 7) ^ r[i];
    return c;
}

// =============================================================== low level
#if FLASH_SIM
// Flash emulated in cartridge RAM: programming can only clear bits, erase sets 0xFF.
uint16_t fl_sim_budget = 0xFFFF;    // bytes until a simulated power cut (tests poke this)
uint8_t fl_sim_dead;

static uint8_t *sim_ptr(uint8_t r, uint16_t s) {
    return (uint8_t *)(0xA000 + ((uint16_t)r << 12) + (s << 7));
}

static void slot_read(uint8_t r, uint16_t s, uint8_t off, uint8_t *buf, uint8_t len) {
    ENABLE_RAM;
    SWITCH_RAM(0);
    memcpy(buf, sim_ptr(r, s) + off, len);
    DISABLE_RAM;
}

static uint8_t slot_program(uint8_t r, uint16_t s, uint8_t off, const uint8_t *src, uint8_t len) {
    uint8_t *p = sim_ptr(r, s) + off, ok = 1;
    ENABLE_RAM;
    SWITCH_RAM(0);
    while (len--) {
        if (fl_sim_dead || fl_sim_budget == 0) { fl_sim_dead = 1; ok = 0; break; }
        if (fl_sim_budget != 0xFFFF) fl_sim_budget--;
        *p &= *src;
        if (*p != *src) { ok = 0; break; }
        p++; src++;
    }
    DISABLE_RAM;
    return ok;
}

static uint8_t region_erase(uint8_t r) {
    uint16_t n;
    uint8_t *p = sim_ptr(r, 0);
    if (fl_sim_dead) return 0;
    ENABLE_RAM;
    SWITCH_RAM(0);
    for (n = 0; n < SLOTS * REC; n++) *p++ = 0xFF;
    DISABLE_RAM;
    return 1;
}

static uint8_t flash_detect(void) { return 1; }

#else  // ---------------------------------------------------------- real chip

extern const uint8_t flash_ram_start[], flash_ram_end[];
extern const uint8_t fr_program[], fr_erase[], fr_detect[];
#define RAM_CODE_MAX 288
uint8_t ram_code[RAM_CODE_MAX];   // global so tests can find it
typedef void (*ramfn_t)(void);

static void call_ram(const uint8_t *entry) {
    ramfn_t f = (ramfn_t)(ram_code + (uint16_t)(entry - flash_ram_start));
    fl_ret_bank = _current_bank;
    __critical {
        f();
    }
}

static uint8_t slot_bank(uint8_t r, uint16_t s) {
    return FLASH_SAVE_BANK + (r ? FLASH_REGION_BANKS : 0) + (uint8_t)(s >> 7);
}

static uint8_t *slot_addr(uint16_t s) {
    return (uint8_t *)(0x4000 + ((s & 127u) << 7));
}

static void slot_read(uint8_t r, uint16_t s, uint8_t off, uint8_t *buf, uint8_t len) {
    bcopy(slot_bank(r, s), buf, slot_addr(s) + off, len);
}

static uint8_t slot_program(uint8_t r, uint16_t s, uint8_t off, const uint8_t *src, uint8_t len) {
    fl_bank = slot_bank(r, s);
    fl_dst = slot_addr(s) + off;
    fl_src = src;
    fl_len = len;
    // A record takes a few ms with interrupts off; starting at vblank keeps the
    // menu screens' mid-frame split from being missed.
    if (LCDC_REG & 0x80) wait_vbl_done();
    call_ram(fr_program);
    return fl_result == 0;
}

static uint8_t region_erase(uint8_t r) {
    uint8_t i, ok = 1, on = LCDC_REG & 0x80;
    if (on) screen_off();          // ~1 s with interrupts off: blank instead of garbage
    for (i = 0; i < FLASH_DATA_BANKS; i += 4) {     // one sector command per 64 KB
        fl_bank = FLASH_SAVE_BANK + (r ? FLASH_REGION_BANKS : 0) + i;
        call_ram(fr_erase);
        if (fl_result) ok = 0;
    }
    if (on) screen_on();
    return ok;
}

static const uint16_t cmd_a1[2] = {0x0AAA, 0x0555};
static const uint16_t cmd_a2[2] = {0x0555, 0x02AA};

static void set_cmd(uint8_t v) {
    fl_a1 = cmd_a1[v >> 1];
    fl_a2 = cmd_a2[v >> 1];
    fl_d1 = (v & 1) ? 0xA9 : 0xAA;     // D0/D1 swapped boards
    fl_d2 = (v & 1) ? 0x56 : 0x55;
}

// Put the chip in autoselect mode and see whether bank 0 reads differently.
static uint8_t probe(uint8_t v) {
    uint8_t ref[4];
    memcpy(ref, (const uint8_t *)0x0000, 4);
    set_cmd(v);
    call_ram(fr_detect);
    if (memcmp(fl_chk, ref, 4) != 0) {
        // not back in read mode: reset again
        call_ram(fr_detect);
        return 0;
    }
    return memcmp(fl_id, ref, 4) != 0;
}

static uint8_t flash_detect(void) {
    uint16_t n = (uint16_t)(flash_ram_end - flash_ram_start);
    if (n > RAM_CODE_MAX) return 0;
    memcpy(ram_code, flash_ram_start, n);
#if FLASH_CMD_SET == FLASH_CMD_AUTO
    {
        uint8_t v;
        for (v = 0; v < 4; v++)
            if (probe(v)) return 1;
        return 0;
    }
#else
    set_cmd(FLASH_CMD_SET);
    return 1;
#endif
}
#endif

// =============================================================== records
static uint8_t slot_first(uint8_t r, uint16_t s) {
    uint8_t b;
    slot_read(r, s, 0, &b, 1);
    return b;
}

static uint8_t slot_blank(uint8_t r, uint16_t s) {
    uint8_t buf[16], i, j;
    for (i = 0; i < REC; i += 16) {
        slot_read(r, s, i, buf, 16);
        for (j = 0; j < 16; j++)
            if (buf[j] != 0xFF) return 0;
    }
    return 1;
}

static uint8_t slot_valid(uint8_t r, uint16_t s) {
    slot_read(r, s, 0, rec, REC);
    return rec[0] == REC_MARK && rec[1] == REC_VER && rec[REC - 1] == 0x00 && rec[REC - 2] == rec_sum(rec);
}

// highest slot index in use + 1
static uint16_t region_used(uint8_t r) {
    uint16_t s, used = 0;
    for (s = 0; s < SLOTS; s++)
        if (slot_first(r, s) != 0xFF) used = s + 1;
    return used;
}

static void pack(void) {
    uint8_t m, k, b, *d = rec + 4 + HEAD_LEN;
    const uint8_t *c;
    memcpy(rec + 4, &sv.theme, HEAD_LEN);
    for (m = 0; m < MODE_COUNT; m++) {
        c = sv.res_cells[m];
        for (k = 0; k < 16; k++) {
            b = (c[0] & 3) | ((c[1] & 3) << 2) | ((c[2] & 3) << 4) | ((c[3] & 3) << 6);
            *d++ = b;
            c += 4;
        }
    }
}

static void unpack(void) {
    uint8_t m, k, b, *c;
    const uint8_t *s = rec + 4 + HEAD_LEN;
    memcpy(&sv.theme, rec + 4, HEAD_LEN);
    for (m = 0; m < MODE_COUNT; m++) {
        c = sv.res_cells[m];
        for (k = 0; k < 16; k++) {
            b = *s++;
            c[0] = b & 3; c[1] = (b >> 2) & 3; c[2] = (b >> 4) & 3; c[3] = b >> 6;
            c += 4;
        }
    }
}

// does the newest record already hold this payload? (compares 16 bytes at a time)
static uint8_t same_as_last(void) {
    uint8_t buf[16], i, n;
    if (!last_ok) return 0;
    for (i = 0; i < PAYLOAD; i += 16) {
        n = PAYLOAD - i < 16 ? PAYLOAD - i : 16;
        slot_read(last_region, last_slot, 4 + i, buf, n);
        if (memcmp(buf, rec + 4 + i, n) != 0) return 0;
    }
    return 1;
}

#define NEWER(a, b) ((int16_t)((a) - (b)) > 0)

void save_load(void) {
    uint8_t r, found[2];
    uint16_t used[2], best[2], bseq[2], s;

    save_defaults();
    flash_ok = flash_detect();
    if (!flash_ok) return;

    for (r = 0; r < 2; r++) {
        used[r] = region_used(r);
        found[r] = 0;
        for (s = used[r]; s-- > 0;) {        // newest valid record is the last one
            if (slot_valid(r, s)) {
                found[r] = 1;
                best[r] = s;
                bseq[r] = rec[2] | (rec[3] << 8);
                break;
            }
        }
    }
    r = 0;
    if (found[1] && (!found[0] || NEWER(bseq[1], bseq[0]))) r = 1;
    act = r;
    next_slot = used[r];
    if (found[r]) {
        slot_valid(r, best[r]);
        unpack();
        seq = bseq[r];
        last_ok = 1;
        last_region = r;
        last_slot = best[r];
    }
    if (sv.theme >= 4) sv.theme = 0;
}

void save_write(void) {
    uint8_t tries;
    static const uint8_t commit = 0x00;
    dirty = 0;
    if (!flash_ok) return;
    pack();
    if (same_as_last()) return;
    for (tries = 0; tries < 6; tries++) {
        if (next_slot >= SLOTS) {
            // region full: continue in the other one, erasing it first if needed
            act ^= 1;
            next_slot = 0;
            if (region_used(act) && !region_erase(act)) break;
        }
        if (!slot_blank(act, next_slot)) { next_slot++; continue; }
        rec[0] = REC_MARK;
        rec[1] = REC_VER;
        rec[2] = (uint8_t)(seq + 1);
        rec[3] = (uint8_t)((seq + 1) >> 8);
        memset(rec + 4 + PAYLOAD, 0xFF, REC - 2 - 4 - PAYLOAD);
        rec[REC - 2] = rec_sum(rec);
        rec[REC - 1] = 0xFF;
        if (slot_program(act, next_slot, 0, rec, REC - 1) &&
            slot_program(act, next_slot, REC - 1, &commit, 1) &&
            slot_valid(act, next_slot)) {
            seq++;
            last_ok = 1;
            last_region = act;
            last_slot = next_slot++;
            return;
        }
        next_slot++;            // bad slot: skip it
        pack();                 // slot_valid() reused rec
    }
    flash_ok = 0;               // the chip isn't taking writes: stop trying this session
}

void save_dirty(void) {
    if (!dirty) since = 0;
    dirty = 1;
}

void save_tick(void) {
#if FLASH_AUTOSAVE_SECS > 0
    if (dirty && ++since >= FLASH_AUTOSAVE_SECS) save_write();
#endif
}

uint8_t save_available(void) { return flash_ok; }

#endif
