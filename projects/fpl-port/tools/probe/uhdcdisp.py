"""UHDC in MOV at 48 / 50 / 59.94: the live view freezes during the take (RAM only; card r39 core).
show | read W | prev W H | undo

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 uhdcdisp.py show

Set up in live view (UHDC, MOV, 59.94), then switch the frame rate away and back (the canvas and
the pools are taken when the mode is picked), then record.  One experiment at a time; `undo` first.

read W   route 1 (the read cut at the front): the core's UHDC MOV canvas pair (0xF4, 6288) of the
         FHD-key group (pids 181 / 216 / 251, condition 3: S body, found by its header {3 << 16 | 3, 15,
         181, 216, 251}) -> W (3856: the raster's width).  The display box disp0 +0x08 is
         (read / binning - 1) * 1024 / scale + 1 - 16 (0xC01BA608): 6272 -> ~3840.  No canvas column
         holds a read offset (the stock 2.48x crop steps p119.. differ from p101 only in read / resize /
         +0xA4 / scale): whether a canvas read narrower than mode 196's 6288 output is taken from the
         centre or the left edge is NOT known -- watch the framing (sensorwin.py's narrower SENSOR read,
         A001_210, kept the left edge).
prev W H the take's preview: the FHD key's preview pool entries {640, 360, fmt 3, x4, 307200} at
         0xC2F31298 + 0x2C i (fmt 3 = w * h * 4 / 3 bytes) -> W x H (1280 720: 3x below the 3840x2160
         display source, as stock FHD's 1920 -> 640; now 6x).  These table entries may also be wired
         to live-view paths at boot (A001_272's lesson): watch live view before recording, too.
"""
import json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'uhdcdisp.json')
DISP0 = 0xC302439C                          # the display-path record (0x58 per path)
PATH0 = 0xC31DD978                          # the image path's slot 0 (0x1B0)
POOL = 0xC2F31298                           # {w, h, x, y, w, h, fmt, count, bytes, 1, bank} x 0x2C
GROUP = [0x00030003, 15, 181, 216, 251]     # UHDC's FHD-key MOV standby group header (r39)


def heap():
    a, b = 0xC5000000, 0xC5800000
    P.mem_caps(refresh=True)
    flush()
    P.mem_window(0, a - 0x80000000, b - a, 1)
    data = b''.join(P.mem_read(p - 0x80000000, min(8 << 20, b - p)) for p in range(a, b, 8 << 20))
    return a, struct.unpack(f'<{len(data) // 4}I', data)


def group_read():
    """the address of the FHD group's (0xF4, value) pair's value"""
    base, w = heap()
    hits = [i for i in range(len(w) - 40) if list(w[i:i + 5]) == GROUP]
    if len(hits) != 1:
        raise SystemExit(f'{len(hits)} UHDC FHD groups found (r39 core, UHDC.RCD a25e2786 on the card?)')
    i = hits[0] + 5
    for k in range(15):
        if w[i + 2 * k] == 0xF4:
            return base + 4 * (i + 2 * k + 1), w[i + 2 * k + 1]
    raise SystemExit('no 0xF4 pair in the group')


def pool_prev():
    out = []
    for i in range(18):
        e = rd(POOL + 0x2C * i, 11)
        if e[0] == e[4] == 640 and e[1] == e[5] == 360 and e[6] == 3 and e[7] == 4:
            out.append((POOL + 0x2C * i, e))
    return out


def show():
    d = rd(DISP0, 16)
    print('disp0 +0x08/+0x0C box', d[2:4], '+0x18/+0x1C source', d[6:8], '+0x2C/+0x30 window', d[11:13],
          '+0x34/+0x38', d[13:15])
    p = rd(PATH0, 0x50 // 4)
    print('path0 +0x1C/+0x20 resize', p[7:9], '+0x28/+0x2C raster', p[10:12], '+0x44/+0x48 read', p[17:19])
    for i in range(18):
        print(f'pool {0x2C * i:#5x}', rd(POOL + 0x2C * i, 11))


def main():
    cmd = sys.argv[1]
    if cmd == 'show':
        return show()
    if cmd == 'undo':
        for a, v in json.load(open(STATE)):
            setw(a, v)
        flush()
        os.remove(STATE)
        return show()
    if os.path.exists(STATE):
        raise SystemExit('an experiment is in: undo first')
    if cmd == 'read':
        a, old = group_read()
        assert old == 6288, f'the group reads {old}, not 6288'
        undo, writes = [(a, old)], [(a, int(sys.argv[2]))]
    elif cmd == 'prev':
        w, h = int(sys.argv[2]), int(sys.argv[3])
        undo, writes = [], []
        for a, e in pool_prev():
            assert e[8] == 640 * 360 * 4 // 3, e
            for k, v in ((0, w), (1, h), (4, w), (5, h), (8, w * h * 4 // 3)):
                writes.append((a + 4 * k, v))
                undo.append((a + 4 * k, e[k]))
        if not writes:
            raise SystemExit('no 640x360 fmt-3 x4 pool entry (sizes are filled at run time: in live view?)')
    else:
        raise SystemExit(__doc__)
    json.dump(undo, open(STATE, 'w'))
    for a, v in writes:
        setw(a, v)
    flush()
    print(f'{len(writes)} words written; switch the frame rate away and back, then record')
    show()


if __name__ == '__main__':
    main()
