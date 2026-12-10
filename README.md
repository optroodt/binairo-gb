# Binairo for Game Boy

A Game Boy / Game Boy Color version of **Binairo**, the Playdate logic puzzle by Pocket Games
(https://pocketgames.itch.io/binairo), written in C for **GBDK-2020**.

> [!NOTE]
> This game was entirely created by Claude Opus 5.5 on High effort.

Fill the grid with 0s and 1s:

1. Every row and column holds as many 0s as 1s.
2. No more than two identical symbols next to each other.
3. All rows and all columns are unique.

## What's in it

- 480 generated puzzles: 6x6 and 8x8, Easy and Hard (120 each). Every puzzle has one solution
  and can be solved by logic alone.
- An interactive tutorial that teaches the three rules on a demo puzzle, following the Playdate one.
  It starts on first launch and you can replay it with B on the home screen.
- A hint system with step-by-step explanations: *Find Pairs*, *Avoid Trios*, *Same Sum*,
  *Look Ahead*, *Be Unique*, and a *Mistake* check that spots wrong symbols and removes them.
  The board dims except for the cells the hint is about, the hint panel slides in from the right
  and a `?` marks the target cell.
- Themes: 0/1, circles, squares and -/+ (START, then Theme).
- A timer, statistics per size and difficulty (started / won / rate), best times,
  and auto-save with resume. Saving uses battery RAM or, in the batteryless build,
  the cartridge's own flash chip (see "Save modes").
- A side menu, like the Playdate system menu, with a rules cheat-sheet.
- Sound effects and a win jingle. Sound can be turned off in the menu.
- Runs on DMG (4 shades) and in colour on CGB, using a Playdate-style silver/ink palette.

## Controls

| Button   | Action                                   |
|----------|------------------------------------------|
| D-pad    | Move the cursor                          |
| A        | Cycle cell: empty -> 0 -> 1 -> empty     |
| B        | Hint (the Playdate crank / B)            |
| SELECT   | Undo                                     |
| START    | Side menu (resume, new game, theme, sound, home) |

Home screen: Left/Right changes the size, Up/Down changes the difficulty, A plays or resumes,
B opens the tutorial, and SELECT goes to the title screen.

## Building

Requirements: GBDK-2020 (4.x) and Python 3. Pillow is optional; it's only used for the preview PNGs.

```sh
# (re)generate graphics and the puzzle bank - optional, generated files are included
make assets
# build the ROM
make GBDK=/path/to/gbdk                  # battery save   -> binairo.gb
make GBDK=/path/to/gbdk SAVE=flash       # batteryless    -> binairo-flash.gb
```

## Save modes

The save backend is picked at compile time with `SAVE=` (it sets `SAVE_BACKEND` in `src/config.h`):

| `SAVE=` | ROM | Cartridge header | How it saves |
|---|---|---|---|
| `sram` (default) | `binairo.gb`, 64 KB | MBC1 + RAM + battery | battery-backed save RAM, after every move |
| `flash` | `binairo-flash.gb`, 512 KB | MBC5, no RAM | writes into the cart's flash chip, no battery needed |
| `flashsim` | `binairo-flashsim.gb` | MBC5 + RAM + battery | test build: flash emulated in save RAM, for emulators |

How the batteryless save works:

- **Save area.** Two 64 KB regions at 0x40000 (bank 16) and 0x60000 (bank 24), left blank (0xFF)
  in the ROM image. The cart needs a flash chip of at least 512 KB, which is what repro boards use.
- **Append-only records.** Each save is a 128-byte record with a sequence number, checksum and a
  commit byte written last. Boot loads the newest complete record. A region holds 512 records; when
  it fills up, saving moves to the other region, erasing it first, so the last good save survives
  a power cut during an erase or a write.
- **When it saves.** Starting or finishing a puzzle, opening the menu, changing settings and leaving
  for the home screen save immediately. A board in progress is also saved every 30 seconds of play
  if it changed; build with `AUTOSAVE=0` to turn that timer off and save on those events only.
- **Wear.** Flash wears out by erasing, not by writing records. Each 64 KB region is erased once per
  1,024 saves (it holds 512 and the two regions alternate). Typical repro chips are rated for
  100,000 erases per block, which is about 100 million saves: at the worst case of one autosave every
  30 seconds, that's decades of non-stop play.
- **Erasing.** A region erase takes about a second with the screen blanked. It happens once every
  512 saves.
- **Chip detection.** At boot the game finds the flash command layout itself: command addresses
  0xAAA/0x555 or 0x555/0x2AA, data lines D0/D1 straight or swapped. If no writable chip answers
  (or in an emulator), the title screen says "No save chip found: not saving" and the game plays
  normally without saving.

Options in `src/config.h`, overridable from the command line:

```sh
make SAVE=flash AUTOSAVE=0                         # no timed autosave
make SAVE=flash AUTOSAVE=120                       # autosave every 2 minutes of play
make SAVE=flash FLASH_DEFS="-DFLASH_CMD_SET=1"     # force a command layout
```

- `AUTOSAVE` (sets `FLASH_AUTOSAVE_SECS`, default 30): seconds of play between saves of a board in
  progress, 1-255, or 0 to save only on events.
- `FLASH_CMD_SET`: force one command layout (0-3) instead of auto-detecting.
- `FLASH_SAVE_BANK`, `FLASH_REGION_BANKS`, `FLASH_DATA_BANKS`: where the save regions are.

Limits:

- Only boards whose flash write-enable is wired to the cartridge /WR pin can save from the game.
  Boards wired to the AUDIO pin can't; on those the game reports that saving is off.
- Erase blocks are assumed to be 64 KB or 128 KB, which covers the usual repro chips (29LV/S29GL
  families). A chip with larger blocks would need `FLASH_REGION_BANKS` raised.
- Saves from the battery build don't carry over to the flash build.
- Most emulators don't emulate flash writes. The flash code was tested with a model of the chip
  (`test/t_flash_chip.py`, all four command layouts) and the save logic with the `flashsim` build
  (`test/t_flashsim.py`: power cycles, region rollover, torn writes; `test/t_noautosave.py`: the
  `AUTOSAVE=0` build), not on a physical cartridge.

## Layout

```
src/main.c      boot, display modes (tile mode + full-screen bitmap mode), input, palettes
src/gfx.c       software surfaces, fast proportional-font renderer (asm blitter), bank-safe copies
src/game.c      board, cursor, HUD, hint panel, tutorial, win sequence      (ROM bank 1)
src/menu.c      title, home/statistics and side menu screens                (ROM bank 1)
src/hint.c      hint engine (pairs, trios, counting, line enumeration, uniqueness, mistakes)
src/sound.c     sound effects and jingle
src/config.h    build-time settings (save backend, flash layout)
src/save.c      save defaults + battery (SRAM) backend
src/save_flash.c  batteryless backend: records, regions, chip detection
src/flash_ram.s   flash program/erase/detect routines, run from RAM
src/assets.c    generated tiles: cells, ring, sprites, logo, icons, rules card (ROM bank 2)
src/font.c      generated proportional font
src/puzzles.c   generated puzzle bank                                         (ROM bank 3)
tools/          font, asset and puzzle generators (Python)
test/           PyBoy test scripts used during development
```

Technical notes:

- The menus use a full-screen 160x144 bitmap. It needs 360 unique tiles, so the game flips LCDC
  bit 4 at scanline 72 to reach them.
- The game screen uses composable 2x2 cell tiles and the window layer for the sliding hint panel.
  On 8x8 boards the board scrolls to keep the hint's cells visible.

## Differences from the Playdate version

- The screen is 160x144 instead of 400x240, so layouts are condensed, and on 8x8 the hint panel
  covers part of the board (the board scrolls to compensate).
- There's no crank, so hints are on B. Undo on SELECT is new.
- Puzzles, graphics, font and texts are my own recreations in the original's style.
  No assets were taken from the Playdate game.

![Screenshots of Binairo](./images/binairo-screenshots.png)
