"""3:2 live views for the MOV 3:2 set-up, as RES-Custom does for OG4K (RAM only).  set | undo | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 lv32.py set

RES-Custom's 3:2 formats (open-gate/build/res-custom-v4: ogc_shims.S `aspect` / `aspect2`, ogc.c
ogc_out, fpl_formats.LV32; RESCUSTOM_PORT.md "3:2 live view") get their 3:2 views from:
  1. the two aspect sites (fp 0xC0306EA0 / 0xC0306EEC -> fp L 0xC030AF38 / 0xC030AF84, stock
     `mov r0, #3`) returning 2 -- here patched to `mov r0, #2` (every mode while set);
  2. video live view p51 and the half-press / focus profiles getting photo mode's heights (LV32);
  3. the live-view output descriptors 1620x911 -> 1620x1080 and 320x180 -> 320x213 (ogc_out):
     framepatch.py's `lv 1` (the same copies pass its stub).
This does 1 and 2 (the firmware's tables: stock 16:9 is distorted while set); `undo` restores.
The picker reads the canvas when the mode is picked: change the frame rate away and back after it.
"""
import json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'lv32.json')
ASPECT_SITES = (0xC030AF38, 0xC030AF84)
MOV3, MOV2 = 0xE3A00003, 0xE3A00002
LV32 = [([51], [(0x10, 1276), (0x28, 1268), (0xE0, 0)]),
        ([1481], [(0x1C, 2), (0x28, 422), (0x88, 4), (0x8C, 4)]),
        ([1516], [(0x1C, 2), (0x28, 906), (0x88, 4), (0x8C, 2)]),
        ([1551], [(0x10, 1290), (0x1C, 2), (0x28, 1280), (0xD0, 1687), (0xE0, 0)]),
        ([1586], [(0x10, 1276), (0x1C, 2), (0x28, 1266), (0xD0, 1706)]),
        ([1621, 1656, 1691, 1726], [(0x1C, 2), (0x28, 1266)])]


def cells():
    """[(address, new value)] for the LV32 canvas fields"""
    import canvas_compare as C
    img = open(os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'MAIN_c0000000.bin'), 'rb').read()
    word = lambda a: struct.unpack_from('<I', img, a - 0xC0000000)[0]    # noqa: E731
    col = C.columns(img, C.FPL['builder'])
    out = []
    for pids, fields in LV32:
        for p in pids:
            row = word(C.FPL['mapping'] + 4 * p)
            out += [(col[o] + 4 * row, v) for o, v in fields]
    return out


def main():
    cmd = sys.argv[1]
    cs = cells()
    if cmd == 'show':
        print('aspect sites', [hex(rd(a)[0]) for a in ASPECT_SITES])
        print('LV32 cells', sum(rd(a)[0] == v for a, v in cs), 'of', len(cs), 'set')
        return
    if cmd == 'undo':
        for a, v in json.load(open(STATE)):
            setw(a, v)
        flush()
        print('restored; aspect sites', [hex(rd(a)[0]) for a in ASPECT_SITES])
        return
    cur = [rd(a)[0] for a in ASPECT_SITES]
    if MOV2 in cur:
        raise SystemExit('already set (undo first)')
    # stock `mov r0, #3`, or the RES-Custom core's `b aspect` hooks (it answers 2 only for its own
    # rows): either way kept for undo, and replaced by `mov r0, #2` while set
    undo = list(zip(ASPECT_SITES, cur)) + [(a, rd(a)[0]) for a, _ in cs]
    json.dump(undo, open(STATE, 'w'))
    for a, v in cs:
        setw(a, v)
    flush()
    for a in ASPECT_SITES:
        setw(a, MOV2)
    flush()
    print('aspect sites', [hex(rd(a)[0]) for a in ASPECT_SITES], f'; {len(cs)} LV32 cells set')


if __name__ == '__main__':
    main()
