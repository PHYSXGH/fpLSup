"""Dump the frame planner's preview slot (0xC375E208 + 0x48: {id, base, w, h, x, y, w, h, fmt, count,
bytes, ..}) while a take runs, to see what the recording-time live view's buffers hold (read only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 lvgrab.py OUT.npz [SLOT_OFF]

SLOT_OFF: the slot's offset in the planner (default 0x48; 0x7C = the small one).
"""
import sys, time
import numpy as np
import putfile as P
from recdiag import rd, flush

PLANNER = 0xC375E208


def main():
    off = int(sys.argv[2], 16) if len(sys.argv) > 2 else 0x48
    s = rd(PLANNER + off, 14)
    sid, base, w, h, x, y, w2, h2, fmt, n, nbytes = s[:11]
    print('slot', dict(id=sid, base=hex(base), w=w, h=h, fmt=fmt, count=n, bytes=nbytes), flush=True)
    assert 0x40000000 <= base < 0xA0000000 and 0 < n <= 8 and 0 < nbytes < (16 << 20), s
    caps = P.mem_caps(refresh=True)
    flush()
    P.mem_window(0, base & ~0xFFF, ((base + n * nbytes + 0xFFF) & ~0xFFF) - (base & ~0xFFF), 1)
    bufs = []
    for i in range(n):
        d = b''
        while len(d) < nbytes:
            d += P.mem_read(base + i * nbytes + len(d), min(8 << 20, nbytes - len(d)))
        bufs.append(np.frombuffer(d, np.uint8))
    np.savez(sys.argv[1], bufs=np.stack(bufs), meta=np.array(s, dtype=np.uint64), t=time.time())
    print('saved', sys.argv[1], [int(np.unique(b[::997]).size) for b in bufs], flush=True)


if __name__ == '__main__':
    main()
