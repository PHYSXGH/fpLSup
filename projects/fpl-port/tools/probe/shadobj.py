"""Log (and optionally correct) the colour-shading object's centre base (RAM only).
install [FIX] | y FIX | log | remove | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 shadobj.py install

MOV_CUSTOM_RES.md ("the shading centre", 2026-12-09): SHADING2's per-plane first word is the
colour-shading centre, (x, y) in 2-pixel units, 13 bits each, written by 0xC011CC88 as
([obj+0x10] + dx) / 2, ([obj+0x14] + dy) / 2 -- dx, dy ~ 0 (optical centre = sensor centre).
Stock UHD: (964, 543) = the 3856x2172 frame's centre; the 3:2 take: (964, 0x1345) -- y = -3259
as 13-bit signed, the centre ~6500 rows above the picture, and the band is where the distance
from it overflows. 0xC011CC88's only route is the wrapper 0xC011C498(obj) (+ 0xC011C4B0,
0xC011D0E0), called by `blx` at 0xC02BE0C0 (in 0xC02BE0A8, ARM, obj in r0).

Camera, 2026-12-09 (log): live view obj {1928, 1082, 0, 96, 963, 542, ..} (+0 / +4 the frame,
+0x10 / +0x14 its centre); the 3:2 take's recording obj {3856, 2570, 2, 2, 1928, 0xFF98A68A ..}:
width, height and centre x right, centre y garbage (-6,773,110).

This sends that `blx` to a stub that logs obj and its first 12 words into a ring (`log`), and --
when FIX (`y`, 0 = log only, else on) is set -- puts height / 2 in obj+0x14 when the centre y there
is outside 0..height (stock and live view always pass it untouched), then tail-calls the wrapper.
Only RAM; a battery pull clears it.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'shadobj.json')
SITE = 0xC02BE0C0                        # blx #0xC011C498 in 0xC02BE0A8
SITE_STOCK = 0xFAF978F4
WRAPPER = 0xC011C498                     # Thumb
RING = 8
WORDS = 12                               # obj+0x00 .. +0x2C
REC = 1 + WORDS                          # {obj, 12 words}


def asm(src, base):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)
    b = bytes(enc)
    assert len(b) % 4 == 0
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


def stub(base, y=0):
    """code, then data: +0 FIX (0 = log only), +4 count, +8 RING x REC words"""
    def src(data):
        copy = '\n'.join(f'ldr r5, [r0, #{4 * k}]\nstr r5, [r3, #{4 + 4 * k}]' for k in range(WORDS))
        return f"""
        push {{r0, r1, r2, r3, r4, r5, ip, lr}}
        ldr r4, ={data}
        ldr r2, [r4, #4]
        and r3, r2, #{RING - 1}
        mov r5, #{4 * REC}
        mul r3, r3, r5
        add r3, r3, r4
        add r3, r3, #8
        add r2, r2, #1
        str r2, [r4, #4]
        str r0, [r3]
        cmp r0, #0
        beq done
        {copy}
        ldr r2, [r4]
        cmp r2, #0
        beq done
        ldr r2, [r0, #4]
        ldr r1, [r0, #0x14]
        cmp r1, #0
        blt fix
        cmp r1, r2
        ble done
    fix:
        lsr r2, r2, #1
        str r2, [r0, #0x14]
    done:
        pop {{r0, r1, r2, r3, r4, r5, ip, lr}}
        ldr ip, ={WRAPPER | 1}
        bx ip
        .ltorg
        """
    n = len(asm(src(0xC0700000), base))
    code = asm(src(base + 4 * n), base)
    assert len(code) == n
    return code + [y, 0] + [0] * (RING * REC)


def data_at():
    base = json.load(open(STATE))['stub']
    return base + 4 * (len(stub(base)) - 2 - RING * REC)


def bl_word(target):
    w = asm(f'bl #{target:#x}', SITE)
    assert len(w) == 1
    return w[0]


def main():
    cmd = sys.argv[1]
    cur = rd(SITE)[0]
    if cmd == 'show':
        print(f'{SITE:#x}: {cur:#010x} ({"stock" if cur == SITE_STOCK else "patched"})')
        return
    if cmd == 'remove':
        setw(SITE, SITE_STOCK)
        flush()
        print('restored', hex(rd(SITE)[0]))
        return
    if cmd == 'y':
        d = data_at()
        setw(d, int(sys.argv[2]))
        flush()
        print('Y', rd(d)[0])
        return
    if cmd == 'log':
        d = data_at()
        y, n = rd(d, 2)
        ring = rd(d + 8, RING * REC)
        print(f'Y {y}, {n} calls; newest last (obj, +0x00..+0x2C):')
        for i in range(max(0, n - RING), n):
            r = ring[REC * (i % RING):REC * (i % RING) + REC]
            print(f'  #{i:5d} obj {r[0]:#x}:', [hex(x) if x > 0xFFFF else x for x in r[1:]])
        return
    if cur != SITE_STOCK:
        raise SystemExit(f'site not stock: {cur:#x} (remove first)')
    y = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    n = len(stub(0xC0700000))
    base = cave.claim(f'shadobj_{n}', 4 * n)
    assert base % 4 == 0
    for i, x in enumerate(stub(base, y)):
        setw(base + 4 * i, x)
    flush()
    setw(SITE, bl_word(base))
    flush()
    json.dump({'stub': base}, open(STATE, 'w'))
    print(f'installed: stub {base:#x} ({n} words), Y {y}; site {rd(SITE)[0]:#x}')


if __name__ == '__main__':
    main()
