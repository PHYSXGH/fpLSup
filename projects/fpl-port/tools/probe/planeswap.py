"""Feed the take's display from the preview slot instead of the encoder frames (RAM only).
install | on | off | mode 0|1|2|3 | log | remove | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 planeswap.py install

Static (fp L, 2026-12-18; RESCUSTOM_PORT.md "UHDC 48-59.94 live view"): MovSigProcess's display set-up
0xC0429B28 (called from 0xC0428CD0 at 0xC0428DFC; asserts name src/library/SigProcess/src/
MovSigProcess.cpp) runs when live view starts and at record start / stop.  It turns the frame
planner's slots (0xC0437118(planner, i) = planner + 0x18 + 0x34 i: {base, w, h, x, y, w, h, fmt,
count, bytes, 1, bank, id}) into display planes with 0xC04288A8 (w / h from the slot's second
rectangle, count, buffers = base + k * bytes, format from its id via 0xC0428840) and hands them to
0xC01D3250(path 0, layer, plane): slot 0 -> layer 0 (display object 0xC31DF1E8 +0x320..: +0x324 /
+0x328 the size disppaths.py saw go 1620x911 -> the take's frame, +0x33C count, +0x340.. buffers),
slot 1 -> layer 1 (+0x394..), slot 2 -> layer 2.  During a take slot 0 is the encoder's frames
(UHDC 48 / 50 / 59.94 on the core's FHD pool rule: 3840x2160 x6) and slot 1 the take's preview
(640x360 x4; 1280x720 with the r40 core's rule).  So the live view shows the encoder frames, and a
3840x2160 plane at 48-59.94 freezes it (garbled: the fetch cannot keep up -- inferred).

This sends the slot-0 lookup of that set-up (0xC0429C74 `bl 0xC0437118`, r0 planner, r1 = 0) to a stub
that, when ON and slot 0 is {3840, 2160, .. x6} and slot 1 is 640 or 1280 wide (the FHD key's preview;
stock UHD's is 1920, never swapped), hands out slot 1 instead: layer 0 then shows the preview buffers.
It logs every call (the slot handed out, its w / h, swaps).  The encoder is untouched (it takes slot 0
from the planner itself).

Modes (`mode M`; `on` = 1): 1 slot 1 as it is; 2 a copy of slot 1 carrying slot 0's id word (+0x30:
layer 0's format flags as the encoder slot gives them, 0xC0428840 -> 0xC01D1A48 = settings 0xC31DDCD8 +0x20);
3 a copy of slot 0 (the encoder's buffers) with its second size pair 1920x1080 (layer 0 fetches a
quarter-size plane from the encoder buffers: a garbled but cheaper picture -- does the live view then
RUN?  tests the fetch-bandwidth reading).  The copies live in the stub's data (+32, 13 words).

Watch: disppaths.py show (dobj0 +0x324 should read the preview's size during the take), the live view
(running? framing / position right?), the clip (A001_*: 3840x2160 59.94 clean), stop.  Risks: the display
may crop the source by the window offsets of the 6272-wide box (wrong framing or garbage); layer 1 also
showing the same buffers; a freeze at record start (battery pull).  Off / remove before stock tests.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'planeswap.json')
SITE = 0xC0429C74                       # bl 0xC0437118 (slot 0) in MovSigProcess's set-up 0xC0429B28
SLOT = 0xC0437118                       # (planner, i) -> planner + 0x18 + 0x34 i


def asm(src, base):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)
    b = bytes(enc)
    assert len(b) % 4 == 0
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


def stub(base, on=0):
    """code, then data: +0 ON, +4 calls, +8 last slot handed out, +12 / +16 its w / h, +20 swaps,
    +24 / +28 slot 1's w / h seen"""
    def src(data):
        return f"""
        push {{r0, r1, r4, r5, r6, lr}}
        ldr r4, ={data}
        ldr r2, [r4, #4]
        add r2, r2, #1
        str r2, [r4, #4]
        mov r5, #0
        add r6, r0, #0x18
        ldr r2, [r6, #0x38]
        str r2, [r4, #24]
        ldr r2, [r6, #0x3c]
        str r2, [r4, #28]
        ldr ip, [r4]
        cmp ip, #0
        beq call
        cmp r1, #0
        bne call
        ldr r2, [r6, #4]
        ldr r3, ={3840}
        cmp r2, r3
        bne call
        ldr r2, [r6, #8]
        ldr r3, ={2160}
        cmp r2, r3
        bne call
        ldr r2, [r6, #0x20]
        cmp r2, #6
        bne call
        ldr r2, [r6, #0x38]
        cmp r2, #640
        beq swap
        ldr r3, ={1280}
        cmp r2, r3
        bne call
    swap:
        mov r5, #1
        cmp ip, #1
        moveq r1, #1
        beq call
        add r2, r4, #32
        cmp ip, #2
        addeq r3, r6, #0x34
        movne r3, r6
        ldr r0, [r3, #0]
        str r0, [r2, #0]
        ldr r0, [r3, #4]
        str r0, [r2, #4]
        ldr r0, [r3, #8]
        str r0, [r2, #8]
        ldr r0, [r3, #12]
        str r0, [r2, #12]
        ldr r0, [r3, #16]
        str r0, [r2, #16]
        ldr r0, [r3, #20]
        str r0, [r2, #20]
        ldr r0, [r3, #24]
        str r0, [r2, #24]
        ldr r0, [r3, #28]
        str r0, [r2, #28]
        ldr r0, [r3, #32]
        str r0, [r2, #32]
        ldr r0, [r3, #36]
        str r0, [r2, #36]
        ldr r0, [r3, #40]
        str r0, [r2, #40]
        ldr r0, [r3, #44]
        str r0, [r2, #44]
        ldr r0, [r3, #48]
        str r0, [r2, #48]
        cmp ip, #2
        ldreq r0, [r6, #0x30]
        streq r0, [r2, #0x30]
        ldrne r0, ={1920}
        strne r0, [r2, #0x14]
        ldrne r0, ={1080}
        strne r0, [r2, #0x18]
        mov r0, r2
        b logged
    call:
        bl {SLOT:#x}
    logged:
        str r0, [r4, #8]
        ldr r2, [r0, #4]
        str r2, [r4, #12]
        ldr r2, [r0, #8]
        str r2, [r4, #16]
        ldr r2, [r4, #20]
        add r2, r2, r5
        str r2, [r4, #20]
        add sp, sp, #8
        pop {{r4, r5, r6, pc}}
        .ltorg
        """
    n = len(asm(src(0xC0700000), base))
    code = asm(src(base + 4 * n), base)
    assert len(code) == n
    return code + [on, 0, 0, 0, 0, 0, 0, 0] + [0] * 13


def bl_word(site, target):
    w = asm(f'bl #{target:#x}', site)
    assert len(w) == 1
    return w[0]


def data_at():
    base = json.load(open(STATE))['stub']
    return base + 4 * (len(stub(base)) - 8 - 13)


def main():
    cmd = sys.argv[1]
    stock = bl_word(SITE, SLOT)
    cur = rd(SITE)[0]
    if cmd == 'show':
        print(f'{SITE:#x}: {cur:#010x} ({"stock" if cur == stock else "patched"})')
        return
    if cmd == 'remove':
        setw(SITE, stock)
        flush()
        print('restored', hex(rd(SITE)[0]))
        return
    if cmd in ('on', 'off', 'mode'):
        m = {'on': 1, 'off': 0}.get(cmd) if cmd != 'mode' else int(sys.argv[2])
        setw(data_at(), m)
        flush()
        print('mode', m)
        return
    if cmd == 'log':
        on, n, slot, w, h, swaps, w1, h1 = rd(data_at(), 8)
        print(f'ON {on}, {n} calls, {swaps} swaps; last: slot {slot:#x} {w}x{h}; slot 1 seen {w1}x{h1}')
        return
    if cmd != 'install':
        raise SystemExit(__doc__)
    if cur != stock:
        raise SystemExit(f'site holds {cur:#x}, not the stock bl {stock:#x} (remove first)')
    n = len(stub(0xC0700000))
    base = cave.claim(f'planeswap_{n}', 4 * n)
    assert base % 4 == 0
    for i, x in enumerate(stub(base)):
        setw(base + 4 * i, x)
    flush()
    setw(SITE, bl_word(SITE, base))
    flush()
    json.dump({'stub': base}, open(STATE, 'w'))
    print(f'installed (OFF): stub {base:#x} ({n} words); `on` before the take, record, `log`')


if __name__ == '__main__':
    main()
