"""Keep display unit 3 in kind E (the only kind that decodes the encoder's frames) but drop the writer
line-sync, during a UHDC 59.94 take (RAM only).
dump [N] | apply [--fixed K | --mode0] [--geom take|half] [--keep-sync] [--commit] [--go] | undo | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 kindfmt.py dump 6
    ... start the UHDC 59.94 take, `dump 6`, `apply` (dry run), `apply --go`, `dump 6`, look at the LCD
    ... `undo` BEFORE stopping the take

No code is hooked: plain register writes through the shell, journalled in kindfmt.json with the value
each register had before `apply` started; `undo` writes them back in reverse order (sync bit first).

Static (fp L 3.02, 2026-12-21):
  Kind nibble (layer struct +0x84, written to 0x301902C0 by 0xC00E4F28):
    0  16 bpp (0xC00E4B38), unlinked.      A  8 bpp, units 0/3 only, pitch = width / 2 (0xC00DC486).
    C = 0 linked, D = A linked: 0xC00DBF84 / 0xC00DBFD4 rewrite 0 -> C and A -> D when the unit is
        writer-linked (0xC00E10E0); E is accepted as-is (only native linked kind), anything else
        fails (-0x53).  0x10 -> C (0xC00DCE22).
    0xC00E4BE0 (sync set-up, unit 0 / 3): C, D -> 0x30190064 / 0x30190068 = 0x00100001;
        E, F, 0x10 -> (y - 9) | x << 16; all four set 0x30190014 bit 2 (unit 0) / bit 18 (unit 3);
        every other kind CLEARS that bit.  => bit 18 = unit 3's writer (line) sync enable; the kind
        nibble does not by itself sync.
    0xC017EAA8 (index read): C, D, E -> 0x30192020/24 bits 28:24 (linked index), others bits 4:0.
    0xC00E4F28: kinds 0 A C D E F share the mode-0 slot path (0xC31D419C bit clear); 7/8/9 set
        0x301902B0 bit 24+u; every kind but 7 sets 0x301902C8 bit 24+u (0x1F111111 = units 0..4).
  Link bookkeeping 0xC01D3F88 / 0xC01D4038 (struct 0xC30254B4: out 0 dev +4 en +8, out 1 dev +0x84
  en +0x88) pushes the DISPLAY's linked index into the ISP writer's start index (0xC014BD48 -> dev cfg
  bits 10:8): the writer is started on the display's index, not the other way round.

apply (refuses unless unit 3 is kind E, sync bit 18 on, take geometry, mode 0, slots = encoder ring):
  1 0x30190058 bits 11:0 = 3 | K << 4 (--fixed K, default 0) or 0 (--mode0, unlinked hw index
    0x30192000 bits 12:8 -- whose counter that is when unlinked is NOT known), latch 0x3019005C bit 28
  2 --geom half: +80 = 0xF00, +AC = 0x10000780 (every other line, 249 Mpx/s); take = unchanged
  3 0x30190014 bit 18 -> 0 (skipped with --keep-sync, to test 1+2 alone)
  4 --commit: re-latch 0x3019005C bit 28, then restart unit 3 the way the driver hides / shows a layer:
    0x30190000 bit 4 -> 0, 0x30190014 bit 16 -> 0, ~2 frames, 0x30190000 bit 4 -> 1, 0x30190014 bit 16
    -> 1 (0xC00E2460 / 0xC00E2490 + 0xC00E1DB0 / 0xC00E1E08).  Journalled; `undo` commits the same way
    after writing the old values back.

Commit / shadow search (static, 2026-12-22): no software "update / load" write exists for a unit's
register block.  0xC00DBCD8 after 0xC00E4950 only sets 0x301902BC bit (0..2 / 16..18 per unit, scaler
option, 0xC00E5840 / 58A8), 0x30190044 link, 0x30190014 bits, 0x301902B8, the slots (0xC00DB658), the
kind (0xC00E4F28) and the sync (0xC00E4BE0); the VD handlers 0xC00D8100 / 0xC00D81C8 only consume the
RAM flag 0xC31D41A0[out] (set by 0xC00E4DB0) to unmask 0x3000080C bit 12.  The only latch is
0x3019005C bit 28 (0xC00E5620), for the slot-mode words 0x30190050..5C, never cleared or polled by
software; their ACTIVE copies are 0x30192010..1C (0xC00E5640 reads those, not 0x3019005x).  No active
mirror of +80/+A0..+AC/slots is ever read: those reads (0xC00E5150 RMW) return the programmed value, so
"reads back as written" proves nothing.  Liveness test: after apply, 0x30192018 bits 3:0 must become 3
(the latch was taken at a frame start) and 0x30192000 bits 12:8 must move; if neither does, unit 3 gets
no frame starts at all (stalled), and register contents cannot show until it is restarted.
"""
import json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'kindfmt.json')

KINDS, LSYNC3, DCTL = 0x301902C0, 0x30190068, 0x30190014
SYNC3 = 1 << 18
MODE3, LATCH, MODE3_RB = 0x30190058, 0x3019005C, 0x30192018
IDX, SCAN3 = 0x30192000, 0x30192024
PITCH, A0, A4, A8, AC = 0x301901A0, 0x301901C0, 0x301901C4, 0x301901C8, 0x301901CC
SLOTS = [0x30190190, 0x30190194, 0x30190198, 0x3019019C, 0x30191100, 0x30191104]
DEV0 = [0x302200A4 + 4 * i for i in range(6)]
DEV0_CFG = 0x30220074
ENC = [0x04540400, 0x0473A800, 0x04934C00, 0x04B2F000, 0x04D29400, 0x04F23800]
TAKE_GEOM = {A8: 0x10000F00, AC: 0x10000F00, PITCH: 0x780}
HALF = {PITCH: 0xF00, AC: 0x10000780}
UEN, UEN3, DCTL_EN3 = 0x30190000, 1 << 4, 1 << 16
ADDRS = [UEN, KINDS, LSYNC3, DCTL, MODE3, LATCH, MODE3_RB, IDX, SCAN3, PITCH, A0, A4, A8, AC,
         DEV0_CFG] + SLOTS + DEV0


def cam():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import putfile as P
    from recdiag import rd
    return P, rd


def snapshot(rd):
    return {a: rd(a)[0] for a in ADDRS}


def precheck(s, commit=False):
    bad = []
    if commit and (not s[UEN] & UEN3 or not s[DCTL] & DCTL_EN3):
        bad.append(f'unit 3 not enabled (0x30190000 {s[UEN]:#010x}, 0x30190014 {s[DCTL]:#010x})')
    if (s[KINDS] >> 16) & 0xF != 0xE:
        bad.append(f'unit 3 kind {(s[KINDS] >> 16) & 0xF:#x}, not 0xE (no UHDC take / kindcfeed applied?)')
    if s[LSYNC3] != 0x00320032:
        bad.append(f'0x30190068 = {s[LSYNC3]:#010x}, expected 0x00320032')
    if not s[DCTL] & SYNC3:
        bad.append(f'0x30190014 = {s[DCTL]:#010x}: bit 18 already clear')
    for a, v in TAKE_GEOM.items():
        if s[a] != v:
            bad.append(f'{a:#x} = {s[a]:#x}, expected the take\'s {v:#x}')
    if s[MODE3] & 0xFFF:
        bad.append(f'0x30190058 bits 11:0 = {s[MODE3] & 0xFFF:#x}, expected mode 0')
    if [s[a] & 0x3FFFFFFF for a in SLOTS] != ENC:
        bad.append('unit 3 slots 0..5 are not the encoder ring')
    if [s[a] & 0x3FFFFFFF for a in DEV0] != ENC:
        bad.append('dev0 slots 0..5 are not the encoder ring')
    return bad


def plan(s, fixed=0, geom='take', keep_sync=False):
    """Ordered (address, value) writes; a latch follows the MODE3 write."""
    mode = 0 if fixed is None else 3 | (fixed & 0xFF) << 4
    w = [(MODE3, (s[MODE3] & ~0xFFF) | mode)]
    if geom == 'half':
        w += [(PITCH, HALF[PITCH]), (AC, HALF[AC])]
    if not keep_sync:
        w.append((DCTL, s[DCTL] & ~SYNC3))
    return w


def show(s, label=''):
    print(f'{label}enables {s[UEN]:#010x} (u3 {(s[UEN] >> 4) & 1})  unit 3 kind {(s[KINDS] >> 16) & 0xF:#x}  linesync {s[LSYNC3]:#010x}  ctl {s[DCTL]:#010x}'
          f' (u3 sync bit18 {(s[DCTL] >> 18) & 1})')
    print(f'  mode word {s[MODE3]:#010x} (u3 mode {s[MODE3] & 0xF}, K {(s[MODE3] >> 4) & 0xFF})  read-back '
          f'{s[MODE3_RB]:#010x}  latch {s[LATCH]:#010x}')
    print(f'  idx 0x30192000 {s[IDX]:#010x} (u3 hw {(s[IDX] >> 8) & 0x1F})  scan 0x30192024 {s[SCAN3]:#010x} '
          f'(linked {(s[SCAN3] >> 24) & 0x1F}, unlinked {s[SCAN3] & 0x1F})')
    print(f'  +80 {s[PITCH]:#x}  A0 {s[A0]:#010x}  A4 {s[A4]:#010x}  A8 {s[A8]:#010x}  AC {s[AC]:#010x}')
    print('  slots ' + ' '.join(f'{s[a]:#x}' for a in SLOTS)
          + f'\n  dev0 cfg {s[DEV0_CFG]:#010x} (ring {s[DEV0_CFG] & 0x1F}, start {(s[DEV0_CFG] >> 8) & 0x1F})')


def dump(n=4):
    P, rd = cam()
    keys = (IDX, SCAN3, MODE3_RB, DEV0_CFG)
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


def latch(P, rd):
    P.mem_set(LATCH, rd(LATCH)[0] | 1 << 28)
    print(f'  latch {LATCH:#x} |= bit 28 (reads {rd(LATCH)[0]:#010x})')


def commit(P, rd, frames=2):
    """Re-latch the mode words, then disable / re-enable unit 3 (driver order: 0x30190000, then the
    0x30190014 mirror bit).  Reads 0x30190014 fresh: bit 18 may have been changed by the plan."""
    latch(P, rd)
    for on in (False, True):
        u, d = rd(UEN)[0], rd(DCTL)[0]
        P.mem_set(UEN, u | UEN3 if on else u & ~UEN3)
        P.mem_set(DCTL, d | DCTL_EN3 if on else d & ~DCTL_EN3)
        print(f'  unit 3 {"on " if on else "off"}: 0x30190000 {rd(UEN)[0]:#010x}  0x30190014 {rd(DCTL)[0]:#010x}')
        if not on:
            time.sleep(frames / 59.94)
    time.sleep(0.1)
    a = [rd(MODE3_RB)[0], rd(IDX)[0]]
    time.sleep(0.05)
    b = rd(IDX)[0]
    print(f'  active mode 0x30192018 {a[0]:#010x} (u3 mode {a[0] & 0xF}, K {(a[0] >> 4) & 0xFF});'
          f' hw idx {(a[1] >> 8) & 0x1F} -> {(b >> 8) & 0x1F}')


def apply(fixed=0, geom='take', keep_sync=False, go=False, do_commit=False):
    P, rd = cam()
    if os.path.exists(STATE):
        raise SystemExit('kindfmt.json exists: undo first')
    if fixed is not None and not 0 <= fixed <= 5:
        raise SystemExit('--fixed K: K in 0..5')
    s = snapshot(rd)
    show(s, 'before: ')
    bad = precheck(s, do_commit)
    if bad:
        raise SystemExit('refusing:\n  ' + '\n  '.join(bad))
    steps = plan(s, fixed, geom, keep_sync)
    if not go:
        for a, v in steps:
            print(f'  would write {a:#x}: {s[a]:#010x} -> {v:#010x}' + ('  + latch' if a == MODE3 else ''))
        if do_commit:
            print('  would commit: latch, 0x30190000 bit 4 / 0x30190014 bit 16 off -> on')
        print('dry run: add --go')
        return
    log = {'snap': {f'{a:#x}': v for a, v in s.items()}, 'writes': [], 'commit': do_commit}
    for a, v in steps:
        P.mem_set(a, v)
        log['writes'].append([a, s[a], v])
        json.dump(log, open(STATE, 'w'))
        print(f'  {a:#x}: {s[a]:#010x} -> {v:#010x} (reads {rd(a)[0]:#010x})')
        if a == MODE3:
            latch(P, rd)
    if do_commit:
        commit(P, rd)
    print('applied; `dump 6`, look at the LCD, `undo` before stopping the take')


def undo():
    P, rd = cam()
    if not os.path.exists(STATE):
        raise SystemExit('nothing to undo')
    log = json.load(open(STATE))
    for a, old, _ in reversed(log['writes']):
        P.mem_set(a, old)
        print(f'  {a:#x} <- {old:#010x} (reads {rd(a)[0]:#010x})')
        if a == MODE3:
            latch(P, rd)
    if log.get('commit'):
        commit(P, rd)
    os.remove(STATE)
    print(f'restored {len(log["writes"])} writes')


def selftest():
    s = {a: 0 for a in ADDRS}
    s.update({UEN: 0xC0000077, KINDS: 0x072E0222, LSYNC3: 0x00320032, DCTL: 0x00050005, MODE3: 0x20000000,
              **TAKE_GEOM, **dict(zip(SLOTS, ENC)), **dict(zip(DEV0, ENC))})
    ok = precheck(s) == []
    ok &= plan(s) == [(MODE3, 0x20000003), (DCTL, 0x00010005)]
    ok &= plan(s, 2, 'half') == [(MODE3, 0x20000023), (PITCH, 0xF00), (AC, 0x10000780), (DCTL, 0x00010005)]
    ok &= plan(s, None, 'take', True) == [(MODE3, 0x20000000)]
    ok &= len(precheck({**s, DCTL: 0x00010005})) == 1
    ok &= len(precheck({**s, KINDS: 0x072C0222})) == 1
    ok &= len(precheck({**s, SLOTS[5]: 0})) == 1
    ok &= len(precheck({**s, MODE3: 0x20000003})) == 1
    ok &= precheck(s, True) == []
    ok &= len(precheck({**s, UEN: 0xC0000067}, True)) == 1
    ok &= len(precheck({**s, UEN: 0xC0000067})) == 0
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    a = sys.argv[1:]
    cmd = a[0] if a else ''
    if cmd == 'dump':
        dump(int(a[1]) if len(a) > 1 else 4)
    elif cmd == 'apply':
        k = None if '--mode0' in a else int(a[a.index('--fixed') + 1]) if '--fixed' in a else 0
        g = a[a.index('--geom') + 1] if '--geom' in a else 'take'
        if g not in ('take', 'half'):
            raise SystemExit('--geom take|half')
        apply(k, g, '--keep-sync' in a, '--go' in a, '--commit' in a)
    elif cmd == 'undo':
        undo()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
