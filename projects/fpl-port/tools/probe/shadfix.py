"""Give the colour-shading grid the 3:2 picture's height while a take records (RAM / register shadow).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 shadfix.py LOG [ROWS4]

MOV_CUSTOM_RES.md ("the colour shading's grid size", 2026-12-09, shadwatch.py): at record start the
firmware writes each SHADING2 colour plane's first word in the register shadow (instance 0: plane
words at 0x3021088C + 0xC + 0x3C p) as rows / 4 << 16 | columns / 4 -- stock UHD 0x021F03C4 (543 x
964 = the 3856x2170 raster), the 3:2 set-up 0x134503C4 (0x1345: not 2570 / 4) -- once; live view's is
0x010F01E1 (1924x1084). This waits for the recording flag, then for the planes' word to leave live
view's value, writes ROWS4 << 16 | 964 to all four (default ROWS4 643 = ceil(2570 / 4)), and logs
the four words a few times after. The clip then shows whether the band goes from that moment on.
Only the shadow, only this take: the next record start writes it again.
"""
import sys, time
import putfile as P

SHADOW = 0x3021088C
PLANES = [SHADOW + 0xC + 0x3C * p for p in range(4)]
LIVE = 0x010F01E1
REC_FLAG = 0xC347ED4C + 0x157


def flag():
    w = P.mem_get(REC_FLAG & ~3, 1)[0]
    return (w >> (8 * (REC_FLAG & 3))) & 0xFF


def words():
    return [P.mem_get(a, 1)[0] for a in PLANES]


def main():
    out = open(sys.argv[1], 'w')
    rows4 = int(sys.argv[2]) if len(sys.argv) > 2 else 643
    want = rows4 << 16 | 964
    t0 = time.time()
    log = lambda s: (out.write(f'{time.time() - t0:8.3f} {s}\n'), out.flush(), print(s, flush=True))  # noqa: E731
    log(f'live view planes {[hex(w) for w in words()]}; will write {want:#x}')
    if flag():
        raise SystemExit('the recording flag is already set: stop recording first')
    while not flag():
        time.sleep(0.02)
    log('recording')
    while True:
        w = words()
        if all(x not in (LIVE, 0) for x in w):
            break
        time.sleep(0.01)
    log(f'firmware wrote {[hex(x) for x in w]}')
    for a in PLANES:
        P.mem_set(a, want)
    log(f'wrote {want:#x}: read back {[hex(x) for x in words()]}')
    for _ in range(20):
        time.sleep(0.15)
        log(f'planes {[hex(x) for x in words()]} flag {flag()}')


if __name__ == '__main__':
    main()
