"""Who writes display unit 3's source geometry during a take, and a lock that keeps one (RAM only).
install | lock VALUE | unlock | log | remove | show | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 unitlock.py install
    ... start the UHDC 59.94 take, `log` (who writes what), `lock 0xF00`, watch the screen + vddcount
    ... `unlock` BEFORE stopping the take (the stop's live-view set-up must not be dropped), `remove`

Static (fp L 3.02, 2026-12-21).  0xC00E4950(unit, A0, A4, A8, AC, [sp] .. ) is the only writer of a
display unit's register block (table 0xC2F0B460: A0 A4 A8 AC 84 80 88 8C; unit 3 = 0x301901C0..):
  +A0 = (out_w - 1) | out_x << 16        +A4 = out_h | out_y << 16
  +A8 = H step src_w * 1024 / out_w      +AC = V step src_h * 1024 / out_h   (bit 28 forced by the writer)
  +80 = source pitch in 32-bit words (buffer width * bpp / 32)
With out 1024x576: A8 = 0xF00 (3840x2160 take) / 0x654 (live view 1620x911) / 0x780 (stock FHD take).
Callers: 0xC00DCAC0 in the layer set-up 0xC00DBCD8 (return 0xC00DCAC5), and 0xC00DD61C in 0xC00DCDC8
(return 0xC00DD621), the unit-0 -> unit-3 mirror that 0xC00DBCD8 runs at 0xC00DCD8E.  0xC00DBCD8's own
return address sits at entry sp + 0x184 (direct path) / + 0x230 (mirror path): 0xC00DA519 / 0xC00DA559
(0xC00DA498 <- 0xC00E7428, peaking) or 0xC00E680D (0xC00E64D0 <- LCD thread / LayerIF / GUI).
The word on the other path is just stack (meaningless).

Hook: the entry word of 0xC00E4950 (push.w, word-aligned, checked against the image) -> stub.  For
r0 == 3 the stub logs {lr, r1 A0, r2 A4, r3 A8 (bit 31 = this write was skipped), [sp+8] = +80,
[sp+0x184], [sp+0x230]} into a 16-entry ring and counts the call; when LOCK != 0 and (r3 & 0x3FFF) !=
LOCK it returns r0 = 0 without writing anything and counts a skip.  Other units pass straight through.
Not a site of dispcount.py / upcount.py / vddcount.py.
"""
import json, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dispcount import image, hw32, t32, check_entry_word, BASE   # noqa: E402

STATE = os.path.join(HERE, 'unitlock.json')
SITE = 0xC00E4950
SEG = os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'SEG_c2f06a00.bin')
SEG_BASE = 0xC2F06A00
CODE = 112                             # bytes reserved for the stub code
HDR = 16                               # LOCK, calls, skips, pad
RING, ESZ = 16, 28                     # entries, bytes per entry (7 words)
FIELDS = ('lr', 'A0', 'A4', 'A8', '+80', 'sp+0x184', 'sp+0x230')
WHO = {0xC00DCAC5: 'direct 0xC00DBCD8', 0xC00DD621: 'mirror 0xC00DCDC8'}
OUTER = {0xC00DA519: '0xC00DA498 u0', 0xC00DA559: '0xC00DA498 u3', 0xC00E680D: '0xC00E64D0'}


def size():
    return CODE + HDR + RING * ESZ


def stub(base, w0):
    """Thumb-2 stub at base; data at base + CODE."""
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    data = base + CODE
    src = f"""
        cmp r0, #3
        bne pass
        push {{r4, r5, r6, r7}}
        movw r4, #{data & 0xFFFF}
        movt r4, #{data >> 16}
        ldr r5, [r4, #4]
        adds r5, #1
        str r5, [r4, #4]
        and r5, r5, #{RING - 1}
        rsb r7, r5, r5, lsl #3
        add.w r6, r4, #{HDR}
        add.w r6, r6, r7, lsl #2
        str.w lr, [r6]
        str r1, [r6, #4]
        str r2, [r6, #8]
        str r3, [r6, #12]
        ldr r7, [sp, #{16 + 8}]
        str r7, [r6, #16]
        ldr.w r7, [sp, #{16 + 0x184}]
        str r7, [r6, #20]
        ldr.w r7, [sp, #{16 + 0x230}]
        str r7, [r6, #24]
        ldr r5, [r4]
        cbz r5, keep
        ubfx r7, r3, #0, #14
        cmp r7, r5
        beq keep
        ldr r5, [r4, #8]
        adds r5, #1
        str r5, [r4, #8]
        orr r7, r3, #0x80000000
        str r7, [r6, #12]
        pop {{r4, r5, r6, r7}}
        movs r0, #0
        bx lr
    keep:
        pop {{r4, r5, r6, r7}}
    pass:
    """
    ks = Ks(KS_ARCH_ARM, KS_MODE_THUMB)
    code = bytes(ks.asm(src, base)[0])
    if len(code) % 4:
        code += b'\x00\xbf'
    code += struct.pack('<HH', w0 & 0xFFFF, w0 >> 16)
    b = t32('b', base + len(code), SITE + 4)
    code += struct.pack('<HH', b & 0xFFFF, b >> 16)
    assert len(code) <= CODE, len(code)
    code += b'\x00\xbf' * ((CODE - len(code)) // 2)
    return code


def blob(base, img):
    w0 = hw32(img, SITE)
    if not check_entry_word(w0) or w0 != 0x4DF0E92D:
        raise SystemExit(f'{SITE:#x}: {w0:#010x} is not the expected push.w')
    b = stub(base, w0) + bytes(HDR + RING * ESZ)
    assert len(b) == size() and size() <= 600
    return w0, t32('b', SITE, base), struct.unpack(f'<{len(b) // 4}I', b)


def cam():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import putfile as P, cave
    from recdiag import rd, setw, flush
    return P, cave, rd, setw, flush


def install():
    P, cave, rd, setw, flush = cam()
    if os.path.exists(STATE):
        raise SystemExit('unitlock.json exists: remove first')
    base = cave.claim('unitlock', size())
    w0, patch, words = blob(base, image())
    cur = rd(SITE)[0]
    if cur != w0:
        raise SystemExit(f'{SITE:#x} holds {cur:#010x}, image {w0:#010x} (hooked by someone else)')
    for i, x in enumerate(words):
        setw(base + 4 * i, x)
    flush()
    setw(SITE, patch)
    flush()
    json.dump({'base': base, 'data': base + CODE, 'w0': w0}, open(STATE, 'w'))
    print(f'installed: stub {base:#x}, data {base + CODE:#x} ({size()} B), lock off')


def setlock(v):
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    setw(st['data'], v & 0x3FFF)
    flush()
    print(f'LOCK = {rd(st["data"])[0]:#x}' + (' (off)' if not v else ''))


def log():
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    d = st['data']
    lock, calls, skips, _ = rd(d, 4)
    ring = rd(d + HDR, RING * ESZ // 4)
    print(f'LOCK {lock:#x}  unit-3 writes {calls}  skipped {skips}  hook '
          f'{"in" if rd(SITE)[0] != st["w0"] else "NOT"} place')
    n = min(calls, RING)
    for k in range(n):                     # oldest first
        j = (calls - n + 1 + k) % RING
        e = ring[7 * j:7 * j + 7]
        lr, a8 = e[0], e[3]
        outer = OUTER.get(e[5]) if lr == 0xC00DCAC5 else OUTER.get(e[6]) if lr == 0xC00DD621 else None
        print(f'  {WHO.get(lr, hex(lr)):18s} A0 {e[1]:#010x} A4 {e[2]:#010x} A8 {a8 & 0x3FFF:5d}'
              f'{" SKIPPED" if a8 >> 31 else "        "} +80 {e[4]:5d}  from {outer or "?"}'
              f'  [{e[5]:#x} {e[6]:#x}]')


def remove():
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    setw(st['data'], 0)                    # lock off first
    flush()
    setw(SITE, st['w0'])
    flush()
    os.remove(STATE)
    print(f'restored {SITE:#x} = {st["w0"]:#010x}')


def show():
    P, cave, rd, setw, flush = cam()
    cur, w0 = rd(SITE)[0], hw32(image(), SITE)
    print(f'{SITE:#x} {cur:#010x} {"stock" if cur == w0 else "PATCHED"}')


def selftest():
    """Under unicorn, 0xC00E4950 run to its return, unhooked vs hooked: pass-through (other unit,
    lock off, lock matching) leaves registers, stack and the unit registers as stock and logs unit 3
    only; a locked mismatch writes nothing, returns 0, keeps r1-r12 / sp, counts and marks the skip."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
    img, seg = image(), open(SEG, 'rb').read()
    base = 0xC072E000
    w0, patch, words = blob(base, img)
    data = base + CODE
    STACK, RET = 0xD0000000, 0xC0001234
    regs = [UC_ARM_REG_R0 + i for i in range(13)]

    def run(hooked, unit, a8, lock):
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        top = max(BASE + len(img), SEG_BASE + len(seg))
        mu.mem_map(BASE, (top - BASE + 0xFFFF) & ~0xFFFF)
        mu.mem_write(BASE, img)
        mu.mem_write(SEG_BASE, seg)
        mu.mem_map(0x30190000, 0x1000)
        mu.mem_write(0x30190000, bytes(range(256)) * 16)
        mu.mem_map(STACK - 0x10000, 0x20000)
        stk = struct.pack('<200I', *[0x5000 + i for i in range(200)])   # [sp+4k] = 0x5000 + k
        mu.mem_write(STACK, stk)
        if hooked:
            mu.mem_write(base, struct.pack(f'<{len(words)}I', *words))
            mu.mem_write(SITE, struct.pack('<I', patch))
            mu.mem_write(data, struct.pack('<3I', lock, 41, 7))
        for i, r in enumerate(regs):
            mu.reg_write(r, 0x11110000 + i)
        mu.reg_write(UC_ARM_REG_R0, unit)
        mu.reg_write(UC_ARM_REG_R0 + 3, a8)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, RET | 1)
        mu.emu_start(SITE | 1, RET, count=2000)
        out = [mu.reg_read(r) for r in regs] + [mu.reg_read(UC_ARM_REG_SP), mu.reg_read(UC_ARM_REG_PC)]
        return (out, bytes(mu.mem_read(STACK - 64, 64 + 800)), bytes(mu.mem_read(0x30190000, 0x1000)),
                struct.unpack('<3I', mu.mem_read(data, 12)) if hooked else None,
                struct.unpack(f'<{RING * 7}I', mu.mem_read(data + HDR, RING * ESZ)) if hooked else None)

    ok = True
    want_entry = (RET | 1, 0x11110001, 0x11110002, None, 0x5002, 0x5000 + 0x184 // 4, 0x5000 + 0x230 // 4)
    for label, unit, a8, lock, skip in (('unit 0, lock 0xF00', 0, 0x654, 0xF00, None),
                                        ('unit 3, lock off', 3, 0x654, 0, False),
                                        ('unit 3, lock matches', 3, 0xF00, 0xF00, False),
                                        ('unit 3, locked mismatch', 3, 0x654, 0xF00, True)):
        a_out, a_stk, a_hw, _, _ = run(False, unit, a8, lock)
        b_out, b_stk, b_hw, hdr, ring = run(True, unit, a8, lock)
        _, _, hw0, _, _ = run(False, 9, a8, lock)          # unit 9: the writer rejects, nothing written
        e = ring[7 * 10:7 * 10 + 7]                          # call 42 -> slot 42 & 15 = 10
        if skip is None:
            good = (a_out == b_out and a_stk[64:] == b_stk[64:] and a_hw == b_hw
                    and hdr == (lock, 41, 7) and not any(ring))
        elif not skip:
            good = (a_out == b_out and a_stk[64:] == b_stk[64:] and a_hw == b_hw and hdr == (lock, 42, 7)
                    and e == tuple(a8 if x is None else x for x in want_entry)
                    and not any(ring[:70] + ring[77:]))
        else:
            good = (b_out[0] == 0 and b_out[1:13] == [a8 if i == 3 else 0x11110000 + i for i in range(1, 13)]
                    and b_out[13] == STACK and b_out[14] == RET and b_hw == hw0 and a_hw != hw0
                    and a_stk[64:] == b_stk[64:] and hdr == (lock, 42, 8)
                    and e == tuple((a8 | 1 << 31) if x is None else x for x in want_entry))
        ok &= good
        print(f'{"ok  " if good else "FAIL"} {label}: r0 {b_out[0]:#x} pc {b_out[14]:#x} sp {b_out[13]:#x} '
              f'hdr {hdr} entry {[hex(x) for x in e]}')
    print(f'cave bytes {size()}')
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'install':
        install()
    elif cmd == 'lock':
        setlock(int(sys.argv[2], 0))
    elif cmd == 'unlock':
        setlock(0)
    elif cmd in ('log', 'remove', 'show'):
        {'log': log, 'remove': remove, 'show': show}[cmd]()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
