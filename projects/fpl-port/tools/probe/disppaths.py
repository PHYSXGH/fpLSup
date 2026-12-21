"""The display's two paths during a take: where the live view's source comes from (RAM only).
show | watch [S] | flag PATH 0|1 | undo

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 disppaths.py show

Static (fp L, Thumb; RESCUSTOM_PORT.md "UHDC 48-59.94 live view"): the display record of path p,
0xC302439C + 0x58 p, is rebuilt by 0xC01BA608(p) (callers pass p = 0 or 1: 0xC01BF6B8, 0xC01BFE04 ..):
  +0x08/+0x0C box, +0x10/+0x14 FLOATS (scales, vstr 0xC01BAC90 / 0xC01BACAC; read as floats at
  0xC01BB7B6 / 0xC01BB7CE -- not buffer addresses), +0x18/+0x1C the source size from 0xC01D2A68(p):
    the display object 0xC31DF1E8 + 0x6EC p: +0x588/+0x58C while the image path slot's flag
    0xC31DD978 + 0x1B0 p +0xA8 is set (0xC01D0658), else +0x324/+0x328 (the live-view plane, 1620x911);
    +0x588/+0x58C are written by 0xC01CFAEE / 0xC01CFB0A from the path slot's +0xB8/+0xBC, which
    0xC01CE318 copies from a struct filled at 0xC01CC922 from 0xC01D0700(p) = the settings block
    0xC31DDCD8 + 0xA88 p +0xA64/+0xA68 (its writer untraced).
  +0x2C/+0x30 the window, +0x34/+0x38 its offsets.
show / watch print both paths' words (watch: every S seconds until the shell stops: start it in live
view, then record).  flag PATH V writes that path slot's +0xA8 (the record-source switch) -- an
experiment (undo restores it): if it sticks during a take, the display takes the live-view plane's
size instead of the encoder frames'; it may be rewritten at record start (write it after the take
started) and the buffer the display reads is NOT known to follow it.
"""
import json, os, struct, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'disppaths.json')
DISP, PATH, DOBJ, SETB = 0xC302439C, 0xC31DD978, 0xC31DF1E8, 0xC31DDCD8


def f32(x):
    return round(struct.unpack('<f', struct.pack('<I', x))[0], 4)


def show():
    for p in (0, 1):
        d = rd(DISP + 0x58 * p, 0x58 // 4)
        s = rd(PATH + 0x1B0 * p + 0xA8, 8)
        o = DOBJ + 0x6EC * p
        print(f'path {p}: disp box {d[2]}x{d[3]} scale {f32(d[4])},{f32(d[5])} source {d[6]}x{d[7]} '
              f'window {d[11]}x{d[12]} @ {d[13]},{d[14]} | slot +0xA8 {s[0]:#x} +0xB8 {s[4]}x{s[5]} '
              f'+0xC0 {s[6]}x{s[7]} | dobj +0x324 {rd(o + 0x324, 2)} +0x588 {rd(o + 0x588, 3)} '
              f'+0x4C4 {rd(o + 0x4C4, 3)} | set +0xA64 {rd(SETB + 0xA88 * p + 0xA64, 2)}')


def main():
    cmd = sys.argv[1]
    if cmd == 'show':
        return show()
    if cmd == 'watch':
        dt = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
        while True:
            print(time.strftime('%H:%M:%S'))
            show()
            time.sleep(dt)
    if cmd == 'undo':
        for a, v in json.load(open(STATE)):
            setw(a, v)
        flush()
        os.remove(STATE)
        return show()
    if cmd == 'flag':
        p, v = int(sys.argv[2]), int(sys.argv[3])
        a = PATH + 0x1B0 * p + 0xA8
        if not os.path.exists(STATE):
            json.dump([(a, rd(a)[0])], open(STATE, 'w'))
        setw(a, v)
        flush()
        return show()
    raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
