"""Watch the MOV record set-up's structures change, until the link dies (read only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 movwatch.py LOG

Re-reads a few small blocks as fast as the shell allows (CPU reads, no cache flush, no MEM1) and
logs each word that changes, with the time since the watcher started -- so a record start that
hangs the camera within ~0.15 s (MOV_CUSTOM_RES.md) still leaves its last state in the log.
Blocks: the movie settings, the recording job, the encoder's job settings (x2), the encoder sizes,
the scaler (x2), the display table entry 0 -- addresses from the stock record-start dumps -- and the
frame planner (0xC375E208: its copy of the pool entry the encoder's frames are carved by), the
recording job's frame fields (count, bytes), and the image path's slot 0 / buffer sizes / one
image-buffer record that stock takes switch to the recording profile at record start.
"""
import sys, time
import putfile as P

BLOCKS = {'settings': (0xC3074BA8, 12), 'copy1': (0xC31F6ABC, 9), 'copy2': (0xC35A9D88, 9),
          'copy3': (0xC39F7274, 9), 'copy4': (0xC3A36258, 9), 'copy5': (0xC3B0C7B4, 9), 'recjob': (0xC358E940, 24), 'encjobA': (0xC38D5E20, 20),
          'encjobB': (0xC38D69B4, 20), 'encsize': (0xC375E1A0, 40), 'scalerA': (0xC3414744, 12),
          'scalerB': (0xC3414B58, 12), 'disp0': (0xC302439C, 16),
          'planner': (0xC375E208, 0x40),   # 4 slots at +0x18 + 0x34 i: {base, the pool entry copied, id}
          'recframe': (0xC358E998, 8),     # region, region size, .., frame base, count, frame bytes
          'path0': (0xC31DD978, 0x6C),     # the image path's slot 0 (0x1B0 B; +0x44/+0x48 read size):
                                           # recording profile in stock / RES-Custom takes, live view's
                                           # in the 3:2 takes' dumps (2026-12-04)
          'recsizes': (0xC31DDAC0, 6),     # buffer sizes there (stock UHD 24p: 0x9F9930, 0x7F8008, 0x5C02B0)
          'img141': (0xC375E9D0, 12)}      # an image-buffer record (stock: 3840x2160 fmt 3 0x9F9930)
REC_FLAG = 0xC347ED4C + 0x157

try:                                       # framepatch.py's call log, when it is installed
    import json, os
    import framepatch
    _d = framepatch.data_at()
    BLOCKS['fpatch'] = (_d, 3 + 4 * framepatch.RING)
except (OSError, ValueError, KeyError, ImportError):
    pass


def main():
    out = open(sys.argv[1], 'w')
    t0 = time.time()
    last = {}
    log = lambda s: (out.write(s + '\n'), out.flush(), print(s, flush=True))   # noqa: E731
    while True:
        for name, (a, n) in list(BLOCKS.items()) + [('flag', (REC_FLAG & ~3, 1))]:
            try:
                v = P.mem_get(a, n)
            except Exception as e:                       # the link died: the last state is above
                log(f'{time.time() - t0:8.3f} link lost reading {name}: {e}')
                return
            if v is None or None in v:
                log(f'{time.time() - t0:8.3f} read failed: {name}')
                return
            old = last.get(name)
            if old != v:
                if old is None:
                    log(f'{time.time() - t0:8.3f} {name} {a:#x}: {v}')
                else:
                    ch = [(f'+{4 * i:#x}', o, x) for i, (o, x) in enumerate(zip(old, v)) if o != x]
                    log(f'{time.time() - t0:8.3f} {name}: {ch}')
                last[name] = v


if __name__ == '__main__':
    main()
