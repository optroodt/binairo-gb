"""FLASH_SIM build with AUTOSAVE=0: moves are only saved at events, never on a timer."""
import sys
sys.path.insert(0, 'test')
import t_flashsim_lib as L
from common_flow import finish_tutorial, scene, sym_of


def live_records(h):
    """count committed records straight from cartridge RAM (the .ram file is only written at power-off)"""
    n = 0
    for reg in range(2):
        for s in range(L.SLOTS):
            a = 0xA000 + reg * 4096 + s * 128
            if h.pb.memory[0, a] == 0x42 and h.pb.memory[0, a + 127] == 0x00:
                n += 1
    return n

ROM = sys.argv[1] if len(sys.argv) > 1 else 'binairo-flashsim.gb'
L.ROM = ROM; L.RAMF = ROM + '.ram'
L.fresh_chip()
h = L.boot(); finish_tutorial(h); h.tick(60)
h.press('a'); h.tick(90)                           # start 6x6 easy (checkpoint)
n0 = live_records(h)
cell = sym_of(ROM, '_cell'); giv = sym_of(ROM, '_giv')
idx = [i for i in range(64) if (i >> 3) < 6 and (i & 7) < 6 and not h.mem(giv + i)][0]
h.press('a'); h.tick(10)
placed = h.mem(cell + idx)
h.tick(60 * 70)                                    # 70 s of play
n1 = live_records(h)
L.check(n1 == n0, 'no record written during 70 s of play (%d -> %d)' % (n0, n1))
h.press('start'); h.tick(60)                       # opening the menu is a save event
n2 = live_records(h)
L.check(n2 == n0 + 1, 'opening the menu saved (%d -> %d)' % (n0, n2))
h.press('b'); h.tick(60)
L.power_off(h)
h = L.boot(); L.to_home(h)
s = L.sv(h)
L.check(s[37] == 1 and s[53 + idx] == placed, 'move restored after power cycle (cell=%d, want %d)' % (s[53 + idx], placed))
print('\n%d failure(s)' % L.fails); sys.exit(1 if L.fails else 0)
