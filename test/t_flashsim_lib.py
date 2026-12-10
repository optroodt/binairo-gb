"""Batteryless-save logic test, using the FLASH_SIM build (flash emulated in cart RAM).

Power cycles = stop the emulator and start a new one from the persisted RAM file.
"""
import os, sys
sys.path.insert(0, 'test')
from harness import H
from common_flow import finish_tutorial, scene, sym_of

ROM = 'binairo-flashsim.gb'
RAMF = ROM + '.ram'
SLOTS = 32


def fresh_chip():
    open(RAMF, 'wb').write(b'\xff' * 8192)


def boot():
    h = H(rom=ROM)
    return h


def power_off(h):
    h.pb.stop(save=True)


def sv(h):
    a = sym_of(ROM, '_sv')
    return [h.mem(a + i) for i in range(310)]


def rec_sum(r):
    c = 0x5A
    for b in r[:126]:
        c = ((c << 1) | (c >> 7)) & 0xFF
        c ^= b
    return c


def records():
    d = open(RAMF, 'rb').read()
    out = []
    for reg in range(2):
        for s in range(SLOTS):
            r = d[reg * 4096 + s * 128: reg * 4096 + s * 128 + 128]
            if r[0] == 0xFF:
                continue
            ok = r[0] == 0x42 and r[1] == 1 and r[127] == 0 and r[126] == rec_sum(r)
            out.append((reg, s, r[2] | r[3] << 8, ok, r[5]))  # r[5] = sfx byte
    return out


def to_home(h):
    h.tick(150)
    h.press('a')
    h.tick(80)


def pause_toggle_sound(h):
    """open the side menu from the game, toggle Sound, leave (one checkpoint save)"""
    h.press('start'); h.tick(50)
    for _ in range(3):
        h.press('down'); h.tick(6)
    h.press('a'); h.tick(10)
    h.press('b'); h.tick(50)


fails = 0
def check(cond, msg):
    global fails
    print(('PASS ' if cond else 'FAIL ') + msg)
    if not cond:
        fails += 1


