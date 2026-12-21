"""VD pacing and the display controller during a take: call counts + a per-VD register sampler (RAM only).
install | rates [SECS] | remove | show | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 vddcount.py install
    ... rates          (live view / take running; ~2 s)
    ... remove

Coexists with upcount.py / dispcount.py (own cave claim 'vddcount', none of their sites; < 1 KB).

Static (fp L 3.02, 2026-12-21).
  VDD task 0xC012CC88 (prio from the MANAGER table) is only a VD pacer, it programs nothing:
    loop: 0xC017FB88 = wai_flg(*0xC2F234E0 (FLG 79), *0xC2F23710 (one rotating bit 1..0x8000), OR)
    (or dly_tsk(0x21) when *0xC31DD7E0 != 0); if *0xC31D93DC bit0 and path0 +0xA8 (*0xC31DDA20) == 1
    spin <= 2 ticks while *0xC31DBAEC bit0; clr_flg(0x34E0, bit | bit>>1 | 0x3F0000); rotate the bit
    (0xC017FC00).  The bit is set by IRQ 0x7A (registered 0xC012B788) handler 0xC012CB78 via
    0xC017FBD0, together with 0x3F0000 and flag *0xC2F234D8 0x2000000; the same handler calls
    0xC012CDE8(0, 1) (upcount site 2), kicks 0x30200010 / 0x30200110 (if *0xC31D93DC bit and
    0x30200004 bit0) and runs the per-path 1 s watchdog 0xC019AAF0 (reset: 0x30200000 = 0,
    0x301A1000 = 0x1111, all job semaphores signalled; path 0 branch 0xC019AB4C).
    Waiters on 0xC017FB88: LV tasks A/B/C, display task (0xC01C2722), 0xC0198BA6.
  Display controller = 0x30190000 (driver 0xC00DA600..0xC00EFD00).  6 input units (0..2 out 0,
    3..5 out 1); per-unit regs (table 0xC2F0B460): +0xA0 +0xA4 +0xA8 +0xAC +0x84 +0x80 +0x88 +0x8C
    at 0x30190080 + 0x60 u; +0xA4 packs two 12-bit fields (0xC00E5D90 / 0xC00E5DE8).  Source kind
    per unit = nibble of 0x301902C0 (0xC00E5030; set by 0xC00E4F28).  Kinds 0xC/0xD/0xE = linked to
    an ISP writer: the scan-out index is then hw 0x30192020 bits 24-28 (unit 0; 0x30192024 unit 3),
    else bits 0-4 (0xC017EAA8); 0x30192000 bits 0-4 / 8-12 (0xC00E5910).  0xC00E4BE0(unit 0/3,
    x, y, kind) (from the layer set-up 0xC00DD5FC / 0xC00DD75E): kind <= 0xD -> 0x30190064 (u0) /
    0x30190068 (u3) = 0x00100001; kind 0xE..0x10 -> (y - 9) | x << 16 (y >= 9); both set
    0x30190014 bit 2 / bit 18; kind > 0x10 clears it (meaning unverified).  Buffer slots: 0xC00DB658
    (layer struct: 3 words per slot, +0x58 slot mask, +0x83 unit, +0x84 kind) -> 0xC00E51D8.. .
    ISP writer -> reader link start index: 0xC014BD48(dev, idx) = bits 10:8 of 0x3022{0074, 012C,
    01A4, 0210, 02C8, 0340} (+0x30000 for unit 1); 0xC01D3F88 (from 0xC01CBC90 / 0xC01CC208, the
    pipeline start) calls it from the output channels 0xC30254B4 (+4 dev, +0x70 index).
  Nothing in software touches the display per frame in display mode 0: the scan-out follows the
  linked ISP writer in hardware.  So a frozen UHDC 59.94 screen is the link (index not advancing,
  or advancing onto data that is not rewritten), not a task.

Sites (Thumb, word-aligned):
  1 IRQ 0x7A entry: count + snapshot of REGS (last values) + a 16-entry ring of {0x30192020, 0x30192000}
  2..8: dispcount stubs {count, last r0, last r1}.

Read the result:
  ring idx field (0x30192020 bits 24-28 if unit 0's kind nibble is C/D/E, else bits 0-4) changing
  every VD at 119.88 and stuck at UHDC 59.94 -> the link stopped (compare 0x30190064 / 0x30190014
  and unit 0's +0xA0/+0xA4 between the two takes); advancing at both -> the display reads a slot
  the encoder writer does not refill (compare unit-0 slot addresses with layer 0's +0x340 list).
  5 / 6 / 7 non-zero during the take -> the display was reconfigured mid-take (r0 unit, r1 kind / x).
  8 non-zero -> the 1 s ISP watchdog reset path 0.
"""
import json, os, struct, sys, time

from dispcount import t32, stub, check_entry_word, hw32, image, cam, BASE, STUB

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'vddcount.json')

SAMPLER = 0xC012CB78                   # IRQ 0x7A handler entry (push.w {r8, lr})
# (kind, site, target or None, label).  E: function entry / pc-independent word; S: bl site -> target.
SITES = (
    ('S', 0xC012CC90, 0xC017FB88, '2 VDD: loop top (wait VD)'),
    ('S', 0xC012CD04, 0xC017FC00, '3 VDD: VD consumed (r1 = ~mask)'),
    ('E', 0xC014BD48, None,       '4 ISP->disp link idx (r0 dev, r1 idx)'),
    ('E', 0xC00E4F28, None,       '5 disp unit kind (r0 unit, r1 kind)'),
    ('E', 0xC00E4BE0, None,       '6 disp link line-sync (r0 unit, r1 x)'),
    ('E', 0xC00DB658, None,       '7 disp unit buffer slots (r0 struct)'),
    ('E', 0xC019AB4C, None,       '8 ISP watchdog reset path 0'),
)
NON_PUSH = {0xC019AB4C: 0x5000F8DB}    # ldr.w r5, [fp]: pc-independent, replayed as is
UPCOUNT = {0xC0121D18, 0xC012CDE8, 0xC01BF068, 0xC01BF0B4, 0xC01BF0F0, 0xC01C34F0, 0xC01BF384,
           0xC01BF5A4, 0xC01BF5F4, 0xC01C35C8}
DISPCOUNT = {0xC01C3968, 0xC01C0580, 0xC01C0880, 0xC01C18D8, 0xC01C1E00, 0xC01C3708, 0xC01C1D74,
             0xC01C2860, 0xC01A5B88, 0xC01D45F0}
assert not (UPCOUNT | DISPCOUNT) & ({s for _, s, _, _ in SITES} | {SAMPLER})

# registers snapshotted on every VD (all are read-modify-written or polled by the firmware)
REGS = (
    ('disp idx 0x30192000', 0x30192000), ('disp 0x30192010', 0x30192010),
    ('disp scan idx u0 0x30192020', 0x30192020), ('disp scan idx u3 0x30192024', 0x30192024),
    ('disp out kind 0x30190004', 0x30190004), ('disp ctl 0x30190014', 0x30190014),
    ('disp 0x30190030', 0x30190030), ('disp 0x30190044', 0x30190044),
    ('linesync u0 0x30190064', 0x30190064), ('linesync u3 0x30190068', 0x30190068),
    ('u0 +0x80', 0x30190080), ('u0 +0x84', 0x30190084), ('u0 +0x88', 0x30190088),
    ('u0 +0x8C', 0x3019008C), ('u0 +0xA0', 0x301900A0), ('u0 +0xA4', 0x301900A4),
    ('u0 +0xA8', 0x301900A8), ('u0 +0xAC', 0x301900AC),
    ('enable 0x301902B0', 0x301902B0), ('enable 0x301902BC', 0x301902BC),
    ('kind nibbles 0x301902C0', 0x301902C0), ('0x301902CC', 0x301902CC),
    ('geom u0 0x301902F0', 0x301902F0), ('geom u0 0x301902F8', 0x301902F8),
    ('ISP wr idx 0x301821E8', 0x301821E8), ('ISP wr idx 0x301832E8', 0x301832E8),
    ('ISP wr idx 0x301833E8', 0x301833E8),
    ('link dev0 0x30220074', 0x30220074), ('link dev3 0x30220210', 0x30220210),
)
RING = 16
SAMPLER_CODE = 96                      # bytes reserved for the sampler stub


def sampler_code(at, data, regtab, w0):
    """Thumb-2 for the IRQ 0x7A entry: count, snapshot REGS, ring {0x30192020, 0x30192000}, replay
    push.w {r8, lr}, b.w site + 4.  r0-r4 saved; flags are free at a function entry."""
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    ring = data + 8 + 4 * len(REGS)
    src = f"""
        push {{r0, r1, r2, r3, r4}}
        movw r2, #{data & 0xFFFF}
        movt r2, #{data >> 16}
        ldr r3, [r2]
        adds r3, #1
        str r3, [r2]
        movw r0, #{regtab & 0xFFFF}
        movt r0, #{regtab >> 16}
        add.w r1, r2, #8
    snap:
        ldr r4, [r0], #4
        cbz r4, done
        ldr r4, [r4]
        str r4, [r1], #4
        b snap
    done:
        and r3, r3, #{RING - 1}
        movw r1, #{ring & 0xFFFF}
        movt r1, #{ring >> 16}
        add.w r1, r1, r3, lsl #3
        movw r4, #0x2020
        movt r4, #0x3019
        ldr r0, [r4]
        str r0, [r1]
        ldr r0, [r4, #-0x20]
        str r0, [r1, #4]
        pop {{r0, r1, r2, r3, r4}}
    """
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    enc, _ = ks.asm(src, at)
    code = bytes(enc)
    code += struct.pack('<HH', w0 & 0xFFFF, w0 >> 16)
    b = t32('b', at + len(code), SAMPLER + 4)
    code += struct.pack('<HH', b & 0xFFFF, b >> 16)
    assert len(code) <= SAMPLER_CODE, len(code)
    code += b'\x00\xbf' * ((SAMPLER_CODE - len(code)) // 2)
    return code


def layout(base, img):
    """base: sampler code | count stubs | regtab | sampler data | stub counters"""
    n = len(SITES)
    stubs = base + SAMPLER_CODE
    regtab = stubs + STUB * n
    sdata = regtab + 4 * (len(REGS) + 1)
    cdata = sdata + 8 + 4 * len(REGS) + 8 * RING
    w0 = hw32(img, SAMPLER)
    if not check_entry_word(w0):
        raise SystemExit(f'{SAMPLER:#x}: {w0:#010x} is not a push.w')
    samp = (SAMPLER, w0, t32('b', SAMPLER, base), sampler_code(base, sdata, regtab, w0))
    out = []
    for i, (kind, site, target, label) in enumerate(SITES):
        assert site % 4 == 0, hex(site)
        w = hw32(img, site)
        if kind == 'E':
            if site in NON_PUSH:
                if w != NON_PUSH[site]:
                    raise SystemExit(f'{site:#x}: {w:#010x}, expected {NON_PUSH[site]:#010x}')
            elif not check_entry_word(w):
                raise SystemExit(f'{site:#x}: {w:#010x} is not a push.w')
        elif w != t32('bl', site, target):
            raise SystemExit(f'{site:#x}: {w:#010x} is not bl {target:#x}')
        at = stubs + STUB * i
        cnt = cdata + 12 * i
        out.append((site, w, t32('bl' if kind == 'S' else 'b', site, at),
                    stub(at, kind, site, target, w, cnt), cnt, label))
    return samp, out, regtab, sdata, cdata


def size():
    n = len(SITES)
    return SAMPLER_CODE + STUB * n + 4 * (len(REGS) + 1) + 8 + 4 * len(REGS) + 8 * RING + 12 * n


def blob(base, img):
    """every byte of the cave (code, stubs, register table, zeroed data) as words"""
    samp, lay, regtab, sdata, cdata = layout(base, img)
    b = bytearray(samp[3])
    for _, _, _, words, _, _ in lay:
        b += struct.pack(f'<{len(words)}I', *words)
    b += struct.pack(f'<{len(REGS) + 1}I', *[a for _, a in REGS], 0)
    b += bytes(size() - len(b))
    assert len(b) == size()
    return samp, lay, regtab, sdata, cdata, struct.unpack(f'<{len(b) // 4}I', b)


def install():
    P, cave, rd, setw, flush = cam()
    if os.path.exists(STATE):
        raise SystemExit('vddcount.json exists: remove first')
    base = cave.claim('vddcount', size())
    img = image()
    samp, lay, regtab, sdata, cdata, words = blob(base, img)
    todo = [(samp[0], samp[1], samp[2], 'sampler IRQ 0x7A')] + [(s, w, p, l) for s, w, p, _, _, l in lay]
    live = {}
    for site, w0, _, label in todo:
        cur = rd(site)[0]
        live[site] = cur == w0
        if cur != w0:
            print(f'  skip {site:#x} ({label}): holds {cur:#010x}, image {w0:#010x} (hooked by someone else)')
    for i, x in enumerate(words):
        setw(base + 4 * i, x)
    flush()
    done = []
    for site, w0, patch, _ in todo:
        if live[site]:
            setw(site, patch)
            done.append([site, w0])
    flush()
    json.dump({'base': base, 'sdata': sdata, 'cdata': cdata, 'patched': done}, open(STATE, 'w'))
    print(f'installed {len(done)}/{len(todo)} sites, cave {base:#x} ({size()} B), sampler data {sdata:#x}')


def rates(secs=2.0):
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    patched = {s for s, _ in st['patched']}
    n = len(SITES)
    s0 = rd(st['sdata'])[0]
    a = rd(st['cdata'], 3 * n)
    t0 = time.time()
    time.sleep(secs)
    s1 = rd(st['sdata'])[0]
    b = rd(st['cdata'], 3 * n)
    snap = rd(st['sdata'] + 8, len(REGS))
    ring = rd(st['sdata'] + 8 + 4 * len(REGS), 2 * RING)
    s2 = rd(st['sdata'])[0]
    dt = time.time() - t0
    tag = '' if SAMPLER in patched else '  (not installed)'
    print(f'{"1 IRQ 0x7A (VD) sampler":46s} {(s1 - s0) / dt:7.1f}/s  total {s1:8d}{tag}')
    for i, (kind, site, _, label) in enumerate(SITES):
        c0, c1 = a[3 * i], b[3 * i]
        tag = '' if site in patched else '  (not installed)'
        print(f'{label:46s} {(c1 - c0) / dt:7.1f}/s  total {c1:8d}  r0 {b[3 * i + 1]:#x} '
              f'r1 {b[3 * i + 2]:#x}{tag}')
    print('  registers at the last VD:')
    for (label, _), v in zip(REGS, snap):
        print(f'    {label:30s} {v:#010x}')
    kinds = snap[[a for _, a in REGS].index(0x301902C0)]
    linked = (kinds & 0xF) in (0xC, 0xD, 0xE)
    print(f'  unit 0 kind {kinds & 0xF:#x} ({"linked: idx = bits 24-28" if linked else "memory: idx = bits 0-4"})')
    last = s2 & (RING - 1)
    seq = []
    for k in range(RING):                      # oldest first
        j = (last + 1 + k) % RING
        w20, w00 = ring[2 * j], ring[2 * j + 1]
        idx = (w20 >> 24) & 0x1F if linked else w20 & 0x1F
        seq.append(f'{idx}/{w00 & 0x1F}')
    print('  last 16 VDs, scan-out idx u0 / 0x30192000[4:0]:', ' '.join(seq))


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
    for site, label in [(SAMPLER, 'sampler IRQ 0x7A')] + [(s, l) for _, s, _, l in SITES]:
        cur, w0 = rd(site)[0], hw32(img, site)
        print(f'{site:#x} {cur:#010x} {"stock" if cur == w0 else "PATCHED"}  {label}')


def selftest():
    """Under unicorn against the image: each hooked site (sampler included) leaves registers, flags,
    sp, lr and the stack as the unhooked run does at the same stop; the counter goes up by one and
    records r0 / r1; the sampler copies every REGS word (planted values) and the ring entry."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
                                   UC_ARM_REG_CPSR, UC_ARM_REG_R11)
    img = image()
    base = 0xC072E000                  # a stand-in cave address (the real one is cave.claim's)
    samp, lay, regtab, sdata, cdata, words = blob(base, img)
    regs = [UC_ARM_REG_R0 + i for i in range(13)]
    STACK = 0xD0000000
    HW = ((0x30180000, 0x30000), (0x30220000, 0x10000))
    FP_RAM = 0xD1000000                # fp for the watchdog site's ldr.w r5, [fp]

    def hwval(a):
        return (a * 2654435761) & 0xFFFFFFFF

    def run(patched, site, stop):
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(BASE, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(BASE, img)
        mu.mem_map(STACK - 0x10000, 0x20000)
        mu.mem_map(FP_RAM, 0x1000)
        mu.mem_write(FP_RAM, struct.pack('<I', 0x5A5A1234))
        for a, n in HW:
            mu.mem_map(a, n)
        for _, a in REGS:
            mu.mem_write(a, struct.pack('<I', hwval(a)))
        if patched:
            mu.mem_write(base, struct.pack(f'<{len(words)}I', *words))
            mu.mem_write(samp[0], struct.pack('<I', samp[2]))
            for s, _, p, _, _, _ in lay:
                mu.mem_write(s, struct.pack('<I', p))
            mu.mem_write(sdata, struct.pack('<I', 41))
            for i in range(len(SITES)):
                mu.mem_write(cdata + 12 * i, struct.pack('<I', 41))
        for i, r in enumerate(regs):
            mu.reg_write(r, 0x11110000 + i)
        mu.reg_write(UC_ARM_REG_R11, FP_RAM)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, 0xC0001235)
        mu.reg_write(UC_ARM_REG_CPSR, (mu.reg_read(UC_ARM_REG_CPSR) & 0x0FFFFFFF) | 0xA0000000)
        steps = []
        mu.hook_add(UC_HOOK_CODE, lambda u, a, n, d: steps.append(a))
        mu.emu_start(site | 1, stop, count=400)
        out = [mu.reg_read(r) for r in regs] + [mu.reg_read(UC_ARM_REG_SP), mu.reg_read(UC_ARM_REG_LR),
                                                mu.reg_read(UC_ARM_REG_PC)]
        nzcv = mu.reg_read(UC_ARM_REG_CPSR) >> 28
        return out, nzcv, bytes(mu.mem_read(STACK - 64, 64)), mu, steps

    ok = True
    # sampler: flags may differ (function entry), everything else must not
    a, _, ma, _, _ = run(False, SAMPLER, SAMPLER + 4)
    b, _, mb, mu, steps = run(True, SAMPLER, SAMPLER + 4)
    cnt = struct.unpack('<I', mu.mem_read(sdata, 4))[0]
    snap = struct.unpack(f'<{len(REGS)}I', mu.mem_read(sdata + 8, 4 * len(REGS)))
    ringw = struct.unpack(f'<{2 * RING}I', mu.mem_read(sdata + 8 + 4 * len(REGS), 8 * RING))
    j = 42 % RING
    want_ring = (hwval(0x30192020), hwval(0x30192000))
    others = bytes(mu.mem_read(cdata, 12 * len(SITES)))
    good = (a == b and ma[-8:] == mb[-8:] and cnt == 42
            and list(snap) == [hwval(x) for _, x in REGS]
            and ringw[2 * j:2 * j + 2] == want_ring
            and not any(ringw[:2 * j] + ringw[2 * j + 2:])
            and others == b''.join(struct.pack('<I', 41) + bytes(8) for _ in SITES)
            and any(base <= s < base + SAMPLER_CODE for s in steps))
    # the sampler's push {r0-r4} below the replayed push.w is scratch: compare the live part of the stack
    ok &= good
    print(f'{"ok  " if good else "FAIL"} {SAMPLER:#x} sampler IRQ 0x7A: pc {b[15]:#x} sp {b[13]:#x} count {cnt} '
          f'ring[{j}] {ringw[2 * j]:#x},{ringw[2 * j + 1]:#x}  ({len(steps)} steps)')
    if not good:
        print('   unhooked', [hex(x) for x in a])
        print('   hooked  ', [hex(x) for x in b])
    for k, (kind, site, target, label) in enumerate(SITES):
        stop = target if kind == 'S' else site + 4
        a, fa, ma, _, _ = run(False, site, stop)
        b, fb, mb, mu, steps = run(True, site, stop)
        if kind == 'S' or site in NON_PUSH:   # the stub's r2 / r3 below sp (free stack)
            ma, mb = ma[:-8], mb[:-8]
        cnt = struct.unpack('<3I', mu.mem_read(cdata + 12 * k, 12))
        rest = [struct.unpack('<3I', mu.mem_read(cdata + 12 * i, 12)) for i in range(len(SITES)) if i != k]
        good = (a == b and fa == fb and ma == mb and cnt == (42, 0x11110000, 0x11110001)
                and all(r == (41, 0, 0) for r in rest)
                and struct.unpack('<I', mu.mem_read(sdata, 4))[0] == 41
                and any(base <= s < base + size() for s in steps))
        ok &= good
        print(f'{"ok  " if good else "FAIL"} {site:#x} {label}: pc {b[15]:#x} lr {b[14]:#x} '
              f'sp {b[13]:#x} nzcv {fb:x} count {cnt}  ({len(steps)} steps)')
        if not good:
            print('   unhooked', [hex(x) for x in a])
            print('   hooked  ', [hex(x) for x in b])
    print(f'cave bytes {size()}')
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
