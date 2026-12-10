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


# ---------------------------------------------------------------- 1. fresh chip, tutorial
fresh_chip()
h = boot()
finish_tutorial(h)
h.tick(60)
check(scene(h) == 1, 'tutorial finished, at home')
check(sv(h)[6] == 1, 'tut_done set in RAM')
power_off(h)
rs = records()
check(len(rs) >= 1 and all(r[3] for r in rs), 'records written and valid: %s' % rs)

# ---------------------------------------------------------------- 2. survives power cycle
h = boot()
to_home(h)
check(scene(h) == 1, 'after power cycle, title -> home (tutorial remembered)')
# start a 6x6 easy game, place one symbol
h.press('a'); h.tick(90)
cell = sym_of(ROM, '_cell')
giv = sym_of(ROM, '_giv')
idx = [i for i in range(64) if (i >> 3) < 6 and (i & 7) < 6 and not h.mem(giv + i)][0]
h.press('a'); h.tick(10)
placed = h.mem(cell + idx)
check(placed != 0, 'placed a symbol')
n_before = len(records())
power_off(h)  # immediately: the move is not saved yet (autosave after 30 s)
h = boot()
to_home(h)
s = sv(h)
check(s[37] == 1, 'started game is resumable (saved when it started? has_resume=%d)' % s[37])

# play again and wait for the 30 s autosave
h.press('a'); h.tick(90)
h.press('a'); h.tick(10)
before = h.mem(cell + idx)
h.tick(60 * 33)
power_off(h)
h = boot()
to_home(h)
s = sv(h)
check(s[37] == 1 and s[53 + idx] == before, 'autosave after 30 s kept the move (cell=%d, want %d)' % (s[53 + idx], before))

# ---------------------------------------------------------------- 3. fill both regions
h.press('a'); h.tick(90)
sfx_expected = None
for k in range(75):
    pause_toggle_sound(h)
s = sv(h)
sfx_expected = s[5]
power_off(h)
rs = records()
regs = sorted(set(r[0] for r in rs))
seqs = [r[2] for r in rs if r[3]]
print('   records now: %d, regions in use %s, seq %d..%d' % (len(rs), regs, min(seqs), max(seqs)))
check(max(seqs) >= 2 * SLOTS + 5, 'wrapped through both regions (newest seq %d)' % max(seqs))
h = boot()
to_home(h)
check(sv(h)[5] == sfx_expected, 'after rollover + power cycle, newest setting restored (sfx=%d)' % sv(h)[5])

# ---------------------------------------------------------------- 4. power cut mid-save
h.press('a'); h.tick(90)
budget = sym_of(ROM, '_fl_sim_budget')
s_prev = sv(h)[5]
h.press('start'); h.tick(50)
for _ in range(3):
    h.press('down'); h.tick(6)
h.press('a'); h.tick(10)          # toggles sfx (dirty)
h.pb.memory[budget] = 40           # power dies 40 bytes into the next write
h.pb.memory[budget + 1] = 0
h.press('b'); h.tick(50)           # leaving the menu saves -> torn record
power_off(h)
torn = [r for r in records() if not r[3]]
check(len(torn) >= 1, 'a torn (uncommitted) record exists: %s' % torn[:2])
h = boot()
to_home(h)
check(sv(h)[5] == s_prev, 'torn record ignored, previous save loaded (sfx=%d, want %d)' % (sv(h)[5], s_prev))
check(h.mem(sym_of(ROM, '_flash_ok')) == 1 if '_flash_ok' in open(ROM[:-3] + '.noi').read() else True, 'saving still enabled')
# and saving continues after the torn slot
h.press('a'); h.tick(90)
pause_toggle_sound(h)
want = sv(h)[5]
power_off(h)
h = boot()
to_home(h)
check(sv(h)[5] == want, 'saves continue after the torn slot')
power_off(h)

print('\n%d failure(s)' % fails)
sys.exit(1 if fails else 0)
