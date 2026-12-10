"""Run the real flash routines (copied out of binairo-flash.gb) in a tiny SM83
interpreter, wired to an MBC5 and a model of an AMD/JEDEC flash chip.

Boards modelled: command addresses 0xAAA/0x555 or 0x555/0x2AA, data lines D0/D1
straight or swapped, and a board whose flash write-enable isn't wired to /WR.
"""
import sys

ROM = 'binairo-flash.gb'
NOI = 'binairo-flash.noi'
rom = open(ROM, 'rb').read()
S = {}
for l in open(NOI):
    p = l.split()
    if len(p) == 3 and p[0] == 'DEF':
        S[p[1]] = int(p[2], 16)


def swap01(v):
    return (v & 0xFC) | ((v & 1) << 1) | ((v >> 1) & 1)


class Flash:
    """AMD command set, byte mode. Chip sees data through the board's wiring."""
    def __init__(self, image, a1, a2, swapped, writable=True, sector=0x10000):
        self.mem = bytearray(image) + bytearray(b'\xff' * (0x200000 - len(image)))
        self.a1, self.a2, self.swapped, self.writable, self.sector = a1, a2, swapped, writable, sector
        self.state = 'read'
        self.busy = 0
        self.busy_val = 0
        self.toggle = 0
        self.log = []

    def _in(self, v):
        return swap01(v) if self.swapped else v

    def _out(self, v):
        return swap01(v) if self.swapped else v

    def write(self, addr, val):
        if not self.writable:
            return
        v = self._in(val)          # what the chip actually sees
        a = addr & 0xFFF
        st = self.state
        if v == 0xF0 and st != 'prog':       # reset (a 0xF0 data byte is still programmed)
            self.state = 'read'
            return
        if st in ('read', 'id') and a == self.a1 and v == 0xAA:
            self.state = 'u1' if st == 'read' else 'id_u1'
        elif st == 'u1' and a == self.a2 and v == 0x55:
            self.state = 'u2'
        elif st == 'u2' and a == self.a1:
            if v == 0xA0:
                self.state = 'prog'
            elif v == 0x80:
                self.state = 'e1'
            elif v == 0x90:
                self.state = 'id'
            else:
                self.state = 'read'
        elif st == 'prog':
            stored = self.mem[addr] & val       # can only clear bits (kept in CPU view)
            self.mem[addr] = stored
            self.busy = 3
            self.busy_val = val
            self.state = 'read'
            self.log.append(('prog', addr, val))
        elif st == 'e1' and a == self.a1 and v == 0xAA:
            self.state = 'e2'
        elif st == 'e2' and a == self.a2 and v == 0x55:
            self.state = 'e3'
        elif st == 'e3' and v == 0x30:
            base = addr - addr % self.sector
            for i in range(base, base + self.sector):
                self.mem[i] = 0xFF
            self.busy = 50
            self.busy_val = 0xFF
            self.state = 'read'
            self.log.append(('erase', base))
        elif st == 'id':
            pass                                # stays in autoselect until reset
        else:
            self.state = 'read'                 # invalid sequence

    def read(self, addr):
        if self.busy:
            self.busy -= 1
            self.toggle ^= 0x40
            dq7 = (~self.busy_val) & 0x80
            return self._out(dq7 | self.toggle | 0x08)
        if self.state == 'id':
            ids = [0x01, 0x01, 0xC4, 0x22]      # manufacturer / device
            return self._out(ids[addr & 3])
        return self.mem[addr]                    # array data is stored as the CPU sees it


class Machine:
    def __init__(self, flash):
        self.f = flash
        self.bank = 1
        self.ram = bytearray(0x10000)
        self.ins = 0

    def rd(self, a):
        if a < 0x4000:
            return self.f.read(a)
        if a < 0x8000:
            return self.f.read(self.bank * 0x4000 + a - 0x4000)
        return self.ram[a]

    def wr(self, a, v):
        v &= 0xFF
        if a < 0x8000:
            if 0x2000 <= a < 0x3000:
                self.bank = (self.bank & 0x100) | v
            elif 0x3000 <= a < 0x4000:
                self.bank = (self.bank & 0xFF) | ((v & 1) << 8)
            chip = a if a < 0x4000 else self.bank * 0x4000 + a - 0x4000
            self.f.write(chip, v)
        else:
            self.ram[a] = v

    def call(self, pc):
        r = dict(a=0, b=0, c=0, d=0, e=0, h=0, l=0, z=0, cy=0, sp=0xDFF0)
        self.wr(r['sp'] - 1, 0xFF); self.wr(r['sp'] - 2, 0xFF); r['sp'] -= 2   # return to 0xFFFF
        def hl(): return r['h'] << 8 | r['l']
        def de(): return r['d'] << 8 | r['e']
        def set16(x, y, v): r[x] = (v >> 8) & 0xFF; r[y] = v & 0xFF
        while pc != 0xFFFF:
            self.ins += 1
            if self.ins > 50_000_000:
                raise RuntimeError('runaway')
            op = self.rd(pc); n8 = self.rd(pc + 1); n16 = n8 | self.rd(pc + 2) << 8
            def jr(cond):
                nonlocal pc
                off = n8 - 256 if n8 > 127 else n8
                pc = pc + 2 + off if cond else pc + 2
            regs = {0x7: 'a', 0x0: 'b', 0x1: 'c', 0x2: 'd', 0x3: 'e', 0x4: 'h', 0x5: 'l'}
            if op == 0xFA: r['a'] = self.rd(n16); pc += 3
            elif op == 0xEA: self.wr(n16, r['a']); pc += 3
            elif op == 0xAF: r['a'] = 0; r['z'] = 1; r['cy'] = 0; pc += 1
            elif op == 0x3E: r['a'] = n8; pc += 2
            elif op == 0x06: r['b'] = n8; pc += 2
            elif 0x40 <= op <= 0x7F and op != 0x76 and (op & 7) != 6 and ((op >> 3) & 7) != 6:
                r[regs[(op >> 3) & 7]] = r[regs[op & 7]]; pc += 1
            elif op == 0x1A: r['a'] = self.rd(de()); pc += 1
            elif op == 0x12: self.wr(de(), r['a']); pc += 1
            elif op == 0x7E: r['a'] = self.rd(hl()); pc += 1
            elif op == 0x77: self.wr(hl(), r['a']); pc += 1
            elif op == 0x71: self.wr(hl(), r['c']); pc += 1
            elif op == 0x36: self.wr(hl(), n8); pc += 2
            elif op == 0x2A: r['a'] = self.rd(hl()); set16('h', 'l', hl() + 1); pc += 1
            elif op == 0xFE: r['z'] = int(r['a'] == n8); r['cy'] = int(r['a'] < n8); pc += 2
            elif op == 0xB9: r['z'] = int(r['a'] == r['c']); pc += 1
            elif op == 0xB3: r['a'] |= r['e']; r['z'] = int(r['a'] == 0); r['cy'] = 0; pc += 1
            elif op == 0x28: jr(r['z'])
            elif op == 0x20: jr(not r['z'])
            elif op == 0x18: jr(True)
            elif op == 0xE5: r['sp'] -= 2; self.wr(r['sp'], r['l']); self.wr(r['sp'] + 1, r['h']); pc += 1
            elif op == 0xD5: r['sp'] -= 2; self.wr(r['sp'], r['e']); self.wr(r['sp'] + 1, r['d']); pc += 1
            elif op == 0xE1: r['l'] = self.rd(r['sp']); r['h'] = self.rd(r['sp'] + 1); r['sp'] += 2; pc += 1
            elif op == 0xD1: r['e'] = self.rd(r['sp']); r['d'] = self.rd(r['sp'] + 1); r['sp'] += 2; pc += 1
            elif op == 0x11: set16('d', 'e', n16); pc += 3
            elif op == 0x21: set16('h', 'l', n16); pc += 3
            elif op == 0x1B: set16('d', 'e', de() - 1); pc += 1
            elif op == 0x23: set16('h', 'l', hl() + 1); pc += 1
            elif op == 0x13: set16('d', 'e', de() + 1); pc += 1
            elif op == 0x05: r['b'] = (r['b'] - 1) & 0xFF; r['z'] = int(r['b'] == 0); pc += 1
            elif op == 0xC9:
                pc = self.rd(r['sp']) | self.rd(r['sp'] + 1) << 8; r['sp'] += 2
            else:
                raise RuntimeError('unhandled opcode %02X at %04X' % (op, pc))


RAMCODE = S['_ram_code']
START, END = S['_flash_ram_start'], S['_flash_ram_end']
code = rom[START:END]
ENTRY = {k: RAMCODE + S[k] - START for k in ('_fr_program', '_fr_erase', '_fr_detect')}


def setup(m, ret_bank=1):
    m.ram[RAMCODE:RAMCODE + len(code)] = code
    m.ram[S['_fl_ret_bank']] = ret_bank


def set16(m, name, v):
    m.ram[S[name]] = v & 0xFF
    m.ram[S[name] + 1] = v >> 8


VARIANTS = [(0xAAA, 0x555, 0xAA, 0x55), (0xAAA, 0x555, 0xA9, 0x56),
            (0x555, 0x2AA, 0xAA, 0x55), (0x555, 0x2AA, 0xA9, 0x56)]


def set_cmd(m, v):
    a1, a2, d1, d2 = VARIANTS[v]
    set16(m, '_fl_a1', a1); set16(m, '_fl_a2', a2)
    m.ram[S['_fl_d1']] = d1; m.ram[S['_fl_d2']] = d2


def probe(m, v):
    """same logic as probe() in save_flash.c"""
    ref = [m.rd(i) for i in range(4)]
    set_cmd(m, v)
    m.call(ENTRY['_fr_detect'])
    chk = [m.ram[S['_fl_chk'] + i] for i in range(4)]
    idv = [m.ram[S['_fl_id'] + i] for i in range(4)]
    if chk != ref:
        m.call(ENTRY['_fr_detect'])
        return False
    return idv != ref


def program(m, bank, addr, data):
    base = 0xC800
    m.ram[base:base + len(data)] = bytes(data)
    m.ram[S['_fl_bank']] = bank
    set16(m, '_fl_dst', addr); set16(m, '_fl_src', base)
    m.ram[S['_fl_len']] = len(data)
    m.call(ENTRY['_fr_program'])
    return m.ram[S['_fl_result']]


def erase(m, bank):
    m.ram[S['_fl_bank']] = bank
    m.call(ENTRY['_fr_erase'])
    return m.ram[S['_fl_result']]


fails = 0
def check(c, msg):
    global fails
    print(('PASS ' if c else 'FAIL ') + msg)
    fails += 0 if c else 1


print('routine: %d bytes at ROM %04X, copied to RAM %04X' % (len(code), START, RAMCODE))
boards = [('AAA/555 straight', 0xAAA, 0x555, False), ('AAA/555 D0/D1 swapped', 0xAAA, 0x555, True),
          ('555/2AA straight', 0x555, 0x2AA, False), ('555/2AA D0/D1 swapped', 0x555, 0x2AA, True)]
for want, (name, a1, a2, sw) in enumerate(boards):
    for sector in (0x10000, 0x20000):
        f = Flash(rom, a1, a2, sw, sector=sector)
        m = Machine(f)
        setup(m)
        found = next((v for v in range(4) if probe(m, v)), None)
        tag = '%s, %d KB sectors' % (name, sector // 1024)
        check(found == want, '%s: detected command set %s' % (tag, found))
        check(f.state == 'read' and m.bank == 1, '%s: chip back in read mode, bank 1 restored' % tag)
        set_cmd(m, want)
        rec = bytes((i * 7 + 3) & 0xFF for i in range(127))
        res = program(m, 16, 0x4000 + 128 * 5, rec)
        res2 = program(m, 16, 0x4000 + 128 * 5 + 127, [0x00])
        got = bytes(f.mem[16 * 0x4000 + 640: 16 * 0x4000 + 768])
        check(res == 0 and res2 == 0 and got == rec + b'\x00', '%s: record programmed into bank 16' % tag)
        check(m.bank == 1, '%s: bank restored after program' % tag)
        check(f.mem[:0x10000] == bytearray(rom[:0x10000]), '%s: game code untouched' % tag)
        # program over non-erased bytes must fail cleanly
        res = program(m, 16, 0x4000 + 640, [0xFF ^ 0x01] * 4)
        check(res == 1 and f.state == 'read', '%s: writing over used bytes reports failure' % tag)
        res = erase(m, 16)
        check(res == 0 and all(b == 0xFF for b in f.mem[0x40000:0x50000]), '%s: sector erase at bank 16' % tag)
        check(f.mem[0x60000:0x60010] == bytearray(b'\xff' * 16) and f.mem[:0x40000] == bytearray(rom[:0x40000]),
              '%s: erase only touched the save region' % tag)
        res = program(m, 24, 0x4000, [0x42, 0x01])
        check(res == 0 and f.mem[24 * 0x4000] == 0x42, '%s: program region B (bank 24)' % tag)

# board without writable flash (e.g. write-enable on the audio pin)
f = Flash(rom, 0xAAA, 0x555, False, writable=False)
m = Machine(f)
setup(m)
check(not any(probe(m, v) for v in range(4)), 'non-writable board: no command set detected (saving disabled)')

print('\n%d failure(s)' % fails)
sys.exit(1 if fails else 0)
