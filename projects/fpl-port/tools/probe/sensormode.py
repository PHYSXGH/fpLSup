"""Which sensor mode the camera sets, and how many sensor frames a second arrive (RAM only):
    ... sensormode.py install | read [SECS] | remove | selftest

0xC0310E98 (ARM, the sensor mode request; r1 = mode at record start, RESCUSTOM_PORT.md) -> ring of 32
{r0, r1, r2, r3, lr, frames so far}; 0xC0121D18 (Thumb, sensor sync interrupt 0x79) -> frame count.
"""
import json, os, struct, sys, time
import vddcount as V

MODE, SYNC, N = 0xC0310E98, 0xC0121D18, 32
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sensormode.json')
A, B = 0x60, 0x40                      # code bytes: mode stub, sync stub
SIZE = A + B + 8 + 24 * N


def code(base, img):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM, KS_MODE_THUMB
    d = base + A + B                   # {frames, calls, ring}
    a = bytes(Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(f"""
        push {{r4, r5, r6, r7}}
        movw r4, #{d & 0xFFFF}
        movt r4, #{d >> 16}
        ldr r5, [r4, #4]
        and r6, r5, #{N - 1}
        add r5, r5, #1
        str r5, [r4, #4]
        add r6, r6, r6, lsl #1
        add r6, r4, r6, lsl #3
        ldr r7, [r4]
        str r0, [r6, #8]
        str r1, [r6, #12]
        str r2, [r6, #16]
        str r3, [r6, #20]
        str lr, [r6, #24]
        str r7, [r6, #28]
        pop {{r4, r5, r6, r7}}
        .word {struct.unpack_from('<I', img, MODE - V.BASE)[0]}
        ldr pc, [pc, #-4]
        .word {MODE + 4}
    """, base)[0])
    assert len(a) <= A, len(a)
    t = base + A
    b = bytes(Ks(KS_ARCH_ARM, KS_MODE_THUMB).asm(f"""
        push {{r0, r1}}
        movw r0, #{d & 0xFFFF}
        movt r0, #{d >> 16}
        ldr r1, [r0]
        adds r1, #1
        str r1, [r0]
        pop {{r0, r1}}
    """, t)[0])
    if len(b) % 4:
        b += b'\x00\xbf'
    b += img[SYNC - V.BASE:SYNC - V.BASE + 4]
    w = V.t32('b', t + len(b), SYNC + 4)
    b += struct.pack('<HH', w & 0xFFFF, w >> 16)
    assert len(b) <= B, len(b)
    return a.ljust(A, b'\0') + b.ljust(B, b'\0')


def patches(base):
    return ((MODE, 0xEA000000 | (base - MODE - 8 >> 2 & 0xFFFFFF)), (SYNC, V.t32('b', SYNC, base + A)))


def install():
    P, cave, rd, setw, flush = V.cam()
    if os.path.exists(STATE):
        raise SystemExit('sensormode.json exists: remove first')
    img = V.image()
    w0 = {s: struct.unpack_from('<I', img, s - V.BASE)[0] for s in (MODE, SYNC)}
    for s in w0:
        if rd(s)[0] != w0[s]:
            raise SystemExit(f'{s:#x} holds {rd(s)[0]:#x}, not stock')
    base = cave.claim('sensormode', SIZE)
    blob = code(base, img) + bytes(SIZE - A - B)
    for i, x in enumerate(struct.unpack(f'<{SIZE // 4}I', blob)):
        setw(base + 4 * i, x)
    flush()
    assert struct.pack(f'<{(A + B) // 4}I', *rd(base, (A + B) // 4)) == blob[:A + B], 'cave readback'
    json.dump({'base': base, 'w0': [[s, w0[s]] for s in w0]}, open(STATE, 'w'))
    for s, p in patches(base):
        setw(s, p)
    flush()
    print(f'installed, cave {base:#x}')


def read(secs):
    P, cave, rd, setw, flush = V.cam()
    d = json.load(open(STATE))['base'] + A + B

    def frames():
        a = time.time()
        n = rd(d)[0]
        return n, (a + time.time()) / 2
    n0, t0 = frames()
    time.sleep(secs)
    n1, t1 = frames()
    print(f'{(n1 - n0) / (t1 - t0):.2f} sensor frames/s over {t1 - t0:.1f} s (frame {n1})')
    calls = rd(d + 4)[0]
    r = rd(d + 8, 6 * N)
    for k in range(max(0, calls - N), calls):
        x = r[6 * (k % N):6 * (k % N) + 6]
        print(f'  #{k} at frame {x[5]}: r0 {x[0]:#x} mode {x[1]} r2 {x[2]:#x} r3 {x[3]:#x} from {x[4]:#x}')


def remove():
    P, cave, rd, setw, flush = V.cam()
    for s, w in json.load(open(STATE))['w0']:
        setw(s, w)
    flush()
    os.remove(STATE)
    print('restored')


def selftest():
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR
    img, base = V.image(), 0xC072E000

    def run(hook, site, thumb, count_to):
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(V.BASE, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(V.BASE, img)
        mu.mem_map(0xD0000000, 0x10000)
        mu.mem_write(base, code(base, img) + struct.pack('<II', 7, 33) + bytes(24 * N))
        if hook:
            for s, p in patches(base):
                mu.mem_write(s, struct.pack('<I', p))
        for i in range(13):
            mu.reg_write(UC_ARM_REG_R0 + i, 0x1100 + i)
        mu.reg_write(UC_ARM_REG_SP, 0xD0008000)
        mu.reg_write(UC_ARM_REG_LR, 0xC0001234)
        mu.emu_start(site | thumb, site + 4, count=60)
        sp = mu.reg_read(UC_ARM_REG_SP)
        return ([mu.reg_read(UC_ARM_REG_R0 + i) for i in range(13)], sp, mu.reg_read(UC_ARM_REG_LR),
                bytes(mu.mem_read(sp, 0xD0008000 - sp))), struct.unpack('<14I', mu.mem_read(base + A + B, 56))
    for site, th in ((MODE, 0), (SYNC, 1)):
        a, _ = run(False, site, th, 1)
        b, d = run(True, site, th, 1)
        assert a == b, (hex(site), a, b)
        if th:
            assert d[:2] == (8, 33), d
        else:
            assert d[:2] == (7, 34) and d[8:14] == (0x1100, 0x1101, 0x1102, 0x1103, 0xC0001234, 7), d
    print('ok')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'read':
        read(float(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif cmd in ('install', 'remove', 'selftest'):
        {'install': install, 'remove': remove, 'selftest': selftest}[cmd]()
    else:
        raise SystemExit(__doc__)
