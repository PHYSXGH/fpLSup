"""MOV UHD 29.97 on the full-height binned readout: a real 3:2 picture for 3840x2560 (RAM only).
set | undo | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 mov32.py set

MOV UHD 29.97's picker entry (crop step 1.00, the MOV table +0x30: 0xC0CBE804 {3, p101, mode 155,
"UHD29_97FPS"}) reads sensor mode 155, the 2x2-binned 4784x2700 16:9 band. Mode 3 is the same binned
read at full height, 4784x3190, and runs at 29.97 natively (RESCUSTOM_PORT.md: OG48K's 29.97 solves
to exactly mode 3). p101 already reads binned (+0xF4 4784, scale 2.0, horizontal resize 1269 ->
3856); it gets the 3190-line read (+0xF8) and a 3856x2570 buffer / 3840x2560 picture (+0x0C/+0x10,
+0x20/+0x28, +0xD8/+0xE0; the vertical 3190 -> 2570 is the horizontal 1.24x).
The movie size itself (rows, settings, size tables) is movsrc.py / movsize.py --keep-canvas.
The picker reads the entry when the mode is picked: change the frame rate away and back after `set`.
"""
import json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'mov32.json')
ENTRY = 0xC0CBE804                     # {3, 101, 155, "UHD29_97FPS"*}
PID = 101
CANVAS = {0x0C: 3856, 0x10: 2570, 0x20: 3840, 0x28: 2560, 0xD8: 3856, 0xE0: 2570, 0xF8: 3190}
STOCK = {0x0C: 3856, 0x10: 2170, 0x20: 3840, 0x28: 2160, 0xD8: 3856, 0xE0: 2170, 0xF8: 2700}


def cols():
    import canvas_compare as C
    img = open(os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'MAIN_c0000000.bin'), 'rb').read()
    word = lambda a: struct.unpack_from('<I', img, a - 0xC0000000)[0]    # noqa: E731
    c = C.columns(img, C.FPL['builder'])
    m = word(C.FPL['mapping'] + 4 * PID)
    return {o: c[o] + 4 * m for o in CANVAS}


def show(c):
    print('entry', rd(ENTRY, 3), 'p101', {hex(o): rd(a)[0] for o, a in c.items()})


def main():
    c = cols()
    cmd = sys.argv[1]
    if cmd == 'show':
        return show(c)
    if cmd == 'undo':
        for a, v in json.load(open(STATE)):
            setw(a, v)
        flush()
        return show(c)
    e = rd(ENTRY, 3)
    assert e == [3, PID, 155], f'entry not stock: {e}'
    cur = {o: rd(a)[0] for o, a in c.items()}
    assert cur == STOCK, f'p101 not stock: {cur}'
    undo = [(ENTRY + 8, 155)] + [(c[o], v) for o, v in STOCK.items()]
    json.dump(undo, open(STATE, 'w'))
    for o, v in CANVAS.items():
        setw(c[o], v)
    setw(ENTRY + 8, 3)
    flush()
    show(c)


if __name__ == '__main__':
    main()
