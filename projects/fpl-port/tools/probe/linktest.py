"""ISP writer -> display link during a take: register dump + two reversible levers (plain register writes, RAM only).
dump [N] | kindc | skip [--go] | poke ADDR VAL | undo | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 linktest.py dump 8
    ... start the UHDC 59.94 take, `dump 8`, then ONE lever, watch the screen (+ vddcount.py rates), `undo`

No code is hooked: every change is a register write through the shell, journalled in linktest.json
(address, value before, value written) and restored in reverse order by `undo`.  Stopping the take
re-runs the firmware's layer set-up, which rewrites everything the levers touch anyway.

Static (fp L 3.02, 2026-12-21).
  0x3022xxxx is part of the ISP register space (0x3021/0x3022/0x3023; +0x30000 = instance 1, table
  0xC07D1AA4).  0x30220004 / 0x30220008 are routing nibbles (applied by 0xC01951E0 with enable bits in
  0x3022000C); 0x30220014..0x24 = per-channel enables of six ISP output (write DMA) channels "dev 0..5".
  Channel n has a block of 0x74 / 0xB8 / ... ; dev0 and dev3 (getter/setter 0xC01472F0, dev3 0xC014A33C):
    dev0 0x30220074 / dev3 0x30220210  CONFIG
        bits  4:0  ring size field (5 bit; layer struct +0 bits 24-28)  -- 0 = channel not used
        bits 12:8  start / restart index (5 bit; 0xC014BD48 rewrites bits 10:8)
        bits 24:20 5-bit field (struct +4 bits 0-4), bits 29:28 2-bit field (struct +4 bits 5-6)
    dev0 0x3022008C / dev3 0x30220228  CONTROL: bit 0 = (re)start request, bit 4 set by 0xC0181790(dev,1),
        bits 10:8 3-bit field.  0xC0181500 sets bit 0 on every enabled channel with a non-zero ring
        field, after a 1 ms wait if the word moved since 0xC0181710 snapshotted it.
    dev0 0x302200A4..0x30220100 / dev3 0x30220240..0x3022029C  buffer addresses (30 bit), one per slot.
    0x3022005C / 60 / 64 / 68 14- / 10-bit sizes (struct +4, +8, +0x68, +0).
  0xC0189350 copies dev0's start index (0x30220074 bits 10:8) into dev3 (path modes 6 / 7, byte +0x3AF).
  No interrupt-side reader of these words and no overflow / error bit was found; the only recovery is
  the per-path 1 s ISP watchdog 0xC019AAF0.
  Display: unit u's kind nibble in 0x301902C0 is bits 4u..4u+3 for u < 3 and bits 16+4(u-3).. for
  u >= 3 (0xC00E4F28), so the measured 0x072E0222 has UNIT 3 = 0xE (take) / 0xC (live view), units
  0..2 = 2, unit 4 = 2, unit 5 = 7.  Unit 3's registers (table 0xC2F0B460 slot order A0 A4 A8 AC 84 80
  88 8C): +A0 0x301901C0, +A4 0x301901C4, +A8 0x301901C8, +AC 0x301901CC, +80 0x301901A0,
  +84 0x301901A4 (source address), +88 0x301901A8, +8C 0x301901AC; written together by 0xC00E4950
  from the layer set-up 0xC00DD5FC: +A0 = lines-1 (bits 12:0, the flip offset multiplies it by +A8)
  | field << 16; +A4 = two 12-bit fields; +A8 = line pitch / fetch width (bits 13:0) | 1 << 28;
  +AC = vertical field | 1 << 28.  Line sync 0x30190068 (out 1): kind C/D -> 0x00100001,
  kind E/F/0x10 -> (y - 9) | x << 16, both with 0x30190014 bit 18 set (0xC00E4BE0); the scan-out
  index of a linked unit 3 is 0x30192024 bits 24-28 (0xC017EAA8).

Levers (one at a time, during the take):
  kindc  unit 3 kind E -> C (the live-view link) and 0x30190068 = 0x00100001: what 0xC00E4F28 +
         0xC00E4BE0 write for kind C (their RAM side, 0xC31D419C bit, is the same for C and E).
  skip   halve the vertical fetch of unit 3: +A8 pitch field doubled (only if the doubled value still
         fits 14 bits) and the +A0 line count halved -> the unit reads every other line of the
         3840x2160 encoder frame (249 Mpx/s, stock UHD 29.97's rate).  Data-driven: it only acts
         when +A8's field and +A0's line field look like 3840x2160 (pitch 7680 / 3840, lines 2159 /
         2160); otherwise it prints what it found and stops.  --go to write.
"""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'linktest.json')

U3 = {'+A0': 0x301901C0, '+A4': 0x301901C4, '+A8': 0x301901C8, '+AC': 0x301901CC,
      '+80': 0x301901A0, '+84': 0x301901A4, '+88': 0x301901A8, '+8C': 0x301901AC}
KINDS, LSYNC3, DCTL = 0x301902C0, 0x30190068, 0x30190014
GROUPS = (
    ('display', [('ctl 0x30190014', DCTL), ('timing 0x30190030', 0x30190030),
                 ('linesync u3 0x30190068', LSYNC3), ('enable 0x301902B0', 0x301902B0),
                 ('kinds 0x301902C0', KINDS), ('0x301902C4', 0x301902C4), ('0x301902C8', 0x301902C8),
                 ('geom out1 0x301902F4', 0x301902F4), ('geom out1 0x301902FC', 0x301902FC),
                 ('scan idx u3 0x30192024', 0x30192024), ('idx 0x30192000', 0x30192000)]),
    ('unit 3', [(f'u3 {k} {a:#x}', a) for k, a in U3.items()]),
    ('ISP writers', [('wr0 0x301821E8', 0x301821E8), ('wr2 0x301832E8', 0x301832E8),
                     ('wr3 0x301833E8', 0x301833E8), ('wr5 0x301835E8', 0x301835E8)]),
    ('ISP out dev0', [('dev0 en 0x30220014', 0x30220014), ('dev0 cfg 0x30220074', 0x30220074),
                      ('dev0 ctl 0x3022008C', 0x3022008C)]
     + [(f'dev0 buf{i} {0x302200A4 + 4 * i:#x}', 0x302200A4 + 4 * i) for i in range(8)]),
    ('ISP out dev3', [('dev3 en 0x30220020', 0x30220020), ('dev3 cfg 0x30220210', 0x30220210),
                      ('dev3 ctl 0x30220228', 0x30220228)]
     + [(f'dev3 buf{i} {0x30220240 + 4 * i:#x}', 0x30220240 + 4 * i) for i in range(8)]),
)


def cam():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import putfile as P
    from recdiag import rd
    return P, rd


def cfg_fields(v):
    return f'ring {v & 0x1F} start {(v >> 8) & 0x1F} f20 {(v >> 20) & 0x1F} f28 {(v >> 28) & 3}'


def dump(n=4):
    P, rd = cam()
    regs = [r for _, g in GROUPS for r in g]
    samples = []
    for _ in range(n):
        samples.append([rd(a)[0] for _, a in regs])
        time.sleep(0.05)
    k = 0
    for name, g in GROUPS:
        print(f'{name}:')
        for label, a in g:
            vals = [s[k] for s in samples]
            dyn = '' if len(set(vals)) == 1 else '  varies: ' + ' '.join(f'{v:#x}' for v in vals)
            extra = ''
            if a in (0x30220074, 0x30220210):
                extra = '  ' + cfg_fields(vals[-1])
            if a == KINDS:
                extra = f'  unit 3 kind {(vals[-1] >> 16) & 0xF:#x}'
            if a == 0x30192024:
                extra = f'  idx[28:24] {(vals[-1] >> 24) & 0x1F}  idx[4:0] {vals[-1] & 0x1F}'
            print(f'  {label:30s} {vals[-1]:#010x}{extra}{dyn}')
            k += 1
    last = dict(zip([a for _, a in regs], samples[-1]))
    src = last[U3['+84']] & 0x3FFFFFFF
    hits = [lab for lab, a in regs if 'buf' in lab and last[a] & 0x3FFFFFFF == src]
    print(f'unit 3 source {src:#x} matches: {", ".join(hits) or "no dev0 / dev3 slot"}')
    print('identical dev0 / dev3 cfg words with ring 0 = channels idle (value not meaningful)'
          if last[0x30220074] == last[0x30220210] and last[0x30220074] & 0x1F == 0 else '')


def journal():
    return json.load(open(STATE)) if os.path.exists(STATE) else []


def write(P, rd, a, v, log):
    old = rd(a)[0]
    P.mem_set(a, v)                     # no verify loop: status bits may read back differently
    now = rd(a)[0]
    log.append([a, old, v])
    json.dump(log, open(STATE, 'w'))
    print(f'  {a:#x}: {old:#010x} -> {v:#010x} (reads {now:#010x})')


def plan_kindc(kinds, lsync):
    if (kinds >> 16) & 0xF != 0xE:
        return None, f'unit 3 kind is {(kinds >> 16) & 0xF:#x}, not 0xE (no take running?)'
    return [(KINDS, (kinds & ~0xF0000) | 0xC0000), (LSYNC3, 0x00100001)], None


def plan_skip(a0, a8):
    pitch, lines = a8 & 0x3FFF, a0 & 0x1FFF
    if pitch not in (7680, 3840) or lines not in (2159, 2160):
        return None, f'+A8 field {pitch}, +A0 lines {lines}: not a 3840x2160 fetch, not touching it'
    if 2 * pitch > 0x3FFF:
        return None, f'doubled pitch {2 * pitch} does not fit 14 bits'
    nl = (lines + 1) // 2 - 1 if lines == 2159 else lines // 2
    return [(U3['+A8'], (a8 & ~0x3FFF) | 2 * pitch), (U3['+A0'], (a0 & ~0x1FFF) | nl)], None


def lever(name, go=True):
    P, rd = cam()
    log = journal()
    if name == 'kindc':
        plan, why = plan_kindc(rd(KINDS)[0], rd(LSYNC3)[0])
    else:
        plan, why = plan_skip(rd(U3['+A0'])[0], rd(U3['+A8'])[0])
    if plan is None:
        raise SystemExit(why)
    for a, v in plan:
        if not go:
            print(f'  would write {a:#x} = {v:#010x}')
            continue
        write(P, rd, a, v, log)
    if not go:
        print('dry run: add --go')


def poke(a, v):
    P, rd = cam()
    write(P, rd, a, v, journal())


def undo():
    P, rd = cam()
    log = journal()
    for a, old, _ in reversed(log):
        P.mem_set(a, old)
        print(f'  {a:#x} <- {old:#010x} (reads {rd(a)[0]:#010x})')
    if os.path.exists(STATE):
        os.remove(STATE)
    print(f'restored {len(log)} writes')


def selftest():
    ok = True
    p, _ = plan_kindc(0x072E0222, 0x00320032)
    ok &= p == [(KINDS, 0x072C0222), (LSYNC3, 0x00100001)]
    ok &= plan_kindc(0x072C0222, 0x00100001)[0] is None
    p, _ = plan_skip(0x00320000 | 2159, 0x10000000 | 7680)      # 2 x 7680 = 15360 <= 0x3FFF
    ok &= p == [(U3['+A8'], 0x10000000 | 15360), (U3['+A0'], 0x00320000 | 1079)]
    ok &= plan_skip(0x00320000 | 1079, 0x10000000 | 3840)[0] is None   # already 1080 lines
    ok &= cfg_fields(0x00000005) == 'ring 5 start 0 f20 0 f28 0'
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'dump':
        dump(int(sys.argv[2]) if len(sys.argv) > 2 else 4)
    elif cmd == 'kindc':
        lever('kindc')
    elif cmd == 'skip':
        lever('skip', '--go' in sys.argv)
    elif cmd == 'poke':
        poke(int(sys.argv[2], 0), int(sys.argv[3], 0))
    elif cmd == 'undo':
        undo()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
