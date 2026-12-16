"""Watch the display-side structures through a tap-to-focus during a take (read only).

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 tapwatch.py LOG [SECONDS]

Like movwatch.py, but only the live-view / display blocks, and a failed read is logged and retried
(the shell drops reads under recording load), so the log covers the whole take.
"""
import sys, time
from recdiag import rd

BLOCKS = {'disp0': (0xC302439C, 16), 'disp1': (0xC30243DC, 16), 'scalerA': (0xC3414744, 12),
          'scalerB': (0xC3414B58, 12), 'planner': (0xC375E208, 0x40), 'recjob': (0xC358E940, 2)}


def main():
    out = open(sys.argv[1], 'w')
    end = time.time() + (float(sys.argv[2]) if len(sys.argv) > 2 else 120)
    t0, last = time.time(), {}
    while time.time() < end:
        for k, (a, n) in BLOCKS.items():
            try:
                v = rd(a, n)
            except SystemExit:
                out.write(f'{time.time() - t0:8.3f} read failed: {k}\n')
                continue
            if k not in last:
                out.write(f'{time.time() - t0:8.3f} {k} {a:#x}: {v}\n')
            elif v != last[k]:
                out.write(f'{time.time() - t0:8.3f} {k}: {[(hex(4 * i), x, y) for i, (x, y) in enumerate(zip(last[k], v)) if x != y]}\n')
            last[k] = v
        out.flush()


if __name__ == '__main__':
    main()
