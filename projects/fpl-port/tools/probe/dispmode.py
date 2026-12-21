"""Pick display mode 2 for the 3840x2160 take at record start (RAM only).
install | on | off | level 0|1|2 | log | remove | show | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 dispmode.py install
    ... on              (level 1), then record, `log`, stop, `off` / `remove`

Static (fp L 3.02, 2026-12-21).  MovSigProcess's display set-up 0xC0429B28 (live-view start, record start /
stop; 0xC0428CD0 refreshes the frame planner 0xC0437200 just before it) runs, in this order:
  0xC01CDEB0(path 0, params) copies the params into the image-path slot 0xC31DD978 (+0x88 kind = profile
    +0xA4, +0x14 flag = profile +0xB0) and at 0xC01CE894 calls 0xC01D4568(kind, flag, path), a pure
    function that only stores *0xC31DD8F0[path]: 0x1A -> 3; 0x18 -> flag ? 2 : 1; 0x29 -> flag ? 2 : 4;
    else 0 (the take: kind 0x2A -> 0);
  planes: planner slot 0 -> layer 0 (dobj 0xC31DF1E8 +0x324.. = the encoder's frames in a take), ...;
  0xC01CEBA8 (via 0xC01CEB90, ARM call 0xC0429F6C) carves the display memory: ONLY for slot kind 0x18 /
    0x29 does it build the display ring dobj +0x6A8 w / +0x6AC h (= layer 0's) / +0x6B0 count (4 in modes
    1 / 4, else 6) / +0x6B4.. buffers (w*h*2 B each) / +0x6CC a w*h*4 B work buffer -- unbounded, no check.
What a mode != 0 does elsewhere: the pipeline job 0xC01C8238 (0xC01C83F2) sends the ISP write channel's
output (+0x104 buffers / +0x10C count) to that ring instead of the default (layer 0 / the encoder's frames,
0xC01C70F8); the frame handler posts to the display task (mode 2: every other frame); the display task
0xC01C2680 converts ring[i] / ring[i-1] (+ the +0x6CC buffer) with 0xC01A5B88 INTO layer 0 buffer k.
So for a kind-0x2A take a forced mode 2 sends the ISP's frames into a ring that was never built for it
(stale fields from the last 0x18 / 0x29 set-up, its memory re-carved) and lets the display task write
into the encoder's buffers -- the live write froze the camera, and this is expected to as well.

Hook: the `bl 0xC01D4568` at 0xC01CE894 (Thumb, word-aligned) -> a stub that logs each call and, when
the gate holds -- level != 0, kind 0x2A, path 0, planner slot 0 (0xC375E208 + 0x18: +4 w, +8 h) 3840x2160
and planner slot 1 640 or 1280 wide (the FHD key's preview; stock UHD's is 1920, never touched) --
calls 0xC01D4568 with (0x18, 1): mode 2 through the firmware's own function.  Level 2 also writes the slot
itself (+0x88 = 0x18, +0x14 = 1) so the allocator builds the 3840x2160 ring (~133 MB more carved, no bound)
and 0xC01C70F8 picks it: far more invasive, try only after level 1 is understood.  r0 / r1 are restored
after the call, lr is the caller's return
address again, r3 / ip are left as the callee leaves them.

Log (`log`): level, calls, gate hits, last kind / flag / path, planner slot 0 w / h, slot 1 w, the mode
stored.  Watch with dispcount.py rates: the post (6) ~30/s, conversions 9 and 10 equal to it, 10's r0
(k) advancing.  A hard freeze = battery pull (RAM only: gone after the restart).
"""
import json, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'dispmode.json')
IMAGE = os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'MAIN_c0000000.bin')
BASE = 0xC0000000

SITE = 0xC01CE894                       # bl 0xC01D4568 in the image-path set-up 0xC01CDEB0
SETMODE = 0xC01D4568                    # (kind, flag, path) -> *0xC31DD8F0[path]
MODES = 0xC31DD8F0
SLOT0 = 0xC31DD978                      # image-path slot 0 (0x1B0 per path): +0x88 kind, +0x14 flag
PLANNER = 0xC375E208                    # frame planner; slot i at +0x18 + 0x34 i: {base, w, h, ...}
P0W = PLANNER + 0x18 + 4                # slot 0 w (h at +4), slot 1 w at +0x34
NDATA = 10                              # level, calls, hits, kind, flag, path, w0, h0, w1, mode
LABELS = ('level', 'calls', 'gate hits', 'last kind', 'last flag', 'last path', 'slot0 w', 'slot0 h',
          'slot1 w', 'mode stored')


def t32(op, src, dst):
    """Thumb-2 BL / B.W from src to dst as the u32 a word read gives (hw1 low)."""
    off = dst - (src + 4)
    assert off % 2 == 0 and -(1 << 24) <= off < (1 << 24), hex(off)
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = (1 - i1) ^ s, (1 - i2) ^ s
    h1 = 0xF000 | (s << 10) | ((off >> 12) & 0x3FF)
    h2 = (0xD000 if op == 'bl' else 0x9000) | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF)
    return h1 | (h2 << 16)


def image():
    return open(IMAGE, 'rb').read()


def hw32(img, a):
    return struct.unpack_from('<I', img, a - BASE)[0]


def src(data):
    lo = lambda v: v & 0xFFFF
    hi = lambda v: v >> 16
    return f"""
        push {{r4, r5, r6, lr}}
        movw r4, #{lo(data)}
        movt r4, #{hi(data)}
        mov r5, r0
        mov r6, r1
        ldr r3, [r4, #4]
        add.w r3, r3, #1
        str r3, [r4, #4]
        str r0, [r4, #12]
        str r1, [r4, #16]
        str r2, [r4, #20]
        movw r3, #{lo(P0W)}
        movt r3, #{hi(P0W)}
        ldr.w ip, [r3]
        str.w ip, [r4, #24]
        ldr.w ip, [r3, #4]
        str.w ip, [r4, #28]
        ldr.w ip, [r3, #0x34]
        str.w ip, [r4, #32]
        ldr r3, [r4]
        cbz r3, call
        cmp r0, #0x2a
        beq kindok
        cmp r0, #0
        bne call
    kindok:
        cmp r2, #0
        bne call
        ldr.w ip, [r4, #24]
        movw r3, #3840
        cmp ip, r3
        bne call
        ldr.w ip, [r4, #28]
        movw r3, #2160
        cmp ip, r3
        bne call
        ldr.w ip, [r4, #32]
        cmp.w ip, #640
        beq hit
        cmp.w ip, #1280
        bne call
    hit:
        ldr r3, [r4, #8]
        add.w r3, r3, #1
        str r3, [r4, #8]
        movs r0, #0x18
        movs r1, #1
        ldr r3, [r4]
        cmp r3, #2
        bne call
        movw r3, #{lo(SLOT0)}
        movt r3, #{hi(SLOT0)}
        str.w r0, [r3, #0x88]
        str r1, [r3, #0x14]
    call:
        bl #{SETMODE:#x}
        movw r3, #{lo(MODES)}
        movt r3, #{hi(MODES)}
        ldr.w r3, [r3, r2, lsl #2]
        str r3, [r4, #36]
        movw r3, #{lo(MODES)}
        movt r3, #{hi(MODES)}
        mov r0, r5
        mov r1, r6
        ldr.w lr, [sp, #12]
        pop {{r4, r5, r6, pc}}
    """


def asm(text, at):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_THUMB).asm(text, at)
    b = bytes(enc)
    b += b'\x00\xbf' * ((-len(b) % 4) // 2)            # nop to a word
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


def build(base, level=0):
    """(code + data words, data address).  The bl to 0xC01D4568 is checked against t32."""
    assert base % 4 == 0
    n = len(asm(src(base + 0x1000), base))
    data = base + 4 * n
    code = asm(src(data), base)
    assert len(code) == n
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    blob = struct.pack(f'<{n}I', *code)
    bls = [i for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(blob, base) if i.mnemonic == 'bl']
    assert len(bls) == 1 and int(bls[0].op_str.lstrip('#'), 16) == SETMODE, bls
    assert bls[0].bytes == struct.pack('<I', t32('bl', bls[0].address, SETMODE)), 'bl encoding'
    return code + [level] + [0] * (NDATA - 1), data


def size():
    return 4 * len(build(0xC0700000)[0])


def cam():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import putfile as P, cave
    from recdiag import rd, setw, flush
    return P, cave, rd, setw, flush


def install():
    P, cave, rd, setw, flush = cam()
    if os.path.exists(STATE):
        raise SystemExit('dispmode.json exists: remove first')
    img = image()
    stock = t32('bl', SITE, SETMODE)
    if hw32(img, SITE) != stock:
        raise SystemExit(f'image {SITE:#x}: {hw32(img, SITE):#010x} is not bl {SETMODE:#x}')
    cur = rd(SITE)[0]
    if cur != stock:
        raise SystemExit(f'{SITE:#x} holds {cur:#010x}, not the stock bl {stock:#010x} (hooked by someone else?)')
    base = cave.claim('dispmode', size())
    words, data = build(base, 0)
    for i, x in enumerate(words):
        setw(base + 4 * i, x)
    flush()
    setw(SITE, t32('bl', SITE, base))
    flush()
    json.dump({'base': base, 'data': data}, open(STATE, 'w'))
    print(f'installed (OFF): stub {base:#x} ({len(words)} words), data {data:#x}; `on` before the take')


def level(n):
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    setw(st['data'], n)
    flush()
    print('level', n)


def log():
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    v = rd(st['data'], NDATA)
    for k, x in zip(LABELS, v):
        print(f'  {k:12s} {x:#x} ({x})')
    print(f'  live mode path0 {rd(MODES)[0]}, slot0 kind {rd(SLOT0 + 0x88)[0]:#x} flag {rd(SLOT0 + 0x14)[0]}')


def remove():
    P, cave, rd, setw, flush = cam()
    setw(SITE, t32('bl', SITE, SETMODE))
    flush()
    if os.path.exists(STATE):
        os.remove(STATE)
    print('restored', hex(rd(SITE)[0]))


def show():
    P, cave, rd, setw, flush = cam()
    cur = rd(SITE)[0]
    print(f'{SITE:#x}: {cur:#010x} ({"stock" if cur == t32("bl", SITE, SETMODE) else "patched"})')


def selftest():
    """Run the caller's arg set-up 0xC01CE874..0xC01CE898 (slot from r6 + 0x1B0 * r4) under unicorn,
    hooked and stock, for gated and ungated cases: the mode stored, the slot words, the log, and r0-r12,
    sp, lr, pc, the stack above sp and (ungated) the flags against the stock run."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_CPSR
    img = image()
    assert hw32(img, SITE) == t32('bl', SITE, SETMODE)
    base = 0xC072E400
    regs = [UC_ARM_REG_R0 + i for i in range(13)]
    STACK = 0xD0000000
    START, STOP = 0xC01CE874, 0xC01CE898

    def run(hooked, lvl, kind, flag, path, w0, h0, w1):
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(BASE, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(BASE, img)
        mu.mem_map(0xC3100000, 0x00800000)            # RAM: modes, slots, planner
        mu.mem_map(STACK - 0x10000, 0x20000)
        mu.mem_write(STACK, bytes(range(64)))
        if hooked:
            words, data = build(base, lvl)
            mu.mem_write(base, struct.pack(f'<{len(words)}I', *words))
            mu.mem_write(SITE, struct.pack('<I', t32('bl', SITE, base)))
        mu.mem_write(MODES, struct.pack('<2I', 0x77, 0x77))
        slot = SLOT0 + 0x1B0 * path
        mu.mem_write(slot + 0x88, struct.pack('<I', kind))
        mu.mem_write(slot + 0x14, struct.pack('<I', flag))
        mu.mem_write(P0W, struct.pack('<2I', w0, h0))
        mu.mem_write(P0W + 0x34, struct.pack('<I', w1))
        for i, r in enumerate(regs):
            mu.reg_write(r, 0x11110000 + i)
        mu.reg_write(UC_ARM_REG_R0 + 4, path)
        mu.reg_write(UC_ARM_REG_R0 + 6, SLOT0)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, 0xC0001235)
        mu.reg_write(UC_ARM_REG_CPSR, (mu.reg_read(UC_ARM_REG_CPSR) & 0x0FFFFFFF) | 0xA0000000)
        mu.emu_start(START | 1, STOP, count=200)
        out = [mu.reg_read(r) for r in regs] + [mu.reg_read(UC_ARM_REG_SP), mu.reg_read(UC_ARM_REG_LR),
                                                mu.reg_read(UC_ARM_REG_PC)]
        nzcv = mu.reg_read(UC_ARM_REG_CPSR) >> 28
        mode = struct.unpack('<I', mu.mem_read(MODES + 4 * path, 4))[0]
        other = struct.unpack('<I', mu.mem_read(MODES + 4 * (1 - path), 4))[0]
        sk, sf = struct.unpack('<I', mu.mem_read(slot + 0x88, 4))[0], struct.unpack('<I', mu.mem_read(slot + 0x14, 4))[0]
        stack = bytes(mu.mem_read(STACK, 64))
        lg = struct.unpack(f'<{NDATA}I', mu.mem_read(data, 4 * NDATA)) if hooked else None
        return out, nzcv, mode, other, (sk, sf), stack, lg

    # (name, level, kind, flag, path, w0, h0, w1, expect mode, expect hit)
    cases = (
        ('gate, FHD preview 640',  1, 0x2A, 0, 0, 3840, 2160, 640,  2, 1),
        ('gate, r40 preview 1280', 1, 0x2A, 0, 0, 3840, 2160, 1280, 2, 1),
        ('gate, level 2 (slot)',   2, 0x2A, 0, 0, 3840, 2160, 640,  2, 1),
        ('OFF',                    0, 0x2A, 0, 0, 3840, 2160, 640,  0, 0),
        ('FHD take 1920x1080',     1, 0x2A, 0, 0, 1920, 1080, 640,  0, 0),
        ('stock UHD (slot1 1920)', 1, 0x2A, 0, 0, 3840, 2160, 1920, 0, 0),
        ('gate, kind 0 (UHDC MOV profile +0xA4 0)', 1, 0, 0, 0, 3840, 2160, 640, 2, 1),
        ('UHD w, other h',         1, 0x2A, 0, 0, 3840, 2560, 640,  0, 0),
        ('path 1',                 1, 0x2A, 0, 1, 3840, 2160, 640,  0, 0),
        ('kind 0x18 flag 0',       1, 0x18, 0, 0, 3840, 2160, 640,  1, 0),
        ('kind 0x18 flag 1',       1, 0x18, 1, 0, 3840, 2160, 640,  2, 0),
        ('kind 0x29 flag 0',       1, 0x29, 0, 0, 3840, 2160, 640,  4, 0),
        ('kind 0x1A',              1, 0x1A, 0, 0, 3840, 2160, 640,  3, 0),
        ('kind 0x19 (live view)',  1, 0x19, 0, 0, 1620, 911,  640,  0, 0),
    )
    ok = True
    for name, lvl, kind, flag, path, w0, h0, w1, em, eh in cases:
        a, fa, ma, oa, sa, ka, _ = run(False, lvl, kind, flag, path, w0, h0, w1)
        b, fb, mb, ob, sb, kb, lg = run(True, lvl, kind, flag, path, w0, h0, w1)
        exp_slot = (0x18, 1) if (eh and lvl == 2) else (kind, flag)
        good = (mb == em and ob == 0x77 and sb == exp_slot and kb == ka
                and lg[1] == 1 and lg[2] == eh and lg[3:9] == (kind, flag, path, w0, h0, w1) and lg[9] == em)
        if eh:      # the callee leaves ip = the mode it stored; its flags come from comparing 0x18 (dead
            good &= a[:12] == b[:12] and a[13:] == b[13:] and b[12] == 2   # at the caller: next is a bl)
        else:
            good &= a == b and fa == fb and ma == mb
        ok &= good
        print(f'{"ok  " if good else "FAIL"} {name:24s} mode {ma} -> {mb}  slot {sb[0]:#x}/{sb[1]}  '
              f'hits {lg[2]}  log {[hex(x) for x in lg[3:]]}')
        if not good:
            print('   stock ', [hex(x) for x in a], fa)
            print('   hooked', [hex(x) for x in b], fb)
    print('all ok' if ok else 'FAILED', f'(stub {size()} bytes)')
    return ok


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'install':
        install()
    elif cmd in ('on', 'off'):
        level(1 if cmd == 'on' else 0)
    elif cmd == 'level':
        level(int(sys.argv[2]))
    elif cmd in ('log', 'remove', 'show'):
        {'log': log, 'remove': remove, 'show': show}[cmd]()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
