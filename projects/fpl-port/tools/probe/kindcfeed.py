"""Feed the encoder's 3840x2160 ring to display unit 3 in kind C during a UHDC 59.94 take (RAM only).
dump [N] | apply [--fixed K] [--full] [--y8] [--go] | undo | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 kindcfeed.py dump 6
    ... start the UHDC 59.94 take, `dump 6`, `apply` (dry run), `apply --go`, `dump 6`, look at the LCD
    ... `undo` BEFORE stopping the take

No code is hooked: plain register writes through the shell, journalled in kindcfeed.json with the
value each register had before `apply` started; `undo` writes those back in reverse order (kind last).

Static (fp L 3.02, 2026-12-21).  Unit u's block = 0x30190000 + 0x60 u (unit 3: 0x30190120); offsets:
  +0x50 / +0x54  ramp-like words (0x80604020 0xFFE0C0A0; not written by the layer code found)
  +0x70..+0x7C   buffer slots 0..3 (all units; table 0xC2F0B520 -> 0xC2F0B5B4 for unit 3)
  unit 0 / 3 only: slots 4..19 at 0x30191000 / 0x30191100 + 4 (k - 4), slot 20 at 0x30191040 / 0x30191140,
                 two more words 0x30191144 (address, layer +0x54) / 0x30191148 (layer +0x60).
                 Written by 0xC00DB658 from the layer struct (slot k = struct + 4k, mask +0x58 bit k)
                 through 0xC00E51D8 / 5270 / 5308 / 53A0 / 5438 (4/4/4/4/5 slots) and 0xC00E54D8.
  +0x80 pitch (32-bit words), +0x84 .. +0x8C, +0xA0 +0xA4 +0xA8 +0xAC geometry (0xC00E4950).
  Slot words: 4-byte units of (phys - 0x40000000) -- same units as the pitch (0xC00E5198 subtracts the
  pitch from a slot for kind 0xA) and as the ISP write DMA slots (0xC01DC200 adds byte offset / 4).
Slot selection (0xC00E5570(mode, K, unit) / reader 0xC00DD840):
  0x30190058 bits 3:0 = unit 3 mode, bits 11:4 = K (kept only for mode 3); bits 23:12 = unit 4,
  bit 29 = layer +0x5C flag (0xC00E5708).  Unit 0 = 0x30190050 bits 11:0.  Every set ORs bit 28 into
  0x3019005C (latch).  Read-back: 0x30192018 bits 3:0 / 11:4 (unit 0: 0x30192010).
    mode 0  hardware index: 0x30192000 bits 12:8 (unit 3) / 4:0 (unit 0).  For kinds C/D/E the scan
            index is 0x30192024 bits 28:24 (0xC017EAA8) = the linked ISP writer's index.
    mode 1  0x30192000 bits 25:24;  mode 3  fixed slot K (API 0xC00E6E08 allows K <= 20);  mode 5.
  Init 0xC00E20D0..: units 0 / 3 mode 0 and 0xC31D419C bit clear (hardware slot table), units 1/2/4/5
  mode 3 slot 0.  0xC00E4F28 clears 0xC31D419C bit u for kinds 0, A, C, D, E, F (so C and E share the
  mode-0 slot table path) -- kind C is also writer-linked, frame- instead of line-synced.

apply (refuses unless unit 3 is kind E with the UHDC take's set-up, mode 0 and the dev0 ring is the
encoder's six buffers):
  1 0x301902C0 bits 19:16 E -> C, 0x30190068 = 0x00100001             (linktest.py kindc)
  2 re-read unit 3: geometry must be the take's (0xF00/0xF00/0x780) or live view's (0x654/0x653/0x32A)
    -- the reported "flip" -- else write the snapshot back and stop
  3 slots 0..5 = dev0 slots 0..5 (0x30190190..19C, 0x30191100, 0x30191104)
  4 +0x80 pitch, +0xAC V step, +0xA8 H step (bit 28 set); +A0 / +A4 kept (1024x576 at 0x32,0x3B):
      default  pitch 0x0F00 (every other line), V 1080*1024/576 = 0x780, H 0xF00   -> 3840x1080, 249 Mpx/s
      --full   pitch 0x0780, V 0xF00, H 0xF00                                      -> 3840x2160, 498 Mpx/s
      --y8     buffers taken as 8-bit planes (3840 B lines, the slot spacing is exactly 3840*2160 B):
               pitch 0x780 (2 lines), V 0x780, H 0x780 -> every other luma line, read as 16-bit pairs
  5 0x30190058 bits 11:0 = 0 (mode 0, follow the hardware index) or 3 | K << 4 (--fixed K), then
    0x3019005C |= 1 << 28
Nothing in software writes these per frame during a take (unitlock.py: no unit-3 writes after record
start); the stop's layer set-up rewrites kind / geometry / slots 0..3 but not slots 4..5 or the mode
word, hence undo before the stop.
"""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'kindcfeed.json')

KINDS, LSYNC3, DCTL = 0x301902C0, 0x30190068, 0x30190014
MODE3, LATCH, MODE3_RB = 0x30190058, 0x3019005C, 0x30192018
IDX, SCAN3 = 0x30192000, 0x30192024
PITCH, SRC, A0, A4, A8, AC = 0x301901A0, 0x301901A4, 0x301901C0, 0x301901C4, 0x301901C8, 0x301901CC
SLOTS = [0x30190190, 0x30190194, 0x30190198, 0x3019019C] + [0x30191100 + 4 * i for i in range(17)]
DEV0 = [0x302200A4 + 4 * i for i in range(8)]
DEV0_CFG = 0x30220074

ENC = [0x04540400, 0x0473A800, 0x04934C00, 0x04B2F000, 0x04D29400, 0x04F23800]
LV = [0x02600400, 0x026FF400, 0x027FE400, 0x028FD400]
TAKE_GEOM = {A8: 0x10000F00, AC: 0x10000F00, PITCH: 0x780}
LV_GEOM = {A8: 0x10000654, AC: 0x10000653, PITCH: 0x32A}
GEOM = {'half': {PITCH: 0xF00, AC: 0x10000780, A8: 0x10000F00},
        'full': {PITCH: 0x780, AC: 0x10000F00, A8: 0x10000F00},
        'y8':   {PITCH: 0x780, AC: 0x10000780, A8: 0x10000780}}


def cam():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import putfile as P
    from recdiag import rd
    return P, rd


def snapshot(rd):
    addrs = [KINDS, LSYNC3, DCTL, MODE3, LATCH, MODE3_RB, IDX, SCAN3, PITCH, SRC, A0, A4, A8, AC,
             DEV0_CFG] + SLOTS + DEV0
    return {a: rd(a)[0] for a in addrs}


def precheck(s):
    """Problems that make apply refuse (empty list = go)."""
    bad = []
    if (s[KINDS] >> 16) & 0xF != 0xE:
        bad.append(f'unit 3 kind {(s[KINDS] >> 16) & 0xF:#x}, not 0xE (no UHDC take running?)')
    if s[LSYNC3] != 0x00320032:
        bad.append(f'0x30190068 = {s[LSYNC3]:#010x}, expected 0x00320032')
    for a, v in TAKE_GEOM.items():
        if s[a] != v:
            bad.append(f'{a:#x} = {s[a]:#x}, expected the take\'s {v:#x}')
    if s[MODE3] & 0xFFF:
        bad.append(f'0x30190058 bits 11:0 = {s[MODE3] & 0xFFF:#x}, expected mode 0')
    ring = [s[a] & 0x3FFFFFFF for a in DEV0[:6]]
    if ring != ENC:
        bad.append('dev0 slots 0..5 ' + ' '.join(f'{v:#x}' for v in ring) + ' are not the encoder ring')
    return bad


def flipped(s2):
    """After the kind write: which known set the geometry reads as (None = unknown -> stop)."""
    cur = {a: s2[a] for a in TAKE_GEOM}
    return 'take' if cur == TAKE_GEOM else 'live view' if cur == LV_GEOM else None


def plan(s, geom, fixed):
    """(address, value) writes after the kind step, in order; the latch is added by the caller."""
    w = [(SLOTS[k], ENC[k]) for k in range(6)]
    w += [(PITCH, GEOM[geom][PITCH]), (AC, GEOM[geom][AC]), (A8, GEOM[geom][A8])]
    mode = 0 if fixed is None else 3 | (fixed & 0xFF) << 4
    w.append((MODE3, (s[MODE3] & ~0xFFF) | mode))
    return w


def kind_writes(s):
    return [(KINDS, (s[KINDS] & ~0xF0000) | 0xC0000), (LSYNC3, 0x00100001)]


def show(s, label=''):
    k = (s[KINDS] >> 16) & 0xF
    print(f'{label}unit 3 kind {k:#x}  linesync {s[LSYNC3]:#010x}  ctl {s[DCTL]:#010x}')
    print(f'  mode word 0x30190058 {s[MODE3]:#010x} (u3 mode {s[MODE3] & 0xF}, K {(s[MODE3] >> 4) & 0xFF})'
          f'  read-back 0x30192018 {s[MODE3_RB]:#010x}  latch 0x3019005C {s[LATCH]:#010x}')
    print(f'  idx 0x30192000 {s[IDX]:#010x} (u3 hw idx {(s[IDX] >> 8) & 0x1F})  scan 0x30192024 '
          f'{s[SCAN3]:#010x} (linked idx {(s[SCAN3] >> 24) & 0x1F}, unlinked {s[SCAN3] & 0x1F})')
    print(f'  +80 {s[PITCH]:#x}  +84 {s[SRC]:#x}  A0 {s[A0]:#010x}  A4 {s[A4]:#010x}  A8 {s[A8]:#010x}'
          f'  AC {s[AC]:#010x}  -> {flipped(s) or "?"} geometry')
    def name(v):
        return f'enc{ENC.index(v)}' if v in ENC else f'lv{LV.index(v)}' if v in LV else ''
    print('  slots ' + ' '.join(f'{k}:{s[a]:#x}{"(" + name(s[a]) + ")" if name(s[a]) else ""}'
                               for k, a in enumerate(SLOTS[:8])))
    c = s[DEV0_CFG]
    print(f'  dev0 cfg {c:#010x} (ring {c & 0x1F}, start {(c >> 8) & 0x1F})  slots '
          + ' '.join(f'{s[a]:#x}' for a in DEV0[:6]))


def dump(n=4):
    P, rd = cam()
    keys = (IDX, SCAN3, MODE3_RB)
    seen = {a: [] for a in keys}
    for i in range(n):
        s = snapshot(rd) if i == n - 1 else {a: rd(a)[0] for a in keys}
        for a in keys:
            seen[a].append(s[a])
        time.sleep(0.05)
    show(s)
    for a in keys:
        if len(set(seen[a])) > 1:
            print(f'  {a:#x} varies: ' + ' '.join(f'{v:#x}' for v in seen[a]))


def journal():
    return json.load(open(STATE)) if os.path.exists(STATE) else []


def latch(P, rd):
    v = rd(LATCH)[0] | 1 << 28
    P.mem_set(LATCH, v)
    print(f'  latch {LATCH:#x} |= bit 28 (reads {rd(LATCH)[0]:#010x})')


def apply(geom='half', fixed=None, go=False):
    P, rd = cam()
    if os.path.exists(STATE):
        raise SystemExit('kindcfeed.json exists: undo first')
    if fixed is not None and not 0 <= fixed <= 5:
        raise SystemExit('--fixed K: K in 0..5 (the six encoder slots)')
    s = snapshot(rd)
    show(s, 'before: ')
    bad = precheck(s)
    if bad:
        raise SystemExit('refusing:\n  ' + '\n  '.join(bad))
    steps = kind_writes(s) + plan(s, geom, fixed)
    if not go:
        for a, v in steps:
            print(f'  would write {a:#x}: {s[a]:#010x} -> {v:#010x}')
        print('  would latch 0x3019005C bit 28\ndry run: add --go')
        return
    log = {'snap': {f'{a:#x}': v for a, v in s.items()}, 'writes': []}

    def put(a, v):
        P.mem_set(a, v)
        log['writes'].append([a, s[a], v])       # old = value before apply started
        json.dump(log, open(STATE, 'w'))
        print(f'  {a:#x}: {s[a]:#010x} -> {v:#010x} (reads {rd(a)[0]:#010x})')

    for a, v in kind_writes(s):
        put(a, v)
    s2 = {a: rd(a)[0] for a in (A8, AC, PITCH)}
    f = flipped(s2)
    print(f'  after the kind write unit 3 geometry reads as: {f or "UNKNOWN"} '
          f'(A8 {s2[A8]:#x} AC {s2[AC]:#x} +80 {s2[PITCH]:#x})')
    if f is None:
        undo()
        raise SystemExit('unknown geometry after the kind write: restored, stopped')
    for a, v in plan(s, geom, fixed):
        put(a, v)
    latch(P, rd)
    print('applied; `dump 6` to watch the index, `undo` before stopping the take')


def undo():
    P, rd = cam()
    if not os.path.exists(STATE):
        raise SystemExit('nothing to undo')
    log = journal()
    for a, old, _ in reversed(log['writes']):
        P.mem_set(a, old)
        print(f'  {a:#x} <- {old:#010x} (reads {rd(a)[0]:#010x})')
        if a == MODE3:
            latch(P, rd)
    os.remove(STATE)
    print(f'restored {len(log["writes"])} writes')


def selftest():
    ok = True
    s = {a: 0 for a in [KINDS, LSYNC3, DCTL, MODE3, LATCH, MODE3_RB, IDX, SCAN3, PITCH, SRC, A0, A4,
                        A8, AC, DEV0_CFG] + SLOTS + DEV0}
    s.update({KINDS: 0x072E0222, LSYNC3: 0x00320032, A8: 0x10000F00, AC: 0x10000F00, PITCH: 0x780,
              MODE3: 0x20000000, A0: 0x003203FF, A4: 0x003B0240})
    s.update(dict(zip(DEV0, ENC)))
    ok &= precheck(s) == []
    ok &= kind_writes(s) == [(KINDS, 0x072C0222), (LSYNC3, 0x00100001)]
    p = plan(s, 'half', None)
    ok &= p[:6] == list(zip([0x30190190, 0x30190194, 0x30190198, 0x3019019C, 0x30191100, 0x30191104], ENC))
    ok &= p[6:9] == [(PITCH, 0xF00), (AC, 0x10000780), (A8, 0x10000F00)]
    ok &= p[9] == (MODE3, 0x20000000)
    ok &= plan(s, 'full', 2)[-1] == (MODE3, 0x20000023)
    ok &= flipped({A8: 0x10000654, AC: 0x10000653, PITCH: 0x32A}) == 'live view'
    ok &= flipped({A8: 0x10000F00, AC: 0x10000F00, PITCH: 0x780}) == 'take'
    ok &= flipped({A8: 0x10000F00, AC: 0x10000F00, PITCH: 0x781}) is None
    t = {**s, KINDS: 0x072C0222}
    ok &= len(precheck(t)) == 1
    t = {**s, DEV0[5]: 0}
    ok &= len(precheck(t)) == 1
    ok &= len(precheck({**s, MODE3: 0x23})) == 1
    ok &= SLOTS[20] == 0x30191140 and len(SLOTS) == 21
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    a = sys.argv[1:]
    cmd = a[0] if a else ''
    if cmd == 'dump':
        dump(int(a[1]) if len(a) > 1 else 4)
    elif cmd == 'apply':
        g = 'full' if '--full' in a else 'y8' if '--y8' in a else 'half'
        k = int(a[a.index('--fixed') + 1]) if '--fixed' in a else None
        apply(g, k, '--go' in a)
    elif cmd == 'undo':
        undo()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
