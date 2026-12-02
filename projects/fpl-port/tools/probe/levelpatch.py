"""Write H.264 level 6.0 into the MOV header when the frame is too big for 5.1 (RAM only).
install | remove | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 levelpatch.py install

The encoder's SPS reaches the file only in the moov's avcC box (none in the mdat; A001_263). The
avcC writer 0xC071D828 copies 256 bytes from its stream info (r3 + 0x28: a 4-byte length, the SPS
NAL 0x67 profile compat level ..., the PPS) to its stack (0xC071D890: blx memcpy), then writes the
avcC's profile / compat / level bytes from that copy (+5/+6/+7) and the SPS itself (+4..): one byte
of the copy, +7, sets both. That blx goes to a stub instead: memcpy, then, if the copy is an SPS
with level_idc 51 and the live movie settings' frame ([0xC3075194 + 0x5C] +0/+4) has more than
36,864 macroblocks (level 5.1's MaxFS), level_idc 60 (level 6.0, MaxFS 139,264).
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'levelpatch.json')
SITE = 0xC071D890                      # blx memcpy (Thumb-2, 4 bytes) in the avcC writer
MEMCPY = 0xC001510C
SETTINGS_PTR = 0xC3075194 + 0x5C


def asm(src, base, thumb=False):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM, KS_MODE_THUMB
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_THUMB if thumb else KS_MODE_ARM).asm(src, base)
    b = bytes(enc) + b'\0' * (-len(enc) % 4)
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


def stub(base):
    return asm(f"""
        push {{r0, r1, r2, r3, r4, lr}}
        ldr r4, ={MEMCPY}
        blx r4
        pop {{r0, r1, r2, r3}}
        ldrb r1, [r0, #4]
        cmp r1, #0x67
        bne done
        ldrb r1, [r0, #7]
        cmp r1, #51
        bne done
        ldr r2, ={SETTINGS_PTR}
        ldr r2, [r2]
        ldr r1, [r2]
        ldr r3, [r2, #4]
        add r1, r1, #15
        lsr r1, r1, #4
        add r3, r3, #15
        lsr r3, r3, #4
        mul r1, r3, r1
        ldr r3, =36864
        cmp r1, r3
        ble done
        mov r1, #60
        strb r1, [r0, #7]
    done:
        pop {{r4, pc}}
        .ltorg
    """, base)


def site_word(target):
    w = asm(f'blx #{target:#x}', SITE, thumb=True)
    assert len(w) == 1
    return w[0]


def main():
    cmd = sys.argv[1]
    stock = site_word(MEMCPY)
    cur = rd(SITE)[0]
    if cmd == 'show':
        print(f'{SITE:#x}: {cur:#010x} ({"stock" if cur == stock else "patched"})')
        return
    if cmd == 'remove':
        setw(SITE, stock)
        flush()
        print('restored', hex(rd(SITE)[0]))
        return
    if cur != stock:
        raise SystemExit(f'{SITE:#x} holds {cur:#x}, not the stock blx memcpy {stock:#x}')
    n = len(stub(0xC0700000))
    base = cave.claim('levelpatch', 4 * n)
    assert base % 4 == 0
    for i, x in enumerate(stub(base)):
        setw(base + 4 * i, x)
    flush()
    setw(SITE, site_word(base))
    flush()
    json.dump({'stub': base}, open(STATE, 'w'))
    print(f'installed: stub {base:#x}, {SITE:#x} = {rd(SITE)[0]:#010x}')


if __name__ == '__main__':
    main()
