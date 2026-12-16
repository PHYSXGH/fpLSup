"""Grow the movie decoder's per-row work buffers to 160 macroblock rows (RAM only).  set | undo | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 decbuf.py set

MOV_CUSTOM_RES.md ("In-camera playback"): with the playback size table's 3840x2560 entry (count 4)
A001_298 plays, but parts of the picture stick for 0.5-1 s (until the next I-frame: references read
wrong data). The decoder setup 0xC070F678 lays out work buffers from fixed sizes (movw / movt r2
pairs, Thumb): +0x74 0x33A2C0 = 141 x 24,000 (240 macroblocks x 100 B a row: up to 2256 lines),
+0xDC 0x34BE00 = 144 x 24,000 (2304 lines; mode 3 uses it for +0x74 too), +0x6C 0xAFC800 (144 x 80,000
or 160 x 72,000). 3840x2560 is 160 rows. This sets +0x74 / +0xDC to 160 x 24,000 = 0x3A9800 and +0x6C
to 160 x 80,000 = 0xC35000 -- only larger, ~2.5 MB more of the work area (from 0x5A301000), for every
size. The setup reads them each time playback starts.
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from recdiag import rd, setw, flush

SITES = {   # address of the movw r2 / movt r2 pair: (stock value, new value)
    0xC070F888: (0xAFC800, 0xC35000),    # +0x6C
    0xC070F8B4: (0x34BE00, 0x3A9800),    # +0xDC
    0xC070F8E8: (0x33A2C0, 0x3A9800),    # +0x74
}


def pair(v):
    """the two words of `movw r2, #lo; movt r2, #hi` (Thumb-2, r2)"""
    def enc(op, imm):                    # op 0xF240 movw, 0xF2C0 movt
        hw1 = op | ((imm >> 12) & 0xF) | (((imm >> 11) & 1) << 10)
        hw2 = (((imm >> 8) & 7) << 12) | (2 << 8) | (imm & 0xFF)
        return hw1 | hw2 << 16
    return enc(0xF240, v & 0xFFFF), enc(0xF2C0, v >> 16)


def main():
    cmd = sys.argv[1]
    for a, (old, new) in SITES.items():
        cur = rd(a, 2)
        state = 'stock' if cur == list(pair(old)) else 'set' if cur == list(pair(new)) else 'OTHER'
        if cmd == 'show':
            print(f'{a:#x}: {state}')
            continue
        want = pair(new if cmd == 'set' else old)
        if state == 'OTHER':
            raise SystemExit(f'{a:#x}: unexpected {[hex(x) for x in cur]}')
        setw(a, want[0])
        setw(a + 4, want[1])
    if cmd != 'show':
        flush()
        print(cmd, {hex(a): [hex(x) for x in rd(a, 2)] for a in SITES})


if __name__ == '__main__':
    main()
