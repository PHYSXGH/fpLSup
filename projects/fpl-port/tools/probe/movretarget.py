"""Give the CURRENT MOV mode another encoder frame size (RAM only).  set W H | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 movretarget.py set 3840 2160

MOV_CUSTOM_RES.md: the record start converts the resolution setting through MenuItemMovieRecSize
(0xC073F980: {2, 1920, 1080}, {3, 3840, 2160}) into the live settings ([0xC3075194 + 0x5C]
+0x00/+0x04), and the bit-rate lookup (0xC0388898) finds the row {w, h, flag, rate, ...} of the
settings' size and rate in its group (+0x10: 0 ALL-I, 1 GOP) and ASSERTS on a row whose width
matches and height does not. This changes, for the mode the camera is in now: the conversion entry
of the current size, the one bit-rate row of the current size and rate, and the live settings --
the row and the settings in one interrupts-off routine (movsize.py's).  Nothing for playback.
"""
import json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, call, flush
from movsize import routine, SETTINGS_PTR

STATE = os.path.join(HERE, 'movretarget.json')
CONV = 0xC073F980                       # {enum, w, h} x 2: FHD, UHD
ROWS = 0xC0BC1C54                       # 26 rows of 9 words: 13 ALL-I, 13 GOP


def state():
    s = rd(SETTINGS_PTR)[0]
    w0, h0 = rd(s, 2)
    group, rate = rd(s + 0x10, 2)
    rows = [ROWS + 36 * (13 * (1 if group else 0) + i) for i in range(13)]
    row = next((r for r in rows if rd(r, 5)[:2] == [w0, h0] and rd(r + 12)[0] == rate), None)
    conv = next((CONV + 12 * i for i in range(2) if rd(CONV + 12 * i + 4, 2) == [w0, h0]), None)
    return s, w0, h0, group, rate, row, conv


def main():
    s, w0, h0, group, rate, row, conv = state()
    print(f'settings {s:#x}: {w0}x{h0} group {group} rate {rate}; row {row and hex(row)} '
          f'{row and rd(row, 9)}; conversion {conv and hex(conv)} {conv and rd(conv, 3)}')
    if sys.argv[1] != 'set':
        return
    w, h = int(sys.argv[2]), int(sys.argv[3])
    if row is None or conv is None:
        raise SystemExit('no row / conversion entry for the current mode')
    same_w = [r for r in range(ROWS, ROWS + 36 * 26, 36) if rd(r)[0] == w and r != row]
    clash = [hex(r) for r in same_w if rd(r + 4)[0] != h]
    if clash:
        raise SystemExit(f'rows {clash} have width {w} and another height: the lookup would assert')
    writes = [(row, w), (row + 4, h), (s, w), (s + 4, h)]
    if rd(s + 0x1C, 2) == [w0, h0]:
        writes += [(s + 0x1C, w), (s + 0x20, h)]
    undo = [(a, rd(a)[0]) for a, _ in writes] + [(conv + 4, w0), (conv + 8, h0)]
    n = len(routine(0xC0700000, writes))
    base = cave.claim(f'movret{n}', 4 * n)
    for i, x in enumerate(routine(base, writes)):
        P.mem_set(base + 4 * i, x)
    P.mem_set(conv + 4, w)
    P.mem_set(conv + 8, h)
    flush()
    call(base)
    flush()
    json.dump(undo, open(STATE, 'w'))
    print('now: settings', rd(s, 2), 'row', rd(row, 9), 'conversion', rd(conv, 3))


if __name__ == '__main__':
    main()
