"""Sample the movie decoder's output frames while a clip plays (read only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 decgrab.py OUTDIR [ROW0 ROWS] [SECONDS]

MOV_CUSTOM_RES.md ("In-camera playback"): with the playback size table's 3840x2560 entry the clip
plays, but parts stick for 0.5-1 s. In the compact mode the table selects (flag 1) a decoded frame is
0x960000 = 3840 x 2560 bytes: 8-bit luma, one byte a pixel; the player keeps 10 of them from
0x50801000 (decprobe.py). This reads ROWS rows from ROW0 of every frame buffer, again and again, for
SECONDS, and saves each sample with its time -- offline they are matched to the PC decode of the clip
(clean) to see whether the decoder's own output has the stuck blocks or only the display does.
"""
import os, sys, time
import numpy as np
import putfile as P
from recdiag import flush

BASE, STEP, NFR, W = int(os.environ.get("DECGRAB_BASE", "0x75F01000"), 16), 0x960000, 10, 3840


def main():
    out = sys.argv[1]
    row0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1200
    rows = int(sys.argv[3]) if len(sys.argv) > 3 else 64
    secs = float(sys.argv[4]) if len(sys.argv) > 4 else 15
    os.makedirs(out, exist_ok=True)
    P.mem_caps(refresh=True)
    flush()
    P.mem_window(0, BASE, NFR * STEP, 1)
    t0 = time.time()
    k = 0
    while time.time() - t0 < secs:
        for f in range(NFR):
            a = BASE + f * STEP + row0 * W
            t = time.time() - t0
            d = P.mem_read(a, rows * W)
            np.save(os.path.join(out, f'{k:05d}_f{f}_{t:.3f}.npy'), np.frombuffer(d, np.uint8).reshape(rows, W))
            k += 1
    print(k, 'samples')


if __name__ == '__main__':
    main()
