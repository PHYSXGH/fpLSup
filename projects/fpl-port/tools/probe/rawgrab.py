"""Copy the MOV path's raw frames out of RAM while a movie records (read only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 rawgrab.py OUTDIR [DELAY]

The recording set-up keeps a ring of eight raw frames (descriptors 0xC358A440 + 0x660 i: +0x30/+0x34
w, h; +0x78 buffer, +0x7C bytes -- 3856x2570 at 1.25 bytes a pixel in the 3:2 set-up, 10-bit packed).
Before the take: reads the descriptors and opens MEM1 windows over the buffers. When the
movie-recording flag sets (+DELAY s, default 0.5): samples 64 KiB from the middle of every buffer
(fill = 0x00 / 0xFF only), then dumps in full the first buffer that holds a picture. 3840x2560 takes
lose the USB shell a few seconds in. 2026-12-04, first version: slots 0 and 1 held only fill.
"""
import json, os, sys, time
import numpy as np
import putfile as P
from recdiag import rd, flush

DESC = 0xC358A440
STRIDE = 0x660
REC_FLAG = 0xC347ED4C + 0x157
SAMPLE = 0x10000
KNOWN = (0x59215400, 0x59DE5C00, 0x80000400, 0x80BD0C00, 0x817A1400, 0x82371C00, 0x82F42400,
         0x83B12C00)                     # the 3:2 set-up's ring, the same in two takes (2026-12-04)


def flag():
    return (rd(REC_FLAG & ~3)[0] >> (8 * (REC_FLAG & 3))) & 0xFF


def descriptors():
    out = []
    for i in range(8):
        d = rd(DESC + STRIDE * i, 0x80 // 4)
        out.append({'w': d[0x30 // 4], 'h': d[0x34 // 4], 'buf': d[0x78 // 4], 'bytes': d[0x7C // 4]})
    return out


def windows(descs):
    """one MEM1 window per run of adjacent buffers (they come in two runs)"""
    spans = sorted((x['buf'] & ~0xFFF, (x['buf'] + x['bytes'] + 0xFFF) & ~0xFFF) for x in descs if x['buf'])
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1] + 0x1000:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    assert len(merged) <= 8, merged
    flush()
    for slot, (a, b) in enumerate(merged):
        P.mem_window(slot, a, b - a, 1)
    return merged


def main():
    out = sys.argv[1]
    delay = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5
    os.makedirs(out, exist_ok=True)
    caps = P.mem_caps(refresh=True)
    assert caps and caps['xfer'] >= (8 << 20), caps
    if flag():
        raise SystemExit('the recording flag is already set: stop recording first')
    descs = descriptors()                  # filled at record start; in live view they are 0
    if not all(x['buf'] and x['bytes'] for x in descs):
        descs = [{'w': 3856, 'h': 2570, 'buf': a, 'bytes': 0xBD0480} for a in KNOWN]
        print('descriptors empty: windows over the addresses of the 2026-12-04 takes', flush=True)
    print('windows', [(hex(a), hex(b)) for a, b in windows(descs)], flush=True)
    print('waiting for a recording ...', flush=True)
    while not flag():
        time.sleep(0.02)
    t0 = time.time()
    time.sleep(delay)
    now = descriptors()
    print('descriptors', [(hex(x['buf']), x['w'], x['h'], x['bytes']) for x in now], flush=True)
    if now != descs:
        print('descriptors differ from the windows' + (': re-opening' if all(x['buf'] for x in now) else ''), flush=True)
        if all(x['buf'] and x['bytes'] for x in now):
            descs = now
            windows(descs)
    stats = []
    for i, x in enumerate(descs):
        s = np.frombuffer(P.mem_read(x['buf'] + x['bytes'] // 2, SAMPLE), dtype=np.uint8)
        fill = int(np.count_nonzero((s == 0) | (s == 255)))
        stats.append({'i': i, 'distinct': len(np.unique(s)), 'fill': fill, 't': round(time.time() - t0, 2)})
        print('slot', stats[-1], flush=True)
    json.dump({'desc': descs, 'samples': stats}, open(os.path.join(out, 'desc.json'), 'w'))
    live = [s['i'] for s in stats if s['fill'] < SAMPLE // 2]
    if not live:
        print('no slot holds a picture', flush=True)
        return
    x = descs[live[0]]
    data = b''
    while len(data) < x['bytes']:
        data += P.mem_read(x['buf'] + len(data), min(8 << 20, x['bytes'] - len(data)))
    open(os.path.join(out, f'raw{live[0]}.bin'), 'wb').write(data)
    print(f'raw{live[0]}: {len(data)} B at {time.time() - t0:.2f}s; slots with a picture: {live}', flush=True)


if __name__ == '__main__':
    main()
