"""Watch the ISP's colour-shading registers through a take (read only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 shadwatch.py LOG [once]

MOV_CUSTOM_RES.md: the 3840x2560 band below ~92 % of the picture is the lens colour shading (gone
without a lens, 2026-12-04). The register blocks come from the fp L's ISP register map
(0xC019940A..: {register block, count} pairs, and the dump at 0xC0156AF0 that prints them under
their names): SHADING1 0x30113500 x 0x35, SHADING2 0x30113700 x 3, SHADING2_R / GR / GB / B
0x3011370C / 0x30113748 / 0x30113784 / 0x301137C0 x 15/15/15/16, and the blocks before them
(0x30113480 x 1, 0x30113494 x 6, 0x301134C0 x 14: RAW ZOOM and neighbours). Logs every word that
changes, with the time and the movie-recording flag, like movwatch.py. `once`: print them and quit.

Static trace (2026-12-09): SHADING2's four planes take 24 u16 values each, packed in pairs from a
parameter struct (0xC0101716..: a 1-D curve -- radial peripheral illumination, cannot make a
horizontal band); SHADING1 (53 words) is reset by 0xC0115358 (zeros, 0x08FC0000 at +0x10 / +0x50 /
+0x90) and enabled through +0 bit 0 / +4 bits 0-1 (0xC0196xxx); its geometry is written through
the generic block path -- read it here. The gains themselves: ctx+0x190, 2 x 32 x 32 u16, 512 = 1.0
(research/firmware/notes/cinemadng-header/HDR_PRODUCERS.md 2.3 / 2.5).
"""
import sys, time
import putfile as P

BLOCKS = {'r3480': (0x30113480, 1), 'r3494': (0x30113494, 6), 'r34c0': (0x301134C0, 14),
          'shading1': (0x30113500, 0x35), 'shading2': (0x30113700, 3),
          'sh2_r': (0x3011370C, 15), 'sh2_gr': (0x30113748, 15), 'sh2_gb': (0x30113784, 15),
          'sh2_b': (0x301137C0, 16),
          # the register shadows the firmware writes (0xC01993xx pairs each block with one; the
          # pipeline instance offsets are 0xC07D1AA4: 0, 0x30000): SHADING1 at +0x7B8, SHADING2 +0x88C
          'sh1_shadow0': (0x302107B8, 0x35), 'sh2_shadow0': (0x3021088C, 3 + 4 * 15),
          'sh1_shadow1': (0x302407B8, 0x35), 'sh2_shadow1': (0x3024088C, 3 + 4 * 15),
          'shading1_i1': (0x30143500, 0x35),
          # the lens colour-shading gain table, 2 planes x 32 x 32 u16 (512 = 1.0): found in the
          # 2026-12-04 RAM dumps by shape (smooth, centre 512, corners ~580 / ~480, differs per
          # take); a twin at 0xC48A1800. Row 0 of plane 0 only, to see when it is rewritten.
          'gain_row0': (0xC489F800, 16)}
REC_FLAG = 0xC347ED4C + 0x157


def fmt(v):
    return [hex(x) if x > 0xFFFF else x for x in v]


def main():
    once = len(sys.argv) > 2 and sys.argv[2] == 'once'
    out = open(sys.argv[1], 'w')
    t0 = time.time()
    last = {}
    log = lambda s: (out.write(s + '\n'), out.flush(), print(s, flush=True))   # noqa: E731
    while True:
        for name, (a, n) in list(BLOCKS.items()) + [('flag', (REC_FLAG & ~3, 1))]:
            try:
                v = P.mem_get(a, n)
            except Exception as e:
                log(f'{time.time() - t0:8.3f} link lost reading {name}: {e}')
                return
            if v is None or None in v:
                log(f'{time.time() - t0:8.3f} read failed: {name}')
                return
            old = last.get(name)
            if old != v:
                if old is None:
                    log(f'{time.time() - t0:8.3f} {name} {a:#x}: {fmt(v)}')
                else:
                    ch = [(f'+{4 * i:#x}', fmt([o])[0], fmt([x])[0]) for i, (o, x) in enumerate(zip(old, v)) if o != x]
                    log(f'{time.time() - t0:8.3f} {name}: {ch}')
                last[name] = v
        if once:
            return


if __name__ == '__main__':
    main()
