"""Set MOV UHD 24p GOP's frame size in RAM (MOV_CUSTOM_RES.md).  set W H | undo

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 movsize.py set 3808 1608 [--all] [--keep-canvas]

The encoder's frame size is the current movie settings' (+0x00/+0x04 and +0x1C/+0x20; the object
at [0xC3075194 + 0x5C], 0xC0021B20/B60): 0xC0389EC0 copies them into the recording job and looks
the bit-rate row up by them (0xC0388898: rows at 0xC0BC1C54, 9 words, {w, h, flag, rate, ...}).
The lookup ASSERTS when a row's width matches and its height does not -- so the row (here MOV UHD
24p GOP's, w at 0xC0BC1E70) and the settings change in one routine with interrupts off, run
through the shell's echo slot (recdiag.call). p141 (MOV UHD 24p GOP's profile) gets the same
picture first: buffer W+16 x H+10, active W x H, +0xD8/+0xE0 = the buffer.
Stay in the mode: a mode switch rewrites the settings (and the row stays changed -> assert).
"""
import json, os, struct, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, call, flush

STATE = os.path.join(HERE, 'movsize.json')
ROW_W = 0xC0BC1E70                     # MOV UHD 24p GOP: {3840, 2160, 0, 2, 2, ...}
ROW_STOCK = [3840, 2160, 0, 2, 2]
SETTINGS_PTR = 0xC3075194 + 0x5C
PID = 141


def p141_cols():
    import canvas_compare as C
    img = open(os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'MAIN_c0000000.bin'), 'rb').read()
    word = lambda a: struct.unpack_from('<I', img, a - 0xC0000000)[0]    # noqa: E731
    cols = C.columns(img, C.FPL['builder'])
    m = word(C.FPL['mapping'] + 4 * PID)
    return {o: cols[o] + 4 * m for o in (0x0C, 0x10, 0x20, 0x28, 0xD8, 0xE0)}


def routine(base, writes):
    """ARM: interrupts off, every (address, value) stored, interrupts back on"""
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    body = ''.join(f"""
        ldr r0, ={a}
        ldr r1, ={v}
        str r1, [r0]""" for a, v in writes)
    src = f"""
        mrs r12, cpsr
        cpsid if{body}
        msr cpsr_c, r12
        bx lr
        .ltorg
    """
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)
    b = bytes(enc) + b'\0' * (-len(enc) % 4)
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


GOP_UHD_ROWS = [0xC0BC1E28, 0xC0BC1E4C, 0xC0BC1E70, 0xC0BC1E94]   # 29.97 / 25 / 24 / 23.98


SIG = [3840, 2160, 4, 1, 1, 2, 0, 3840, 2160]      # the movie settings struct (MOV UHD 24p GOP)


def settings_copies():
    """every copy of the settings struct in 0xC2D00000..0xC4000000 (MEM1 read through the
    uncached alias after a cache clean): the live one and the five the record start may refresh
    it from (MOV_CUSTOM_RES.md, test 9)"""
    import numpy as np
    a, b = 0xC2D00000, 0xC4000000
    P.mem_caps(refresh=True)
    flush()
    P.mem_window(0, a - 0x80000000, b - a, 1)
    out = []
    for p in range(a, b, 8 << 20):
        n = min(8 << 20, b - p)
        w = np.frombuffer(P.mem_read(p - 0x80000000, n), dtype='<u4')
        for i in np.nonzero(w[:-9] == SIG[0])[0].tolist():
            if list(w[i:i + 9]) == SIG:
                out.append(p + 4 * i)
    return out


def table_writes(settings, w, h):
    """width 3840: every GOP UHD row's height (the lookup asserts on any 3840 row whose height
    differs); another width: the 24p row alone (nothing else has that width)"""
    rows = [(r + 4, h) for r in GOP_UHD_ROWS] if w == 3840 else [(ROW_W, w), (ROW_W + 4, h)]
    if isinstance(settings, int):
        settings = [settings]
    out = list(rows)
    for s in settings:
        out += [(s, w), (s + 4, h)]
        if rd(s + 0x1C, 2) == [3840, 2160]:  # the second pair is the movie size only sometimes:
            out += [(s + 0x1C, w), (s + 0x20, h)]   # 9520x6328 on some boots (camera 2026-12-02)
    return out


def apply(w, h, canvas, settings=None):
    settings = settings or rd(SETTINGS_PTR)[0]
    writes = table_writes(settings, w, h)
    n = len(routine(0xC0700000, writes))
    base = cave.claim(f'movsize{n}', 4 * n)
    for i, x in enumerate(routine(base, writes)):
        P.mem_set(base + 4 * i, x)
    for a, v in canvas.items():
        P.mem_set(a, v)
    flush()
    call(base)
    flush()
    return settings


def main():
    cols = p141_cols()
    if sys.argv[1] == 'set':
        w, h = int(sys.argv[2]), int(sys.argv[3])
        assert rd(ROW_W, 5) == ROW_STOCK, rd(ROW_W, 5)
        settings = rd(SETTINGS_PTR)[0]
        assert rd(settings, 2) == [3840, 2160], rd(settings, 9)
        stock = {o: rd(a)[0] for o, a in cols.items()}
        json.dump({'stock': stock, 'settings': settings}, open(STATE, 'w'))
        canvas = {cols[0x0C]: w + 16, cols[0x10]: h + 10, cols[0x20]: w, cols[0x28]: h,
                  cols[0xD8]: w + 16, cols[0xE0]: h + 10}
        if '--keep-canvas' in sys.argv:          # p141 stays 3840x2160: the scaler before the
            canvas = {}                          # encoder trims it (a 1608 picture got trimmed twice)
        copies = settings_copies() if '--all' in sys.argv else [settings]
        print('settings copies', [hex(c) for c in copies])
        json.dump({'stock': stock, 'settings': settings, 'copies': copies}, open(STATE, 'w'))
        apply(w, h, canvas, copies)
    else:
        st = json.load(open(STATE))
        settings = rd(SETTINGS_PTR)[0]
        writes = [(r + 4, 2160) for r in GOP_UHD_ROWS] + [(ROW_W, 3840)]
        for c in st.get('copies', [settings]):
            writes += [(c, 3840), (c + 4, 2160)]
            if rd(c + 0x1C)[0] == 3840:
                writes += [(c + 0x1C, 3840), (c + 0x20, 2160)]
        n = len(routine(0xC0700000, writes))
        base = cave.claim(f'movundo{n}', 4 * n)
        for i, x in enumerate(routine(base, writes)):
            P.mem_set(base + 4 * i, x)
        for o, v in st['stock'].items():
            P.mem_set(cols[int(o)], v)
        flush(); call(base); flush()
    s = rd(SETTINGS_PTR)[0]
    print('rows', [rd(r + 4)[0] for r in GOP_UHD_ROWS], 'row24', rd(ROW_W, 5), 'settings', hex(s), rd(s, 2), rd(s + 0x1C, 2),
          'p141', {hex(o): rd(a)[0] for o, a in cols.items()})


if __name__ == '__main__':
    main()
