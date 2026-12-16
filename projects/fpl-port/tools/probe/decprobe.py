"""Log the movie player's decoder open (RAM only).  install | log | remove | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 decprobe.py install

MOV_CUSTOM_RES.md ("Playback", 2026-12-09): the decoder setup 0xC070F678(cfg, mode) fails (returns 1)
when the frame it needs -- 0xC071C888(w, h, 0) = ceil(w/16) ceil(h/16) x 512 bytes; 3840x2160
16,588,800, 3840x2560 19,660,800 -- is more than cfg+0x14, or the frames it needs more than cfg+0x10.
Normal playback (mode 0) gets its cfg from 0xC06B1318, which copies it out of a decoder object (r4:
+0x1C.. base / sizes, +0x34 count, +0x38 frame bytes, +0x3C / +0x40 w / h) and calls the setup's
wrapper with `blx 0xC070BDB8` at 0xC06B13E4. This sends that call to a stub that logs r4 and the 14
cfg words (r0 = sp+0x1C) into a ring, then tail-calls the wrapper (lr kept).
Camera (2026-12-09, A001_286, stock UHD): r4 0xC38D2A34, cfg {0x5A301000, frames 0x50801000,
0x57501000, 0x75F01000, 12, 0x7E9000, 1, 3840, 2160, 4, 0, ..}: 12 frames of 3840x2160 at the table's
flag 1 (x256). A 3840x2560 clip needs 0x960000 a frame -> the setup refuses. The stub now gives a
3840x2560 cfg 11 frames of 0x960000 (105.6 MB from 0x50801000, ends before 0x57501000); every other
size passes untouched (the log shows the cfg before the change).
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'decprobe.json')
SITE = 0xC06B13E4
SITE_STOCK = 0xFA016A73                  # blx #0xC070BDB8
TARGET = 0xC070BDB8                      # Thumb
RING = 4
WORDS = 14
REC = 1 + WORDS


def asm(src, base):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)
    b = bytes(enc)
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


def stub(base):
    def src(data):
        copy = '\n'.join(f'ldr r5, [r0, #{4 * k}]\nstr r5, [r3, #{4 + 4 * k}]' for k in range(WORDS))
        return f"""
        push {{r0, r1, r2, r3, r4, r5, ip, lr}}
        mov ip, r4
        ldr r4, ={data}
        ldr r2, [r4]
        and r3, r2, #{RING - 1}
        mov r5, #{4 * REC}
        mul r3, r3, r5
        add r3, r3, r4
        add r3, r3, #4
        add r2, r2, #1
        str r2, [r4]
        str ip, [r3]
        {copy}
        ldr r2, [r0, #0x1c]
        ldr r3, ={3840}
        cmp r2, r3
        bne skip
        ldr r2, [r0, #0x20]
        ldr r3, ={2560}
        cmp r2, r3
        bne skip
        ldr r2, ={0x960000}
        str r2, [r0, #0x14]
        mov r2, #11
        str r2, [r0, #0x10]
    skip:
        pop {{r0, r1, r2, r3, r4, r5, ip, lr}}
        ldr ip, ={TARGET | 1}
        bx ip
        .ltorg
        """
    n = len(asm(src(0xC0700000), base))
    code = asm(src(base + 4 * n), base)
    assert len(code) == n
    return code + [0] + [0] * (RING * REC)


def data_at():
    base = json.load(open(STATE))['stub']
    return base + 4 * (len(stub(base)) - 1 - RING * REC)


def main():
    cmd = sys.argv[1]
    cur = rd(SITE)[0]
    if cmd == 'show':
        print(f'{SITE:#x}: {cur:#010x} ({"stock" if cur == SITE_STOCK else "patched"})')
        return
    if cmd == 'remove':
        setw(SITE, SITE_STOCK)
        flush()
        print('restored', hex(rd(SITE)[0]))
        return
    if cmd == 'log':
        d = data_at()
        n = rd(d)[0]
        ring = rd(d + 4, RING * REC)
        print(f'{n} calls; newest last (decoder object r4; cfg +0x00..+0x34):')
        for i in range(max(0, n - RING), n):
            r = ring[REC * (i % RING):REC * (i % RING) + REC]
            print(f'  #{i} r4 {r[0]:#x}:', [hex(x) if x > 0xFFFF else x for x in r[1:]])
        return
    if cur != SITE_STOCK:
        raise SystemExit(f'site not stock: {cur:#x} (remove first)')
    n = len(stub(0xC0700000))
    base = cave.claim(f'decprobe_{n}', 4 * n)
    for i, x in enumerate(stub(base)):
        setw(base + 4 * i, x)
    flush()
    w = asm(f'bl #{base:#x}', SITE)
    assert len(w) == 1
    setw(SITE, w[0])
    flush()
    json.dump({'stub': base}, open(STATE, 'w'))
    print(f'installed: stub {base:#x} ({n} words); site {rd(SITE)[0]:#x}')


if __name__ == '__main__':
    main()
