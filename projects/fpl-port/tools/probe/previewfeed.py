"""Show the take's small preview on the LCD: display unit 3 on ISP output dev3's buffers (RAM / registers only).

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 previewfeed.py live | apply [--go] | undo | show

UHDC 48-59.94 takes freeze the LCD: unit 3 (kind E, line-synced) shows the encoder's frames, which look
compressed (camera 2026-12-22: high-entropy bytes, w x h x 1 B a frame), so no other kind can show them.
dev3's ring (0x30220240..) holds the take's preview, plain packed 4:2:2 (a real 1280x720 picture on card r40,
640x360 on r39).  `live` tells whether those buffers change; `apply` puts unit 3 in kind C on them, with their
size, and restarts the unit; dev0 / dev3 (what the camera writes) are not touched.  `undo` before stopping.
"""
import json, os, sys, time
import putfile as P
from recdiag import rd, flush

STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'previewfeed.json')
KINDS, LSYNC, ENABLE, CTL = 0x301902C0, 0x30190068, 0x30190000, 0x30190014
MODE, LATCH, PITCH, A0, A4, A8, AC = 0x30190058, 0x3019005C, 0x301901A0, 0x301901C0, 0x301901C4, 0x301901C8, 0x301901CC
SLOTS = [0x30190190, 0x30190194, 0x30190198, 0x3019019C, 0x30191100, 0x30191104]
PLANNER1 = 0xC375E208 + 0x4C                 # slot 1 {base, w, h, x, y, w, h, fmt, count, bytes, ..}


def one(a):
    return rd(a)[0]


def put(a, v):
    P.mem_set(a, v)
    flush()


def source():
    s = rd(PLANNER1, 10)
    w, h, fmt, n, nbytes = s[1], s[2], s[7], s[8], s[9]
    bufs = rd(0x30220240, 4)
    if (w, h) not in ((1280, 720), (640, 360)) or fmt != 0 or n != 4 or nbytes != 2 * w * h:
        raise SystemExit(f'preview slot is not the FHD route\'s: {s}')
    if any(b * 4 + 0x40000000 != s[0] + k * nbytes for k, b in enumerate(bufs)):
        raise SystemExit(f'dev3 ring {[hex(b) for b in bufs]} is not the preview slot at {s[0]:#x}')
    return w, h, bufs


def restart():
    put(LATCH, one(LATCH) | 1 << 28)
    e, c = one(ENABLE), one(CTL)
    put(ENABLE, e & ~0x10)
    put(CTL, c & ~0x10000)
    time.sleep(0.05)
    put(CTL, c | 0x10000)
    put(ENABLE, e | 0x10)


def show():
    print(f'kinds {one(KINDS):#x} lsync {one(LSYNC):#x} active mode {one(0x30192018):#x} pitch {one(PITCH):#x} '
          f'A8 {one(A8):#x} AC {one(AC):#x} scan {one(0x30192024):#x} slots', [hex(one(a)) for a in SLOTS])


def live():
    w, h, bufs = source()
    def snap():
        return [sum((rd(b * 4 + 0x40000000 + r * 2 * w + w // 2 * 2, 8) for r in (h // 5, h // 2, 4 * h // 5)), [])
                for b in bufs]
    p = snap()
    for _ in range(4):
        flush()
        time.sleep(0.2)
        q = snap()
        print('changed words of 24 per buffer', [sum(x != y for x, y in zip(a, b)) for a, b in zip(p, q)])
        p = q


def main():
    cmd = sys.argv[1]
    if cmd == 'show':
        return show()
    if cmd == 'live':
        return live()
    if cmd == 'undo':
        for a, v in reversed(json.load(open(STATE))):
            put(a, v)
        restart()
        os.remove(STATE)
        return show()
    if os.path.exists(STATE):
        raise SystemExit('applied already: undo first (or delete the state file after a reboot)')
    w, h, bufs = source()
    kinds, a0, a4 = one(KINDS), one(A0), one(A4)
    if kinds >> 16 & 15 != 0xE or one(SLOTS[0]) != one(0x302200A4):
        raise SystemExit('unit 3 is not in the take state (kind E on the encoder buffers)')
    ow, oh = (a0 & 0xFFFF) + 1, a4 & 0xFFFF
    writes = [(KINDS, kinds & ~0xF0000 | 0xC0000), (LSYNC, 0x00100001)]
    writes += [(a, bufs[k % 4]) for k, a in enumerate(SLOTS)]
    writes += [(PITCH, w // 2), (A8, 1 << 28 | w * 1024 // ow), (AC, 1 << 28 | h * 1024 // oh)]
    print(f'preview {w}x{h} -> window {ow}x{oh}')
    for a, v in writes:
        print(f'  {a:#x}: {one(a):#x} -> {v:#x}')
    if '--go' not in sys.argv:
        return print('dry run: add --go')
    json.dump([[a, one(a)] for a, _ in writes], open(STATE, 'w'))
    for a, v in writes:
        put(a, v)
    restart()
    time.sleep(0.3)
    show()


if __name__ == '__main__':
    main()
