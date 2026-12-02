"""Turn the firmware's assert into a logged no-op (RAM only).  install | read | remove

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 assertlog.py CMD

0xC0011100 (r0 = source file name, r1 = line) halts the camera on a failed check. Its first word
(push {r4, r5, lr}) becomes a branch to a stub that appends {file, line, lr} to a 16-entry ring
and RETURNS -- the camera carries on past the failed check (diagnosis only: what comes after an
assert was not meant to run), so the USB shell stays up and `read` shows which check failed.
"""
import json, os, sys
import putfile as P, cave
from recdiag import rd, setw, flush

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'assertlog.json')
FN = 0xC0011100
FN_W0 = 0xE92D4030                      # push {r4, r5, lr}
NREC = 16


def stub_words(base, rec):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    src = f"""
        push {{r2, r3}}
        ldr r3, lit_rec
        ldr r2, [r3]
        add r2, r2, #1
        str r2, [r3]
        and r2, r2, #{NREC - 1}
        add r2, r3, r2, lsl #4
        str r0, [r2, #4]
        str r1, [r2, #8]
        str lr, [r2, #12]
        pop {{r2, r3}}
        bx lr
    lit_rec: .word {rec}
    """
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)
    b = bytes(enc)
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


def install():
    if rd(FN)[0] != FN_W0:
        raise SystemExit(f'{FN:#x} holds {rd(FN)[0]:#x}: not the stock push (installed already?)')
    n = len(stub_words(0, 0))
    base = cave.claim('assertlog', 4 * n + 4 + 16 * NREC)
    rec = base + 4 * n
    for i in range((4 + 16 * NREC) // 4):
        setw(rec + 4 * i, 0)
    for i, x in enumerate(stub_words(base, rec)):
        setw(base + 4 * i, x)
    flush()
    setw(FN, 0xEA000000 | (((base - (FN + 8)) >> 2) & 0xFFFFFF))
    flush()
    json.dump({'rec': rec}, open(STATE, 'w'))
    print(f'installed: stub {base:#x}, ring {rec:#x}')


def cstr(a):
    if not 0xC0000000 <= a < 0xC8000000:
        return f'<{a:#x}>'
    words = rd(a & ~3, 24)
    b = b''.join(w.to_bytes(4, 'little') for w in words)[a & 3:]
    return b.split(b'\0')[0].decode('latin1')


def read():
    rec = json.load(open(STATE))['rec']
    r = rd(rec, 1 + 4 * NREC)
    n = r[0]
    print(f'{n} failed checks')
    for k in range(max(0, n - NREC), n):
        j = 1 + 4 * ((k + 1) & (NREC - 1))
        f, line, lr, _ = r[j:j + 4]
        print(f'  #{k + 1:4d}  line {line:5d} ({line:#x})  from {lr - 4:#010x}  {cstr(f)}')


def remove():
    setw(FN, FN_W0)
    flush()
    print('restored', hex(rd(FN)[0]))


if __name__ == '__main__':
    {'install': install, 'read': read, 'remove': remove}[sys.argv[1]]()
