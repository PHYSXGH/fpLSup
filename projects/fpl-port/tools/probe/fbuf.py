"""Make the image pipeline's 3840x2160 frame-buffer pools taller (RAM only).  set H | undo | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 fbuf.py set 2560 [0x2c ...]

The pool table at 0xC2F31298 (built by the static constructor 0xC0438550 with the rectangle
helper 0xC02E9BD0): 0x2C-byte entries {w, h, x, y, w, h, format, count, bytes, 1, bank}, format 1
w*h bytes, format 0 w*h*2. The four 3840x2160 entries (+0x2C, +0xDC, +0x134, +0x1B8) get height H
(both rectangles) and the matching byte size. The recording memory starts at a different place in
UHD and FHD (dumps: 0x827E8000 / 0x80001000), so the pools look carved per mode -- a mode switch
after `set` is what would make them bigger, if the carving reads this table.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'fbuf.json')
TABLE = 0xC2F31298
UHD = (0x2C, 0xDC, 0x134, 0x1B8)


def show():
    for i in range(13):
        e = rd(TABLE + 0x2C * i, 11)
        print(f'{0x2C * i:#5x}', e)


def main():
    cmd = sys.argv[1]
    if cmd == 'show':
        return show()
    if cmd == 'undo':
        for a, v in json.load(open(STATE)):
            setw(a, v)
        flush()
        return show()
    h = int(sys.argv[2])
    undo, writes = [], []
    for o in [int(x, 16) for x in sys.argv[3:]] or UHD:      # set H [entry offsets]: only those
        assert o in UHD, hex(o)
        e = rd(TABLE + o, 11)
        assert e[0] == e[4] == 3840 and e[1] == e[5] == 2160, f'not stock (undo first): {e}'
        per_px = {1: 1, 0: 2}[e[6]]
        assert e[8] == e[0] * e[1] * per_px, e
        for k, v in ((1, h), (5, h), (8, 3840 * h * per_px)):
            writes.append((TABLE + o + 4 * k, v))
            undo.append((TABLE + o + 4 * k, e[k]))
    json.dump(undo, open(STATE, 'w'))
    for a, v in writes:
        setw(a, v)
    flush()
    show()


if __name__ == '__main__':
    main()
