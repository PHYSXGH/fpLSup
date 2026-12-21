"""UHDC's FHD-route MOV standby group: its read width (+0xF4, 6288) -> W, so the image path reads only the
picture area and the display box follows (RAM only).  set W | undo

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell:...:open-gate/build/res-custom-v4 python3 readcrop.py set 3856

Finds the group through the core's UHDC row (ROW SBY / NSBY) with plain reads (no MEM1); header
{0x00030003, 15, 181, 216, 251} then 15 {offset, value} pairs.  Switch the frame rate away and back after
`set` so the group is applied again.  2026-12-21 live-view test (RESCUSTOM_PORT.md).
"""
import json, os, sys
import ogc_layout as L
import putfile as P
from recdiag import find_s, rd, flush

STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'readcrop.json')
HDR = [0x00030003, 15, 181, 216, 251]


def group():
    S = find_s()[0]
    rows = rd(S + L.S['ROWS'])[0]
    for r in range(rd(S + L.S['NROWS'])[0]):
        b = S + rows + L.ROW['SIZE'] * r
        lab = b''.join(x.to_bytes(4, 'little') for x in rd(b + L.ROW['LABEL'], 2)).split(b'\0')[0]
        if lab != b'UHDC':
            continue
        a = S + rd(b + L.ROW['SBY'])[0]
        blk = sum((rd(a + 4 * o, 32) for o in range(0, 256, 32)), [])
        for i in range(len(blk) - 5):
            if blk[i:i + 5] == HDR:
                return a + 4 * (i + 5)
    raise SystemExit('UHDC FHD-route group not found')


def main():
    if sys.argv[1] == 'undo':
        for a, v in json.load(open(STATE)):
            P.mem_set(a, v)
        flush()
        os.remove(STATE)
        print('restored')
        return
    w = int(sys.argv[2])
    g = group()
    pairs = rd(g, 30)
    k = next(k for k in range(15) if pairs[2 * k] == 0xF4)
    a = g + 4 * (2 * k + 1)
    json.dump([[a, pairs[2 * k + 1]]], open(STATE, 'w'))
    P.mem_set(a, w)
    flush()
    print(f'group {g:#x}: +0xF4 {pairs[2 * k + 1]} -> {rd(a)[0]}; now switch the rate away and back')


if __name__ == '__main__':
    main()
