;; Flash chip routines for batteryless saves (AMD/JEDEC command set).
;;
;; While the chip is programming or erasing, the cartridge ROM can't be read, so
;; this code is copied to WRAM (save_flash.c) and called with interrupts off.
;; It must stay relocatable: only relative jumps, no calls, no absolute
;; references into this block. Parameters are passed in the _fl_* globals.
;;
;; Entry points (offsets from _flash_ram_start):
;;   _fr_program : program _fl_len bytes from _fl_src to bank _fl_bank, addr _fl_dst
;;   _fr_erase   : sector-erase the sector containing bank _fl_bank, addr 0x4000
;;   _fr_detect  : enter autoselect mode, copy 0x0000-0x0003 to _fl_id, reset,
;;                 copy 0x0000-0x0003 again to _fl_chk
;; All end by selecting ROM bank _fl_ret_bank again. _fl_result: 0 = ok, 1 = timeout.

        .module flash_ram

        .globl _fl_a1, _fl_a2, _fl_d1, _fl_d2
        .globl _fl_bank, _fl_dst, _fl_src, _fl_len, _fl_ret_bank, _fl_result
        .globl _fl_id, _fl_chk

        .area _CODE

_flash_ram_start::

;; ---------------------------------------------------------------- program
_fr_program::
        ld      a, (_fl_bank)
        ld      (#0x2000), a            ; MBC5 ROM bank, low 8 bits
        xor     a
        ld      (#0x3000), a            ; MBC5 ROM bank, bit 8
        ld      a, (_fl_dst)
        ld      l, a
        ld      a, (_fl_dst+1)
        ld      h, a                    ; HL = destination (0x4000-0x7FFF)
        ld      a, (_fl_src)
        ld      e, a
        ld      a, (_fl_src+1)
        ld      d, a                    ; DE = source (RAM)
        ld      a, (_fl_len)
        ld      b, a                    ; B = byte count (1..255)
00100$:
        ld      a, (de)
        cp      #0xFF                   ; erased state, nothing to program
        jr      z, 00150$
        ld      c, a                    ; C = data byte
        push    hl
        ld      a, (_fl_a1)             ; [a1] = d1
        ld      l, a
        ld      a, (_fl_a1+1)
        ld      h, a
        ld      a, (_fl_d1)
        ld      (hl), a
        ld      a, (_fl_a2)             ; [a2] = d2
        ld      l, a
        ld      a, (_fl_a2+1)
        ld      h, a
        ld      a, (_fl_d2)
        ld      (hl), a
        ld      a, (_fl_a1)             ; [a1] = 0xA0 (program)
        ld      l, a
        ld      a, (_fl_a1+1)
        ld      h, a
        ld      (hl), #0xA0
        pop     hl
        ld      (hl), c                 ; the byte itself
        push    de                      ; poll until the byte reads back
        ld      de, #0
00110$:
        ld      a, (hl)                 ; status reads never equal the data (DQ7 inverted)
        cp      c
        jr      z, 00120$
        dec     de
        ld      a, d
        or      e
        jr      nz, 00110$
        pop     de
        jr      00190$                  ; timeout
00120$:
        pop     de
00150$:
        inc     hl
        inc     de
        dec     b
        jr      nz, 00100$
        xor     a
        ld      (_fl_result), a
        jr      00199$
00190$:
        ld      a, #0xF0                ; reset to read mode
        ld      (#0x0000), a
        ld      a, #1
        ld      (_fl_result), a
00199$:
        ld      a, (_fl_ret_bank)
        ld      (#0x2000), a
        ret

;; ---------------------------------------------------------------- erase
_fr_erase::
        ld      a, (_fl_bank)
        ld      (#0x2000), a
        xor     a
        ld      (#0x3000), a
        ld      a, (_fl_a1)             ; AA 55 80 AA 55 30
        ld      l, a
        ld      a, (_fl_a1+1)
        ld      h, a
        ld      a, (_fl_a2)
        ld      e, a
        ld      a, (_fl_a2+1)
        ld      d, a                    ; HL = a1, DE = a2
        ld      a, (_fl_d1)
        ld      (hl), a
        ld      a, (_fl_d2)
        ld      (de), a
        ld      (hl), #0x80
        ld      a, (_fl_d1)
        ld      (hl), a
        ld      a, (_fl_d2)
        ld      (de), a
        ld      hl, #0x4000
        ld      (hl), #0x30             ; sector erase at bank start
        ld      b, #64                  ; ~64 x 65536 polls, tens of seconds max
00200$:
        ld      de, #0
00210$:
        ld      a, (hl)
        cp      #0xFF                   ; during erase DQ7 reads 0
        jr      z, 00220$
        dec     de
        ld      a, d
        or      e
        jr      nz, 00210$
        dec     b
        jr      nz, 00200$
        ld      a, #0xF0
        ld      (#0x0000), a
        ld      a, #1
        ld      (_fl_result), a
        jr      00299$
00220$:
        xor     a
        ld      (_fl_result), a
00299$:
        ld      a, (_fl_ret_bank)
        ld      (#0x2000), a
        ret

;; ---------------------------------------------------------------- detect
_fr_detect::
        ld      a, (_fl_a1)             ; AA 55 90 = autoselect
        ld      l, a
        ld      a, (_fl_a1+1)
        ld      h, a
        ld      a, (_fl_a2)
        ld      e, a
        ld      a, (_fl_a2+1)
        ld      d, a
        ld      a, (_fl_d1)
        ld      (hl), a
        ld      a, (_fl_d2)
        ld      (de), a
        ld      (hl), #0x90
        ld      hl, #0x0000
        ld      de, #_fl_id
        ld      b, #4
00300$:
        ld      a, (hl+)
        ld      (de), a
        inc     de
        dec     b
        jr      nz, 00300$
        ld      a, #0xF0                ; reset to read mode
        ld      (#0x0000), a
        ld      hl, #0x0000
        ld      de, #_fl_chk
        ld      b, #4
00310$:
        ld      a, (hl+)
        ld      (de), a
        inc     de
        dec     b
        jr      nz, 00310$
        ld      a, (_fl_ret_bank)
        ld      (#0x2000), a
        ret

_flash_ram_end::
