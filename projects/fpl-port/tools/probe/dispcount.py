"""Count the calls along the live view's per-frame display chain (RAM only).
install | rates [SECS] | remove | show | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell:.:.. python3 dispcount.py install
    ... rates          (live view / take running; ~2 s)
    ... remove

Static (fp L 3.02, 2026-12-18).  The LCD does not scan out display layer 0 (dobj 0xC31DF1E8 + 0x6EC
path +0x320..) itself: a display task converts one of layer 0's buffers into the screen's buffers
per message.

  LV path task (0xC01C0038 = A; 0xC01C1250 = C; a third loop around 0xC01C0A9E = B), per frame:
    job fetch 0xC01C3968 (A, B) -> waits on event flag *0xC2F234D8 (0x10010 / 0x10040) ->
    frame handler 0xC01C05B8 (A, bl at 0xC01C0580) / 0xC01C1920 (C, bl at 0xC01C18D8); flag 0x40 or
    E_TMOUT -> abort 0xC01C0880 (A) / 0xC01C1E00 (C) instead.
  The frame handler, by display mode *0xC31DD8F0[path] (0xC01D45D8; set by 0xC01D4568 from the image
    path's kind +0x88 / flag +0x14: kind 0x18 -> 1 or 2, 0x29 -> 4 or 2, 0x1A -> 3, else 0):
    mode 1/2/4 (A; C also 3) -> 0xC01C3708(path, ctx): posts to mailbox *0xC2F23584 (path 0) /
    *0xC2F2358C (path 1).  Mode 2 posts every other frame (counter 0xC31DBF4C +0x14 / +0x20);
    mode 0 (A) never posts.
  Display task 0xC01C2680 (path 0): 0xC01C3AC8 receives -> index k = 0xC01D4038() (the ISP write
    channel's current buffer, hardware 0x30192020 via 0xC017EAA8; struct 0xC30254B4) or
    *0xC31DD8F8 + 1, wrapped by layer 0's count (0xC01D2B08) -> src = 0xC01D2AD0(path, k) (layer 0
    buffer k, bl at 0xC01C2860) -> conversion job 0xC01A5B88 (takes semaphore *0xC2F234AC, waits
    forever) -> 0xC01D45F0(k) stores the shown index -> 0xC017EF20 releases it -> next message.

Sites (Thumb; all word-aligned): E = the function's first word (push.w, pc-independent, checked
against the image) goes to a stub that counts, replays it and goes on at +4; S = a `bl` goes to a
stub that counts and tail-jumps to the target (lr already the caller's).  Each stub keeps
{count, last r0, last r1}; r2 / r3 pushed and popped, flags untouched (add.w, no s).

Expected (stock FHD 59.94, the screen moving): 1, 2 at ~60/s (A) or 4 at ~60/s (C); 3, 5 at 0;
6 at 30..60/s (mode 2 halves it); 8, 9, 10 equal to 6; 10's r0 (the index) changing.  A frozen
take: the first site that drops to 0 is where the chain stops -- 1/2 (the LV path task no longer
gets frames), 6 (mode 0 / a skip), 8 (the display task does not wake), 9 without 10 (stuck in the
conversion job: hardware never done on a 3840x2160 source), 10 with a constant r0 (index never
advances: the channel 0xC01D4038 reads is not the one writing).  3 / 5 non-zero: frames time out.
"""
import json, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'dispcount.json')
IMAGE = os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'MAIN_c0000000.bin')
BASE = 0xC0000000

# (kind, site, target or None, label).  E: function entry; S: bl site -> target.
SITES = (
    ('E', 0xC01C3968, None,       '1 LV task A/B: frame job fetched'),
    ('S', 0xC01C0580, 0xC01C05B8, '2 LV task A: frame handler'),
    ('E', 0xC01C0880, None,       '3 LV task A: abort / timeout'),
    ('S', 0xC01C18D8, 0xC01C1920, '4 LV task C: frame handler'),
    ('E', 0xC01C1E00, None,       '5 LV task C: abort / timeout'),
    ('E', 0xC01C3708, None,       '6 post to display task (all)'),
    ('S', 0xC01C1D74, 0xC01C3708, '7 post to display task (C)'),
    ('S', 0xC01C2860, 0xC01D2AD0, '8 display task: layer-0 buf lookup (r1 = k)'),
    ('E', 0xC01A5B88, None,       '9 conversion job entered'),
    ('E', 0xC01D45F0, None,       '10 conversion done (r0 = k shown)'),
)
STUB = 32                              # bytes per stub
# words read with every `rates` (label, address)
WATCH = (
    ('mode path0 *0xC31DD8F0', 0xC31DD8F0), ('mode path1', 0xC31DD8F4),
    ('last k *0xC31DD8F8', 0xC31DD8F8), ('alt-index flag *0xC31DD914', 0xC31DD914),
    ('decim A 0xC31DBF60', 0xC31DBF60), ('decim C 0xC31DBF6C', 0xC31DBF6C),
    ('layer0 w', 0xC31DF1E8 + 0x324), ('layer0 h', 0xC31DF1E8 + 0x328),
    ('layer0 count', 0xC31DF1E8 + 0x33C), ('layer0 buf0', 0xC31DF1E8 + 0x340),
    ('chan0 +8 0xC30254BC', 0xC30254BC), ('chan1 +0x88 0xC302553C', 0xC302553C),
)


def image():
    return open(IMAGE, 'rb').read()


def hw32(img, a):
    return struct.unpack_from('<I', img, a - BASE)[0]


def t32(op, src, dst):
    """Thumb-2 BL (op 'bl') / B.W (op 'b') from src to dst, as the u32 a word read gives (hw1 low)."""
    off = dst - (src + 4)
    assert off % 2 == 0 and -(1 << 24) <= off < (1 << 24), hex(off)
    s = (off >> 24) & 1
    i1, i2 = (off >> 23) & 1, (off >> 22) & 1
    j1, j2 = (1 - i1) ^ s, (1 - i2) ^ s
    h1 = 0xF000 | (s << 10) | ((off >> 12) & 0x3FF)
    h2 = (0xD000 if op == 'bl' else 0x9000) | (j1 << 13) | (j2 << 11) | ((off >> 1) & 0x7FF)
    return h1 | (h2 << 16)


def stub(at, kind, site, target, w0, cnt):
    """32 bytes of Thumb: push {r2,r3}; ldr r2,=cnt; ldr r3,[r2]; add.w r3,r3,#1; str r3,[r2];
    str r0,[r2,#4]; str r1,[r2,#8]; pop {r2,r3}; <w0 | nop.w>; b.w <target | site+4>; .align; cnt"""
    assert at % 4 == 0
    h = [0xB40C,                       # push {r2, r3}
         0x4A06,                       # ldr r2, [pc, #24]   (pc = at + 4 -> at + 28)
         0x6813,                       # ldr r3, [r2]
         0xF103, 0x0301,               # add.w r3, r3, #1
         0x6013,                       # str r3, [r2]
         0x6050,                       # str r0, [r2, #4]
         0x6091,                       # str r1, [r2, #8]
         0xBC0C]                       # pop {r2, r3}
    rep = w0 if kind == 'E' else 0x8000F3AF          # the replaced word / nop.w
    h += [rep & 0xFFFF, rep >> 16]
    dst = site + 4 if kind == 'E' else target
    b = t32('b', at + 2 * len(h), dst)
    h += [b & 0xFFFF, b >> 16, 0xBF00]  # b.w; nop (pad to the literal)
    assert len(h) == 14
    words = [h[i] | (h[i + 1] << 16) for i in range(0, 14, 2)]
    return words + [cnt]


def check_entry_word(w0):
    """push.w {.., lr} (0xE92D xxxx) only: pc-independent and 32-bit."""
    return (w0 & 0xFFFF) == 0xE92D and (w0 >> 16) & 0xA000 == 0


def layout(base, img):
    """[(site, stock word, patch word, stub words, counter addr, label)]"""
    n = len(SITES)
    data = base + STUB * n
    out = []
    for i, (kind, site, target, label) in enumerate(SITES):
        assert site % 4 == 0, hex(site)
        w0 = hw32(img, site)
        if kind == 'E':
            if not check_entry_word(w0):
                raise SystemExit(f'{site:#x}: {w0:#010x} is not a push.w')
        elif w0 != t32('bl', site, target):
            raise SystemExit(f'{site:#x}: {w0:#010x} is not bl {target:#x}')
        at = base + STUB * i
        cnt = data + 12 * i
        out.append((site, w0, t32('bl' if kind == 'S' else 'b', site, at),
                    stub(at, kind, site, target, w0, cnt), cnt, label))
    return out, data


def size():
    return STUB * len(SITES) + 12 * len(SITES)


def cam():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import putfile as P, cave
    from recdiag import rd, setw, flush
    return P, cave, rd, setw, flush


def install():
    P, cave, rd, setw, flush = cam()
    if os.path.exists(STATE):
        raise SystemExit('dispcount.json exists: remove first')
    base = cave.claim('dispcount', size())
    img = image()
    lay, data = layout(base, img)
    live = {}
    for site, w0, _, _, _, label in lay:
        cur = rd(site)[0]
        live[site] = cur == w0
        if cur != w0:
            print(f'  skip {site:#x} ({label}): holds {cur:#010x}, image {w0:#010x} (hooked by someone else)')
    for i in range(3 * len(SITES)):
        setw(data + 4 * i, 0)
    for k, (site, _, _, words, _, _) in enumerate(lay):
        for j, x in enumerate(words):
            setw(base + STUB * k + 4 * j, x)
    flush()
    done = []
    for site, w0, patch, _, _, label in lay:
        if live[site]:
            setw(site, patch)
            done.append([site, w0])
    flush()
    json.dump({'base': base, 'data': data, 'patched': done}, open(STATE, 'w'))
    print(f'installed {len(done)}/{len(SITES)} sites, stubs {base:#x}, counters {data:#x}')


def snap(rd, data):
    return rd(data, 3 * len(SITES))


def rates(secs=2.0):
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    patched = {s for s, _ in st['patched']}
    a = snap(rd, st['data'])
    t0 = time.time()
    time.sleep(secs)
    b = snap(rd, st['data'])
    dt = time.time() - t0
    for i, (kind, site, _, label) in enumerate(SITES):
        c0, c1 = a[3 * i], b[3 * i]
        r0, r1 = b[3 * i + 1], b[3 * i + 2]
        tag = '' if site in patched else '  (not installed)'
        print(f'{label:46s} {(c1 - c0) / dt:7.1f}/s  total {c1:8d}  r0 {r0:#x} r1 {r1:#x}{tag}')
    for label, addr in WATCH:
        print(f'  {label:28s} {rd(addr)[0]:#x}')


def remove():
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    for site, w0 in st['patched']:
        setw(site, w0)
    flush()
    os.remove(STATE)
    print(f'restored {len(st["patched"])} sites')


def show():
    P, cave, rd, setw, flush = cam()
    img = image()
    for kind, site, target, label in SITES:
        cur, w0 = rd(site)[0], hw32(img, site)
        print(f'{site:#x} {cur:#010x} {"stock" if cur == w0 else "PATCHED"}  {label}')


def selftest():
    """Run every hooked site under unicorn against the image: the counter goes up by one, r0 / r1 are
    recorded, and registers, flags, sp, lr and the stack match the unhooked run."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
                                   UC_ARM_REG_CPSR)
    img = image()
    base = 0xC072E400                  # a stand-in cave address (the real one is cave.claim's)
    lay, data = layout(base, img)
    regs = [UC_ARM_REG_R0 + i for i in range(13)]
    STACK = 0xD0000000

    def run(patched, k):
        kind, site, target, _ = SITES[k]
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(BASE, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(BASE, img)
        mu.mem_map(STACK - 0x10000, 0x20000)
        if patched:
            for j, (s, w0, patch, words, cnt, _) in enumerate(lay):
                mu.mem_write(base + STUB * j, struct.pack(f'<{len(words)}I', *words))
                mu.mem_write(s, struct.pack('<I', patch))
            mu.mem_write(data, bytes(12 * len(SITES)))
            mu.mem_write(data + 12 * k, struct.pack('<I', 41))
        for i, r in enumerate(regs):
            mu.reg_write(r, 0x11110000 + i)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, 0xC0001235)
        # NZCV = 1010, Thumb
        mu.reg_write(UC_ARM_REG_CPSR, (mu.reg_read(UC_ARM_REG_CPSR) & 0x0FFFFFFF) | 0xA0000000)
        stop = target if kind == 'S' else site + 4
        steps = []
        mu.hook_add(UC_HOOK_CODE, lambda u, a, n, d: steps.append(a))
        mu.emu_start(site | 1, stop, count=40)
        out = [mu.reg_read(r) for r in regs] + [mu.reg_read(UC_ARM_REG_SP), mu.reg_read(UC_ARM_REG_LR),
                                                mu.reg_read(UC_ARM_REG_PC),
                                                mu.reg_read(UC_ARM_REG_CPSR) >> 28]
        mem = bytes(mu.mem_read(STACK - 64, 64))
        cnt = struct.unpack('<3I', mu.mem_read(data + 12 * k, 12)) if patched else None
        return out, mem, cnt, steps

    ok = True
    for k, (kind, site, target, label) in enumerate(SITES):
        a, ma, _, _ = run(False, k)
        b, mb, cnt, steps = run(True, k)
        # a bl site's stub leaves its own r2 / r3 in the 8 bytes below sp (free stack); nothing else
        if kind == 'S':
            ma, mb = ma[:-8], mb[:-8]
        good = (a == b and ma == mb and cnt == (42, 0x11110000, 0x11110001)
                and any(base <= s < base + size() for s in steps))
        ok &= good
        print(f'{"ok  " if good else "FAIL"} {site:#x} {label}: pc {b[15]:#x} lr {b[14]:#x} '
              f'sp {b[13]:#x} nzcv {b[16]:x} count {cnt}  ({len(steps)} steps)')
        if not good:
            print('   unhooked', [hex(x) for x in a])
            print('   hooked  ', [hex(x) for x in b])
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'install':
        install()
    elif cmd == 'rates':
        rates(float(sys.argv[2]) if len(sys.argv) > 2 else 2.0)
    elif cmd in ('remove', 'show'):
        {'remove': remove, 'show': show}[cmd]()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
