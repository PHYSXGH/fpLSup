"""RAM test: the record start's display rectangles (0xC06A2734 `add r1, r5, #0x1c`, then two
`bl 0xC02DEDC8` from the movie settings' second size pair) -- move that pair 3840x2160 -> 3840x2560
first, after the firmware has written it back.  install | remove.  OG4K-in-MOV only: no FLAG check,
so remove before stock takes.
"""
import json, os, sys
import putfile as P, cave
from recdiag import rd, setw, flush

SITE, STOCK = 0xC06A2734, 0xE285101C          # add r1, r5, #0x1c
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'rectpair.json')


def main():
    if sys.argv[1] == 'remove':
        setw(SITE, STOCK); flush(); print('restored', hex(rd(SITE)[0])); return
    if rd(SITE)[0] != STOCK:
        raise SystemExit(f'site holds {rd(SITE)[0]:#x}')
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    src = """
        add r1, r5, #0x1c
        ldr r0, [r1]
        cmp r0, #0xF00
        bxne lr
        ldr r0, [r1, #4]
        cmp r0, #0x870
        bxne lr
        mov r0, #0xA00
        str r0, [r1, #4]
        bx lr
    """
    n = len(Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, 0)[0]) // 4
    base = cave.claim('rectpair', 4 * n)
    b = bytes(Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)[0])
    for i in range(n):
        setw(base + 4 * i, int.from_bytes(b[4 * i:4 * i + 4], 'little'))
    flush()
    setw(SITE, 0xEB000000 | (((base - (SITE + 8)) >> 2) & 0xFFFFFF)); flush()
    json.dump({'base': base}, open(STATE, 'w'))
    print(f'stub {base:#x}, site {rd(SITE)[0]:#x}')


main()
