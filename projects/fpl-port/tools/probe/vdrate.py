"""Screen refreshes per second and what each one shows, live view or a take (RAM only):
    ... vdrate.py install | rates [SECS] | remove | selftest

Hooks the display VD handler's  bl 0xC017FBD0  at 0xC012CB84 (behind the core's own hook on its entry): counts,
and logs one word per VD in a ring: LCD index (0x30192024 bits 28:24) | encoder ring (0x301832E8) << 8 | preview
ring (0x301835E8) << 16 | 0x80000000.  The two writers are read only while the encoder's ring is a take's (0x30220074 = 5).
"""
import json, os, struct, sys, time
import vddcount as V

SITE, TARGET, RING = 0xC012CB84, 0xC017FBD0, 128
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'vdrate.json')
CODE = 128


def code(base):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    d = base + CODE
    src = f"""
        push {{r0, r1, r2, r3, r4, lr}}
        movw r2, #{d & 0xFFFF}
        movt r2, #{d >> 16}
        ldr r3, [r2]
        and r4, r3, #{RING - 1}
        adds r3, #1
        str r3, [r2]
        add.w r4, r2, r4, lsl #2
        movw r1, #0x2024
        movt r1, #0x3019
        ldr r0, [r1]
        ubfx r0, r0, #24, #5
        orr r0, r0, #0x80000000
        movw r1, #0x0074
        movt r1, #0x3022
        ldr r3, [r1]
        and r3, r3, #31
        cmp r3, #5
        bne out
        movw r1, #0x32E8
        movt r1, #0x3018
        ldr r3, [r1]
        bfi r0, r3, #8, #5
        ldr.w r3, [r1, #0x300]
        bfi r0, r3, #16, #5
    out:
        str r0, [r4, #4]
        pop.w {{r0, r1, r2, r3, r4, lr}}
    """
    b = bytes(Ks(KS_ARCH_ARM, KS_MODE_THUMB).asm(src, base)[0])
    if len(b) % 4:
        b += b'\x00\xbf'
    w = V.t32('b', base + len(b), TARGET)
    b += struct.pack('<HH', w & 0xFFFF, w >> 16)
    assert len(b) <= CODE, len(b)
    return b + b'\x00\xbf' * ((CODE - len(b)) // 2)


SIZE = CODE + 4 + 4 * RING


def install():
    P, cave, rd, setw, flush = V.cam()
    if os.path.exists(STATE):
        raise SystemExit('vdrate.json exists: remove first')
    w0 = V.hw32(V.image(), SITE)
    assert w0 == V.t32('bl', SITE, TARGET)
    if rd(SITE)[0] != w0:
        raise SystemExit(f'{SITE:#x} holds {rd(SITE)[0]:#x}, not the stock call')
    base = cave.claim('vdrate', SIZE)
    blob = code(base) + bytes(SIZE - CODE)
    for i, x in enumerate(struct.unpack(f'<{SIZE // 4}I', blob)):
        setw(base + 4 * i, x)
    flush()
    assert struct.pack(f'<{CODE // 4}I', *rd(base, CODE // 4)) == blob[:CODE], 'cave readback'
    json.dump({'base': base, 'w0': w0}, open(STATE, 'w'))
    setw(SITE, V.t32('bl', SITE, base))
    flush()
    print(f'installed, cave {base:#x}')


def rates(secs):
    P, cave, rd, setw, flush = V.cam()
    d = json.load(open(STATE))['base'] + CODE

    def count():
        a = time.time()
        n = rd(d)[0]
        return n, (a + time.time()) / 2
    n0, t0 = count()
    time.sleep(secs)
    n1, t1 = count()
    ring = rd(d + 4, RING)
    n2, _ = count()
    print(f'{(n1 - n0) / (t1 - t0):.2f} refreshes/s over {t1 - t0:.1f} s; encoder ring {rd(0x30220074)[0]:#x}')
    seq = [ring[(n2 + k) % RING] for k in range(RING) if ring[(n2 + k) % RING] >> 31]
    print('LCD index      ', ''.join(str(w & 31) for w in seq))
    print('encoder writing', ''.join(str(w >> 8 & 31) for w in seq))
    print('preview writing', ''.join(str(w >> 16 & 31) for w in seq))


def remove():
    P, cave, rd, setw, flush = V.cam()
    st = json.load(open(STATE))
    setw(SITE, st['w0'])
    flush()
    os.remove(STATE)
    print('restored')


def selftest():
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    base, img = 0xC072E000, V.image()
    for cfg, want in ((5, 0x80020403), (3, 0x80000003)):
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(0xC0000000, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(0xC0000000, img)
        for a, n in ((0xD0000000, 0x10000), (0x30180000, 0x20000), (0x30220000, 0x1000)):
            mu.mem_map(a, n)
        for a, v in ((0x30192024, 0x03000000), (0x30220074, cfg), (0x301832E8, 0x30304), (0x301835E8, 0x10102),
                     (base + CODE, 129), (SITE, V.t32('bl', SITE, base))):
            mu.mem_write(a, struct.pack('<I', v))
        mu.mem_write(base, code(base))
        for i in range(13):
            mu.reg_write(UC_ARM_REG_R0 + i, 0x1100 + i)
        mu.reg_write(UC_ARM_REG_SP, 0xD0008000)
        mu.emu_start(SITE | 1, TARGET, count=100)
        assert [mu.reg_read(UC_ARM_REG_R0 + i) for i in range(13)] == [0x1100 + i for i in range(13)]
        assert mu.reg_read(UC_ARM_REG_SP) == 0xD0008000 and mu.reg_read(UC_ARM_REG_LR) == SITE + 5
        assert mu.reg_read(UC_ARM_REG_PC) == TARGET
        got = struct.unpack('<3I', mu.mem_read(base + CODE, 12))
        assert got == (130, 0, want), [hex(x) for x in got]
    print('ok')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'rates':
        rates(float(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif cmd in ('install', 'remove', 'selftest'):
        {'install': install, 'remove': remove, 'selftest': selftest}[cmd]()
    else:
        raise SystemExit(__doc__)
