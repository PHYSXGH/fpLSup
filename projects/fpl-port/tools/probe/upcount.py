"""Count the calls along the live view's frame-job chain upstream of LV task A (RAM only).
install | rates [SECS] | remove | show | selftest

    FPSUP_CAMERA=fpl PYTHONPATH=../../../../fpSup/fp_usb_shell:.:.. python3 upcount.py install
    ... rates          (live view / take running; ~2 s)
    ... remove

Coexists with dispcount.py (own cave claim 'upcount', none of its sites).  Same stubs as dispcount:
E = function entry (push.w replayed in the stub), S = word-aligned `bl` site -> stub -> target.
Each keeps {count, last r0, last r1}; the stubs use r2 / r3 on the current stack only, no calls, so
the interrupt-context one (1) is safe.

Static (fp L 3.02, 2026-12-21).  Per frame, path 0:
  Sensor-sync interrupt 0x79 (registered at 0xC0121CFE) -> 0xC0121D18: sig_sem(*0xC2F23478) at
    0xC0121D8A (also *0xC2F23474).  0xC012CDE8 (path event handler, r0 path / r1 event; kind
    *0xC31DDA00 == 0x24 or 0x27 only) is the only other signaller of 0x3478 (0xC012CE70 / CF98).
  Builder task, loop 0xC01BF068:
    if *0xC31DD7E0 (0xC01D3180) != 0: no wait, dly_tsk(0x21) + 1 -> 0x30200008  else
    twai_sem(*0x348C if *0xC31DDCE8 else *0x3478, forever) -> 0xC01BF0B4 (bl 0xC01D5228).
    SKIP GATE 0xC01BF0CC..0xC01BF0EC: if (*0xC31DDA68 (path0 +0xF0) != 0 or kind *0xC31DDA00 ==
    0x24) and 0xC01228B0() > 0 (hw 0x30100048[26:16] or *0xC31D6DD0 by *0xC2F23278) and
    0xC0122110() != 0 (hw 0x30100588[10:0]) -> back to the loop top, no job built.
    Otherwise builds the job (0xC01BF0F0 ...), set_flg(*0xC2F234D4, job+0x510 & 1) at 0xC01BF1F6,
    0xC01C34F0(0, job) hands it over (mailbox *0xC2F23528), path 1 the same with flag *0xC2F23504;
    then, if *0xC31DDCE8 == 0, job +0x51C == 0 and no abort, wai_flg(0x34D4, job+0x514 & 2) at
    0xC01BF2D2 (waits for the master); end of iteration at 0xC01BF384.
  Master task 0xC01BF4F8 (path 0; 0xC01BFCB0 is path 1 on flag 0x3504): wai_flg(0x34D4, 1) at
    0xC01BF558 -> (bit 4 / E_RLWAI = abort 0xC01BFBE8) -> 0xC01C38C8(0, &job) at 0xC01BF5A4 ->
    job +0x51C == 0: the 0xC01BF5EC branch (0xC01C41E8 at 0xC01BF5F4), no send;
    job +0x51C != 0: set_flg(0x34D4, job+0x510 & 8), 0xC01C35C8(0, job) at 0xC01BF732 -> mailbox
    *0xC2F23548 -> task A's 0xC01C3968 (dispcount site 1).

Expected (stock FHD 59.94): 1 ~60/s (sensor frame rate); 3, 4, 5, 6, 7, 8 ~60/s; 10 = task A rate.
At 119.88 the first site that drops relative to the one before it is the stop:
  1 = 0 / low      -> no sync interrupt 0x79 (a different sync source drives high speed);
  1 ok, 3/4 = 0    -> builder is not looping: stuck in its wait (check *0xC31DDCE8, *0xC31DD7E0,
                      2 signalling a different sem) or in the master hand-shake wait (7 = 0 too);
  4 ok, 5 = 0      -> the skip gate (path0 +0xF0 / kind 0x24 / hw line counters) drops every frame;
  5/6 ok, 8 = 0    -> the master never sees flag bit 0 (job +0x510 & 1 == 0, see job words);
  8 ok, 9 = 8      -> job +0x51C == 0: master takes the no-send branch, task A gets nothing;
  10 ok (r0 = 0)   -> the job reaches the mailbox and the stop is in task A (dispcount).
"""
import json, os, struct, sys, time

from dispcount import t32, stub, check_entry_word, hw32, image, cam, BASE, STUB

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'upcount.json')

# (kind, site, target or None, label).  E: function entry; S: bl site -> target.
SITES = (
    ('E', 0xC0121D18, None,       '1 sync IRQ 0x79 handler (sig 0x3478)'),
    ('E', 0xC012CDE8, None,       '2 path event hdlr (r0 path, r1 event)'),
    ('S', 0xC01BF068, 0xC01D3180, '3 builder: loop top'),
    ('S', 0xC01BF0B4, 0xC01D5228, '4 builder: woke (after sem wait)'),
    ('S', 0xC01BF0F0, 0xC01D05C0, '5 builder: passed skip gate'),
    ('E', 0xC01C34F0, None,       '6 builder: job handed over (r0 path, r1 job)'),
    ('S', 0xC01BF384, 0xC01C4598, '7 builder: iteration end'),
    ('S', 0xC01BF5A4, 0xC01C38C8, '8 master p0: flag bit 0 seen, job fetch'),
    ('S', 0xC01BF5F4, 0xC01C41E8, '9 master p0: job +0x51C == 0 (no send)'),
    ('E', 0xC01C35C8, None,       '10 send to task A (r0 path, r1 job)'),
)
DISPCOUNT_SITES = {0xC01C3968, 0xC01C0580, 0xC01C0880, 0xC01C18D8, 0xC01C1E00, 0xC01C3708,
                   0xC01C1D74, 0xC01C2860, 0xC01A5B88, 0xC01D45F0}
assert not DISPCOUNT_SITES & {s for _, s, _, _ in SITES}

WATCH = (
    ('sem choice *0xC31DDCE8', 0xC31DDCE8), ('builder no-wait *0xC31DD7E0', 0xC31DD7E0),
    ('pol 0x34B4 *0xC31DD970', 0xC31DD970),
    ('path0 kind +0x88 *0xC31DDA00', 0xC31DDA00), ('path0 +0xF0 *0xC31DDA68', 0xC31DDA68),
    ('path0 +0x18 *0xC31DD990', 0xC31DD990),
    ('path0 state *0xC31DE240', 0xC31DE240), ('path1 on *0xC31DE23C', 0xC31DE23C),
    ('gate src *0xC2F23278', 0xC2F23278), ('gate cnt *0xC31D6DD0', 0xC31D6DD0),
    ('byte *0xC31DBF84 (p0)', 0xC31DBF84),
)
# job +0x510..+0x51F read through the last r1 recorded at these sites (label, site index)
JOB = (('handed', 5), ('sent', 9))


def layout(base, img):
    """[(site, stock word, patch word, stub words, counter addr, label)]"""
    n = len(SITES)
    data = base + STUB * n
    out = []
    for i, (kind, site, target, label) in enumerate(SITES):
        assert site % 4 == 0, hex(site)
        w0 = hw32(img, site)
        if kind == 'E':
            if not check_entry_word(w0):
                raise SystemExit(f'{site:#x}: {w0:#010x} is not a push.w')
        elif w0 != t32('bl', site, target):
            raise SystemExit(f'{site:#x}: {w0:#010x} is not bl {target:#x}')
        at = base + STUB * i
        cnt = data + 12 * i
        out.append((site, w0, t32('bl' if kind == 'S' else 'b', site, at),
                    stub(at, kind, site, target, w0, cnt), cnt, label))
    return out, data


def size():
    return STUB * len(SITES) + 12 * len(SITES)


def install():
    P, cave, rd, setw, flush = cam()
    if os.path.exists(STATE):
        raise SystemExit('upcount.json exists: remove first')
    base = cave.claim('upcount', size())
    img = image()
    lay, data = layout(base, img)
    live = {}
    for site, w0, _, _, _, label in lay:
        cur = rd(site)[0]
        live[site] = cur == w0
        if cur != w0:
            print(f'  skip {site:#x} ({label}): holds {cur:#010x}, image {w0:#010x} (hooked by someone else)')
    for i in range(3 * len(SITES)):
        setw(data + 4 * i, 0)
    for k, (site, _, _, words, _, _) in enumerate(lay):
        for j, x in enumerate(words):
            setw(base + STUB * k + 4 * j, x)
    flush()
    done = []
    for site, w0, patch, _, _, label in lay:
        if live[site]:
            setw(site, patch)
            done.append([site, w0])
    flush()
    json.dump({'base': base, 'data': data, 'patched': done}, open(STATE, 'w'))
    print(f'installed {len(done)}/{len(SITES)} sites, stubs {base:#x}, counters {data:#x}')


def rates(secs=2.0):
    P, cave, rd, setw, flush = cam()
    st = json.load(open(STATE))
    patched = {s for s, _ in st['patched']}
    a = rd(st['data'], 3 * len(SITES))
    t0 = time.time()
    time.sleep(secs)
    b = rd(st['data'], 3 * len(SITES))
    dt = time.time() - t0
    for i, (kind, site, _, label) in enumerate(SITES):
        c0, c1 = a[3 * i], b[3 * i]
        r0, r1 = b[3 * i + 1], b[3 * i + 2]
        tag = '' if site in patched else '  (not installed)'
        print(f'{label:46s} {(c1 - c0) / dt:7.1f}/s  total {c1:8d}  r0 {r0:#x} r1 {r1:#x}{tag}')
    for label, addr in WATCH:
        print(f'  {label:30s} {rd(addr)[0]:#x}')
    for label, k in JOB:
        job = b[3 * k + 2]
        if 0xC0000000 <= job < 0xE0000000:
            w = rd(job + 0x510, 4)
            print(f'  job {label} {job:#x}: +0x510 {w[0]:#x} +0x514 {w[1]:#x} +0x518 {w[2]:#x} '
                  f'+0x51C bytes {w[3] & 0xFF:#x} {(w[3] >> 8) & 0xFF:#x} {(w[3] >> 16) & 0xFF:#x} '
                  f'{w[3] >> 24:#x}')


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
    for kind, site, target, label in SITES:
        cur, w0 = rd(site)[0], hw32(img, site)
        print(f'{site:#x} {cur:#010x} {"stock" if cur == w0 else "PATCHED"}  {label}')


def selftest():
    """Run every hooked site under unicorn against the image: the counter goes up by one, r0 / r1 are
    recorded, and registers, flags, sp, lr and the stack match the unhooked run."""
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    from unicorn.arm_const import (UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
                                   UC_ARM_REG_CPSR)
    img = image()
    base = 0xC072E800                  # a stand-in cave address (the real one is cave.claim's)
    lay, data = layout(base, img)
    regs = [UC_ARM_REG_R0 + i for i in range(13)]
    STACK = 0xD0000000

    def run(patched, k):
        kind, site, target, _ = SITES[k]
        mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        mu.mem_map(BASE, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(BASE, img)
        mu.mem_map(STACK - 0x10000, 0x20000)
        if patched:
            for j, (s, w0, patch, words, cnt, _) in enumerate(lay):
                mu.mem_write(base + STUB * j, struct.pack(f'<{len(words)}I', *words))
                mu.mem_write(s, struct.pack('<I', patch))
            mu.mem_write(data, bytes(12 * len(SITES)))
            mu.mem_write(data + 12 * k, struct.pack('<I', 41))
        for i, r in enumerate(regs):
            mu.reg_write(r, 0x11110000 + i)
        mu.reg_write(UC_ARM_REG_SP, STACK)
        mu.reg_write(UC_ARM_REG_LR, 0xC0001235)
        mu.reg_write(UC_ARM_REG_CPSR, (mu.reg_read(UC_ARM_REG_CPSR) & 0x0FFFFFFF) | 0xA0000000)
        stop = target if kind == 'S' else site + 4
        steps = []
        mu.hook_add(UC_HOOK_CODE, lambda u, a, n, d: steps.append(a))
        mu.emu_start(site | 1, stop, count=40)
        out = [mu.reg_read(r) for r in regs] + [mu.reg_read(UC_ARM_REG_SP), mu.reg_read(UC_ARM_REG_LR),
                                                mu.reg_read(UC_ARM_REG_PC),
                                                mu.reg_read(UC_ARM_REG_CPSR) >> 28]
        mem = bytes(mu.mem_read(STACK - 64, 64))
        cnt = struct.unpack('<3I', mu.mem_read(data + 12 * k, 12)) if patched else None
        others = (bytes(mu.mem_read(data, 12 * len(SITES))) if patched else None)
        return out, mem, cnt, steps, others

    ok = True
    for k, (kind, site, target, label) in enumerate(SITES):
        a, ma, _, _, _ = run(False, k)
        b, mb, cnt, steps, others = run(True, k)
        if kind == 'S':                # the bl stub's r2 / r3 below sp (free stack)
            ma, mb = ma[:-8], mb[:-8]
        # only this site's counter moved
        rest = others[:12 * k] + others[12 * k + 12:]
        good = (a == b and ma == mb and cnt == (42, 0x11110000, 0x11110001) and not any(rest)
                and any(base <= s < base + size() for s in steps))
        ok &= good
        print(f'{"ok  " if good else "FAIL"} {site:#x} {label}: pc {b[15]:#x} lr {b[14]:#x} '
              f'sp {b[13]:#x} nzcv {b[16]:x} count {cnt}  ({len(steps)} steps)')
        if not good:
            print('   unhooked', [hex(x) for x in a])
            print('   hooked  ', [hex(x) for x in b])
    print(f'cave bytes {size()}')
    print('all ok' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'install':
        install()
    elif cmd == 'rates':
        rates(float(sys.argv[2]) if len(sys.argv) > 2 else 2.0)
    elif cmd in ('remove', 'show'):
        {'remove': remove, 'show': show}[cmd]()
    elif cmd == 'selftest':
        sys.exit(0 if selftest() else 1)
    else:
        raise SystemExit(__doc__)
