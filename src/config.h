// Build-time configuration.
//
// Select the save backend with `make SAVE=sram` (default) or `make SAVE=flash`.
// The Makefile passes -DSAVE_BACKEND=... and sets the matching cartridge header.
#ifndef CONFIG_H
#define CONFIG_H

#define SAVE_SRAM  1   // battery-backed cartridge RAM (MBC1 + RAM + battery)
#define SAVE_FLASH 2   // batteryless: save records written into the cart's flash ROM (MBC5)

#ifndef SAVE_BACKEND
#define SAVE_BACKEND SAVE_SRAM
#endif

// ---------------------------------------------------------------------------
// Flash save settings (only used when SAVE_BACKEND == SAVE_FLASH)
// ---------------------------------------------------------------------------
//
// The save area is two regions (A and B) of FLASH_REGION_BANKS ROM banks each,
// starting at FLASH_SAVE_BANK. Records are appended inside a region; when it is
// full, saving continues in the other region, which is erased first. The previous
// region keeps the last good save until the new one is complete, so a power cut
// never loses everything.
//
// Defaults: ROM image 512 KB, regions at 0x40000 and 0x60000 (128 KB apart), each
// using its first 64 KB. One sector-erase command at the start of a region clears
// that 64 KB on chips with 64 KB sectors (29LV160/320/640, S29GL032/064, ...) and on
// chips with 128 KB sectors (S29GL128/256, M29W128, MSP55LV128, ...).
#ifndef FLASH_SAVE_BANK
#define FLASH_SAVE_BANK     16   // first bank of region A (bank 16 = 0x40000)
#endif
#ifndef FLASH_REGION_BANKS
#define FLASH_REGION_BANKS  8    // distance between region A and B, in 16 KB banks
#endif
#ifndef FLASH_DATA_BANKS
#define FLASH_DATA_BANKS    4    // banks per region actually used (one erase sector)
#endif

// Flash command set. FLASH_CMD_AUTO probes the four common repro-board layouts at
// boot (command addresses 0xAAA/0x555 or 0x555/0x2AA, data lines D0/D1 straight or
// swapped) and uses the first one the chip answers to. Force one with 0..3:
//   0: 0xAAA/0x555, 0xAA/0x55     1: 0xAAA/0x555, 0xA9/0x56 (D0/D1 swapped)
//   2: 0x555/0x2AA, 0xAA/0x55     3: 0x555/0x2AA, 0xA9/0x56 (D0/D1 swapped)
#define FLASH_CMD_AUTO 0xFF
#ifndef FLASH_CMD_SET
#define FLASH_CMD_SET FLASH_CMD_AUTO
#endif

// In-progress boards are written at most this often (seconds of play). Finishing a
// puzzle, opening the menu and changing settings always save immediately.
// 0 turns the timed autosave off: a board in progress is then only saved at those
// events (and when a puzzle starts), so a power cut loses the moves since then.
#ifndef FLASH_AUTOSAVE_SECS
#define FLASH_AUTOSAVE_SECS 30
#endif

// FLASH_SIM: test build only. Emulates the flash chip in cartridge RAM so the save
// logic can be exercised in emulators, which don't emulate flash writes.
#ifndef FLASH_SIM
#define FLASH_SIM 0
#endif

#endif
