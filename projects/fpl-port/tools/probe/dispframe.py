"""Log every call of LV task C's frame handler and its abort, 32 per path (RAM only).
install | log [N] | watch [SECS] | remove | show | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 dispframe.py install
    ... log            (during the take: the last 32 calls, oldest first)
    ... remove

Static (fp L 3.02, 2026-12-18).  Task C = 0xC01C1250 (one function, two tasks: path r4 = 0 / 1 by
task id; a ring per path here).  Per frame:
  wait flag *0xC2F234D4 0xA0 (frame event) -> 0xC01C3A08 fetches the job ctx (0x520 bytes) ->
  ctx+0x51D == 0: 0xC01C45C8 / 0xC01CC6B0 (pipeline set-up); != 0: 0xC01C73C8(p, ctx, 0x20) ->
    0xC01C8238 fills the output side of ctx: +0x110 / +0x118 = layer-0 source w / h (0xC01D2A68),
    +0x10C = count, layer-0 buffers copied to the settings block 0xC31DDCD8 + 0xA88 p + 0xD0 (the
    write-channel ring, all `count` of them when count >= 5: 0xC01C70F8) -> 0xC01C69A8 (submit) ->
  waits *0xC2F2343C / 0x33F8 (hardware done, forever), 0xC01C46C0, flag *0xC2F234D8 0x40010 ->
  waits semaphore *0xC2F233D8 for 500 ms (given by task B at 0xC01C110A once it has done its frame)
  -> handler 0xC01C1920 (bl at 0xC01C18D8).  Any E_TMOUT (-0x31) or flag 0x400 (stop / reconfigure)
  -> abort 0xC01C1E00 instead.  The abort's caller (lr) says which wait failed:
    0xC01C1343 first wait / 0x40 / 0x400, 0xC01C137D 0x400 after the fetch, 0xC01C1643 0x400,
    0xC01C174F / 0xC01C17E9 0xC01C46C0 timed out, 0xC01C1887 0x400 or flag 0x40010 wait failed,
    0xC01C18D1 0x400 or the 500 ms task-B semaphore timed out.
  The current write-channel buffer index is in hardware: 0x30192020 (chan 0) / 0x30192024 (chan 1),
  bits 0-4, or bits 24-28 when the mode nibble of 0x301902C0 (bits 0-3 / 16-19) is 0xC..0xE
  (0xC017EAA8); 0xC01D4038 picks the channel by *0xC30254BC / *0xC302553C.

Entry (16 words): 0 seq, 1 lr (0xC01C18DD = handler; else abort, see above), 2 path, 3 ctx,
4 ctx+0x51C (bytes 51C..51F; 51D = the branch flag), 5 ctx+0x304, 6 ctx+0x10C count,
7 / 8 ctx+0x110 / +0x118 w / h, 9 ctx+0x14, 10 / 11 hw 0x30192020 / 0x30192024, 12 mode
*0xC31DD8F0, 13 shown k *0xC31DD8F8, 14 hw 0x301902C0, 15 ctx+4 (flags).  ctx fields only when
ctx != 0 (else whatever the slot held).  Two tasks share no slot (ring per path); the seq of one path
is not atomic against itself only (one task per path).

Advancing vs stuck: `log` prints, per call, the decoded channel-0/1 index and the step from the
previous call.  Stock FHD 59.94: handler every ~16.7 ms, chan index stepping by 1 mod count (6).
A stuck screen with the index stepping by 2 (30/s, count 6 -> only 3 of 6 buffers ever written:
0,2,4 or 1,3,5) or by 0 (frozen channel) is the answer; w / h / count tell the plane it programs.
"""
import json, os, struct, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dispcount import image, hw32, t32, check_entry_word, cam, BASE   # noqa: E402

STATE = os.path.join(HERE, 'dispframe.json')
HOOKS = ((0xC01C1920, 'handler'), (0xC01C1E00, 'abort'))
NENT, ESZ = 16, 64                     # entries per path, bytes per entry (16: fits the cave)
RING = NENT * ESZ                      # 0x400 = 1 << 10 (the stub shifts the path by 10)
HDR = 16                               # seq[path 0], seq[path 1], pad
DSIZE = HDR + 2 * RING
LR_HANDLER = 0xC01C18DD
ABORT_WHY = {0xC01C1343: 'first wait / 0x40 / 0x400', 0xC01C137D: '0x400 after fetch',
             0xC01C1643: '0x400', 0xC01C174F: '0xC01C46C0 E_TMOUT', 0xC01C17E9: '0xC01C46C0 E_TMOUT',
             0xC01C1887: '0x400 / flag 0x40010', 0xC01C18D1: '0x400 / task-B sem 500 ms'}
SETB_RING = 0xC31DDCD8 + 0xD0          # path 0's write-channel ring (settings block)
DOBJ = 0xC31DF1E8


def body(data):
    """Thumb source of the logging part (no flag-setting instruction; r2-r5 saved)."""
    lo, hi = data & 0xFFFF, data >> 16
    return f"""
    push {{r2, r3, r4, r5}}
    movw r2, #{lo}
    movt r2, #{hi}
    and.w r3, r0, #1
    ldr.w r4, [r2, r3, lsl #2]
    add.w r5, r4, #1
    str.w r5, [r2, r3, lsl #2]
    add.w r2, r2, r3, lsl #10
    and.w r5, r4, #15
    add.w r2, r2, r5, lsl #6
    add.w r2, r2, #{HDR}
    str r4, [r2]
    str.w lr, [r2, #4]
    str r0, [r2, #8]
    str r1, [r2, #12]
    movw r3, #0x2020
    movt r3, #0x3019
    ldr r4, [r3]
    ldr r5, [r3, #4]
    strd r4, r5, [r2, #40]
    movw r3, #0x02C0
    movt r3, #0x3019
    ldr r4, [r3]
    str r4, [r2, #56]
    movw r3, #0xD8F0
    movt r3, #0xC31D
    ldr r4, [r3]
    ldr r5, [r3, #8]
    strd r4, r5, [r2, #48]
    cbz r1, done
    ldr.w r4, [r1, #0x51C]
    str r4, [r2, #16]
    ldr.w r4, [r1, #0x304]
    str r4, [r2, #20]
    ldr.w r4, [r1, #0x10C]
    str r4, [r2, #24]
    ldr.w r4, [r1, #0x110]
    str r4, [r2, #28]
    ldr.w r4, [r1, #0x118]
    str r4, [r2, #32]
    ldr r4, [r1, #0x14]
    str r4, [r2, #36]
    ldr r4, [r1, #4]
    str r4, [r2, #60]
done:
    pop {{r2, r3, r4, r5}}
"""


def assemble(src, at):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_THUMB
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_THUMB).asm(src, at)
    return bytes(enc)


def stub(at, site, w0, data):
    """body + the replayed first word + b.w site+4, padded to 4"""
    code = assemble(body(data), at)
    assert len(code) % 2 == 0
    code += struct.pack('<I', w0)
    b = t32('b', at + len(code), site + 4)
    code += struct.pack('<I', b)
    code += b'\x00\xbf' * ((-len(code) % 4) // 2)
    return code


def check_body(code, at):
    """no flag-setting / pc-relative instruction in the stub"""
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    n = 0
    for i in md.disasm(code, at):
        n += i.size
        if i.mnemonic.endswith('s') or 'pc' in i.op_str:
            raise SystemExit(f'stub {i.address:#x}: {i.mnemonic} {i.op_str} sets flags / uses pc')
    assert n == len(code), 'stub body does not disassemble whole'


STUBMAX = 192


def layout(base, img):
    """[(site, stock word, patch word, stub bytes, stub addr)], data addr"""
    data = base + STUBMAX * len(HOOKS)
    out = []
    for k, (site, _) in enumerate(HOOKS):
        w0 = hw32(img, site)
        if site % 4 or not check_entry_word(w0):
            raise SystemExit(f'{site:#x}: {w0:#010x} is not a push.w')
        at = base + STUBMAX * k
        code = stub(at, site, w0, data)
        assert len(code) <= STUBMAX, len(code)
        check_body(assemble(body(data), at), at)
        out.append((site, w0, t32('b', site, at), code, at))
    return out, data


def size():
    return STUBMAX * len(HOOKS) + DSIZE


def install():
    P, cave, rd, setw, flush = cam()
    if os.path.exists(STATE):
        raise SystemExit('dispframe.json exists: remove first')
    img = image()
    base = cave.claim('dispframe', size())
    lay, data = layout(base, img)
    for site, w0, _, _, _ in lay:
        cur = rd(site)[0]
        if cur != w0:
            raise SystemExit(f'{site:#x} holds {cur:#010x}, image {w0:#010x}: hooked by someone else '
                             '(dispcount installed?  remove it first)')
    for i in range(HDR // 4):
        setw(data + 4 * i, 0)
    for site, _, _, code, at in lay:
        words = struct.unpack(f'<{len(code) // 4}I', code)
        for j, x in enumerate(words):
            setw(at + 4 * j, x)
    flush()
    for site, _, patch, _, _ in lay:
        setw(site, patch)
    flush()
    json.dump({'base': base, 'data': data, 'patched': [[s, w] for s, w, _, _, _ in lay]},
              open(STATE, 'w'))
    print(f'installed: stubs {base:#x}, data {data:#x} (seq {data:#x}/{data + 4:#x}, '
          f'rings {data + HDR:#x}/{data + HDR + RING:#x})')


def chan_idx(ctl, v, ch):
    nib = (ctl >> (16 * ch)) & 0xF
    return (v >> 24) & 0x1F if nib in (0xC, 0xD, 0xE) else v & 0x1F


def entries(rd, data, path):
    seq = rd(data + 4 * path)[0]
    raw = []
    base = data + HDR + RING * path
    for off in range(0, RING, 512):
        raw += rd(base + off, 128)
    n = min(seq, NENT)
    ents = [raw[16 * (s % NENT): 16 * (s % NENT) + 16] for s in range(seq - n, seq)]
    return seq, [e for e in ents if e[0] >= seq - n]


def log(nshow=NENT):
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    data = st['data']
    cnt = rd(DOBJ + 0x33C)[0]
    bufs = rd(DOBJ + 0x340, 8)
    ring = rd(SETB_RING, 8)
    print(f'layer0 {rd(DOBJ + 0x324)[0]}x{rd(DOBJ + 0x328)[0]} count {cnt} bufs '
          + ' '.join(f'{b:#x}' for b in bufs[:max(cnt, 1)]))
    print('settings ring (path 0 +0xD0) ' + ' '.join(f'{b:#x}' for b in ring[:max(cnt, 1)])
          + f'   chan sel *0xC30254BC {rd(0xC30254BC)[0]:#x} *0xC302553C {rd(0xC302553C)[0]:#x}')
    for path in (0, 1):
        seq, ents = entries(rd, data, path)
        if not seq:
            continue
        print(f'-- path {path}: {seq} calls')
        prev = None
        for e in ents[-nshow:]:
            (s, lr, p, ctx, f51c, f304, count, w, h, f14, c0, c1, mode, k, ctl, flags) = e
            i0, i1 = chan_idx(ctl, c0, 0), chan_idx(ctl, c1, 1)
            step = '' if prev is None else f' d0 {(i0 - prev[0]) % max(count or cnt, 1)} ' \
                                           f'd1 {(i1 - prev[1]) % max(count or cnt, 1)}'
            prev = (i0, i1)
            kind = 'H' if lr == LR_HANDLER else f'ABORT {lr:#x} {ABORT_WHY.get(lr, "?")}'
            print(f'{s:6d} {kind:2s} ctx {ctx:#x} 51D {(f51c >> 8) & 0xFF} 304 {f304 & 0xFF} '
                  f'{w}x{h} n{count} +14 {f14:#x} +4 {flags:#x} | ch0 {i0:2d} ch1 {i1:2d}{step} '
                  f'| mode {mode} k {k} | raw {c0:#x} {c1:#x} ctl {ctl:#x}')


def watch(secs=2.0):
    """call rate per path (and aborts) over SECS"""
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    a = rd(st['data'], 2)
    t0 = time.time()
    time.sleep(secs)
    b = rd(st['data'], 2)
    dt = time.time() - t0
    for p in (0, 1):
        print(f'path {p}: {(b[p] - a[p]) / dt:6.1f} calls/s (handler + abort), total {b[p]}')


def remove():
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    for site, w0 in st['patched']:
        setw(site, w0)
    flush()
    os.remove(STATE)
    print(f'restored {len(st["patched"])} sites')


def show():
    P, cave, rd, setw, flush = cam()
    img = image()
    for site, label in HOOKS:
        cur, w0 = rd(site)[0], hw32(img, site)
        print(f'{site:#x} {cur:#010x} {"stock" if cur == w0 else "PATCHED"}  {label}')


def selftest():
    """Each hook under unicorn against the image: registers, flags, sp, lr and the stack equal the
    unhooked run at site+4; the entry holds the expected words; ring wrap and path 1 land right;
    ctx = 0 writes no ctx field."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC, \
        UC_ARM_REG_CPSR
    img = image()
    base = 0xC072E400                  # stand-in cave (cave.claim gives the real one)
    lay, data = layout(base, img)
    regs = [UC_ARM_REG_R0 + i for i in range(13)]
    STACK, CTX, HW = 0xD0000000, 0xD1000000, 0x30190000
    ctxmem = struct.pack('<328I', *[0xC7000000 + 4 * i for i in range(328)])
    ok = True

    def run(patched, k, path, ctx, seq0):
        site = HOOKS[k][0]
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(BASE, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(BASE, img)
        mu.mem_map(0xC3000000, 0x400000)
        mu.mem_write(0xC31DD8F0, struct.pack('<3I', 0x0, 0x0, 4))
        mu.mem_map(STACK - 0x10000, 0x20000)
        mu.mem_map(CTX, 0x1000)
        mu.mem_write(CTX, ctxmem)
        mu.mem_map(HW, 0x3000)
        mu.mem_write(HW + 0x2C0, struct.pack('<I', 0x000C0001))
        mu.mem_write(HW + 0x2020, struct.pack('<2I', 0x03000005, 0x02000001))
        if patched:
            for s, w0, patch, code, at in lay:
                mu.mem_write(at, code)
                mu.mem_write(s, struct.pack('<I', patch))
            mu.mem_write(data, struct.pack('<4I', seq0 if path == 0 else 0, seq0 if path else 0, 0, 0))
            mu.mem_write(data + HDR, b'\xEE' * (2 * RING))
        for i, r in enumerate(regs):
            mu.reg_write(r, 0x11110000 + i)
        mu.reg_write(UC_ARM_REG_R0, path)
        mu.reg_write(UC_ARM_REG_R0 + 1, ctx)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, LR_HANDLER)
        mu.reg_write(UC_ARM_REG_CPSR, (mu.reg_read(UC_ARM_REG_CPSR) & 0x0FFFFFFF) | 0xA0000000)
        steps = []
        mu.hook_add(UC_HOOK_CODE, lambda u, a, n, d: steps.append(a))
        mu.emu_start(site | 1, site + 4, count=120)
        out = [mu.reg_read(r) for r in regs] + [mu.reg_read(UC_ARM_REG_SP), mu.reg_read(UC_ARM_REG_LR),
                                                mu.reg_read(UC_ARM_REG_PC),
                                                mu.reg_read(UC_ARM_REG_CPSR) >> 28]
        stack = bytes(mu.mem_read(STACK - 64, 64))
        hdr = struct.unpack('<2I', mu.mem_read(data, 8)) if patched else None
        ent = None
        if patched:
            slot = seq0 % NENT
            ent = struct.unpack('<16I', mu.mem_read(data + HDR + RING * path + ESZ * slot, ESZ))
            other = bytes(mu.mem_read(data + HDR + RING * (1 - path), RING))
            if other != b'\xEE' * RING:
                ent = None
        return out, stack, hdr, ent, steps

    for k, (site, label) in enumerate(HOOKS):
        for path, ctx, seq0 in ((0, CTX, 0), (1, CTX, 37), (0, 0, 31)):
            a, sa, _, _, _ = run(False, k, path, ctx, seq0)
            b, sb, hdr, ent, steps = run(True, k, path, ctx, seq0)
            want = [seq0, LR_HANDLER, path, ctx]
            if ctx:
                c = lambda off: struct.unpack_from('<I', ctxmem, off)[0]  # noqa: E731
                want += [c(0x51C), c(0x304), c(0x10C), c(0x110), c(0x118), c(0x14),
                         0x03000005, 0x02000001, 0, 4, 0x000C0001, c(4)]
            else:
                want += [0xEEEEEEEE] * 6 + [0x03000005, 0x02000001, 0, 4, 0x000C0001, 0xEEEEEEEE]
            seqs = (seq0 + 1, 0) if path == 0 else (0, seq0 + 1)
            # the stub's push leaves r2-r5 below the function's own frame; the replayed push.w
            # writes over the same bytes, so the whole 64 bytes must match
            good = (a == b and sa == sb and hdr == seqs and ent is not None and list(ent) == want
                    and any(base <= s < base + STUBMAX * len(HOOKS) for s in steps))
            ok &= good
            print(f'{"ok  " if good else "FAIL"} {site:#x} {label} path {path} ctx {ctx:#x} seq {seq0}: '
                  f'pc {b[15]:#x} sp {b[13]:#x} nzcv {b[16]:x} ({len(steps)} steps)')
            if not good:
                print('   unhooked', [hex(x) for x in a])
                print('   hooked  ', [hex(x) for x in b], hdr)
                print('   entry   ', ent and [hex(x) for x in ent])
                print('   want    ', [hex(x) for x in want])
    for k, (site, _) in enumerate(HOOKS):
        print(f'stub {k}: {len(lay[k][3])} bytes')
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'install':
        install()
    elif cmd == 'log':
        log(int(sys.argv[2]) if len(sys.argv) > 2 else NENT)
    elif cmd == 'watch':
        watch(float(sys.argv[2]) if len(sys.argv) > 2 else 2.0)
    elif cmd in ('remove', 'show'):
        {'remove': remove, 'show': show}[cmd]()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
