# Binairo for Game Boy - build with GBDK-2020
#
#   make                      battery save (MBC1 + RAM + battery, 64 KB)    -> binairo.gb
#   make SAVE=flash           batteryless flash save (MBC5, 512 KB)         -> binairo-flash.gb
#   make SAVE=flashsim        test build: flash emulated in cartridge RAM   -> binairo-flashsim.gb
#
# Pass GBDK=/path/to/gbdk if GBDK-2020 isn't in ./gbdk.
# Flash options (see src/config.h) can be overridden, e.g.
#   make SAVE=flash FLASH_DEFS="-DFLASH_CMD_SET=1"
#   make SAVE=flash AUTOSAVE=0        no timed autosave (save on events only)
#   make SAVE=flash AUTOSAVE=120      timed autosave every 2 minutes of play (1..255)
GBDK ?= gbdk
LCC  = $(GBDK)/bin/lcc
SAVE ?= sram
ifdef AUTOSAVE
  FLASH_DEFS += -DFLASH_AUTOSAVE_SECS=$(AUTOSAVE)
endif

COMMON = -Wm-yc -Wm-yn"BINAIRO" -Wl-m -Wl-j
SRC = src/gfx.c src/main.c src/font.c src/sound.c src/save.c src/hint.c src/game.c src/menu.c src/assets.c src/puzzles.c

ifeq ($(SAVE),sram)
  ROM  = binairo.gb
  CART = -Wl-yt0x03 -Wl-yo4 -Wl-ya1
  DEFS = -DSAVE_BACKEND=1
else ifeq ($(SAVE),flash)
  ROM  = binairo-flash.gb
  CART = -Wl-yt0x19 -Wl-yo32
  DEFS = -DSAVE_BACKEND=2 $(FLASH_DEFS)
  SRC += src/save_flash.c src/flash_ram.s
else ifeq ($(SAVE),flashsim)
  ROM  = binairo-flashsim.gb
  CART = -Wl-yt0x1B -Wl-yo32 -Wl-ya1
  DEFS = -DSAVE_BACKEND=2 -DFLASH_SIM=1 $(FLASH_DEFS)
  SRC += src/save_flash.c
else
  $(error SAVE must be sram, flash or flashsim)
endif

all: $(ROM)

$(ROM): $(SRC) src/*.h FORCE
	$(LCC) $(COMMON) $(CART) $(DEFS) -o $@ $(SRC)

assets:
	python3 tools/gen_assets.py
	python3 tools/gen_puzzles.py 120 src/puzzles.c

clean:
	rm -f *.gb *.o *.map *.sym *.noi *.ihx src/*.o src/*.asm src/*.lst src/*.sym

FORCE:
.PHONY: all assets clean FORCE
