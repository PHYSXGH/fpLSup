"""Give a tall MOV picture tall encoder frames without touching the pool table (RAM only).
install [H [N [LV [W [MWxMH [keep]]]]]] | height H [N] | lv 0|1|2|3 | log | remove | show

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 framepatch.py install 2560

MOV_CUSTOM_RES.md ("The encoder's frame size, found"): at record start the recording job's frame
count / bytes (0xC358E954 +0x58/+0x5C, via 0xC038A178 -> 0xC0436AF0 -> 0xC04369D8) and the frame
planner's four slots (0xC375E208 + 0x18 + 0x34 i, laid out by 0xC0436FB0, which advances the buffer
address by count x bytes of each copy) are COPIES of a pool entry {w, h, x, y, w, h, fmt, count,
bytes, 1, bank}, made by 0xC0436750(out, entry, base, id) -- out+4.. = the entry. In UHD the entry is
the stock table's 0xC2F31298 + 0x134 {3840, 2160, .., fmt 1, 6, 8294400, 1, bank 1}. Growing that
table entry also grows the live view's 4K paths wired to it at boot (artifact flashes, A001_272);
this patches the copies instead: the five `bl 0xC0436750` go to a stub that calls it -- and
0xC0437200, which refreshes the planner's slots from the manager with its own inline 11-word copy
(it put 2160 back at record start, 2026-12-04), sends that copy's last store (0xC0437264) to the
stub's first entry -- which logs the call (caller, entry, height before / after; `log`), and -- when the copy is that 4K fmt-1 bank-1 x6 entry
and H (`height`, 0 = log only) is set -- sets the copy's two heights to H and its bytes to 3840 * H.
Only RAM; a battery pull clears it.
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import putfile as P, cave
from recdiag import rd, setw, flush

STATE = os.path.join(HERE, 'framepatch.json')
COPY = 0xC0436750
SITES = (0xC0436AB4, 0xC0437038, 0xC0437060, 0xC0437080, 0xC04370CC)
REFRESH = 0xC0437264                   # 0xC0437200's inline slot copy, last store: stm r2, {r0, r1}
REFRESH_STOCK = 0xE8820003
ENTRY2 = 0x18                          # the stub's second entry (bl COPY's replacement) is at +0x18


def asm(src, base):
    from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
    enc, _ = Ks(KS_ARCH_ARM, KS_MODE_ARM).asm(src, base)
    b = bytes(enc)
    assert len(b) % 4 == 0
    return [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]


RING = 16                              # log records: {caller, entry, h before, h after}


def stub(base, h=0, count=0, lv=0, wid=0, mw=3840, mh=2160, keep=0):
    """The stub, then its data: +0 H (0 = log only), +4 call count, +8 RING x 4 words, then N (the
    copy's frame count when H applies; 0 = keep), then LV (non-zero: live view's 1620x911 output
    copy gets 1080 rows and the 320x180 one 213 -- RES-Custom's ogc_out for 3:2 rows; the recording's
    preview copy 1920x1080 fmt 0 x4 bank 0 gets 1620 columns (2026-12-16 test: its picture is the whole
    3:2 frame squeezed, which tap-to-focus shows as is).  LV 2 instead: a CinemaDNG take of a non-3:2
    RES-Custom format (on OG4K's 3:2 profile) -- its preview copies 1620x1080 fmt 0 x4 bank 0 / 320x213 go
    get H / N rows (the format's own aspect: W48K 571 / 113).  LV 3: the take's 640x360 fmt 0 x4
    preview copy (MOV FHD high rates) -> 1280x720, 1843200 B (UHDC 59.94 live-view freeze test).
    The MWxMH fmt-1 x6 bank-1 rule is tried FIRST (2026-12-18: a 1920-wide MWxMH copy used to fall into
    the 1920x1080 preview branch and was never converted); a copy it does not match goes on to the
    size dispatch (1620 / 320 / 640 / 1920).  KEEP (`keep` after MWxMH): that copy keeps its w / h and
    only gets W x H bytes and N frames (UHDC 59.94: buffers for the 3840x2160 encoder frames while the
    copy -- and, if it follows it, the display's source -- stays 1920x1080).
    +0: from 0xC0437200's refresh (does its last store, then the slot is `out`); +ENTRY2: in place
    of `bl 0xC0436750`."""
    def src(data):
        # out layout: +4 w, +8 h, +0xC x, +0x10 y, +0x14 w, +0x18 h, +0x1C fmt, +0x20 count,
        # +0x24 bytes, +0x28 1, +0x2C bank
        return f"""
        stm r2, {{r0, r1}}
        push {{r0, r1, r4, lr}}
        sub r0, r2, #0x28
        sub r1, ip, #0x24
        add sp, sp, #8
        b common
        push {{r0, r1, r4, lr}}
        bl {COPY:#x}
        pop {{r0, r1}}
    common:
        ldr r4, ={data}
        ldr r2, [r4, #4]
        and r3, r2, #{RING - 1}
        add r3, r4, r3, lsl #4
        add r3, r3, #8
        add r2, r2, #1
        str r2, [r4, #4]
        ldr ip, [sp, #4]
        str ip, [r3]
        str r1, [r3, #4]
        mov ip, #0
        str ip, [r3, #8]
        str ip, [r3, #12]
        cmp r1, #0
        beq done
        ldr ip, [r0, #8]
        str ip, [r3, #8]
        ldr r2, [r0, #4]
        ldr ip, [r4, #{20 + 16 * RING}]
        cmp r2, ip
        bne sized
        ldr r2, [r0, #8]
        ldr ip, [r4, #{24 + 16 * RING}]
        cmp r2, ip
        bne sized
        ldr r2, [r0, #0x1c]
        cmp r2, #1
        bne sized
        ldr r2, [r0, #0x20]
        cmp r2, #6
        bne sized
        ldr r2, [r0, #0x2c]
        cmp r2, #1
        bne sized
        ldr r1, [r4]
        cmp r1, #0
        beq done
        ldr ip, [r4, #{16 + 16 * RING}]
        cmp ip, #0
        ldreq ip, ={3840}
        mul r2, r1, ip
        str r2, [r0, #0x24]
        str r1, [r3, #12]
        ldr r2, [r4, #{8 + 16 * RING}]
        cmp r2, #0
        strne r2, [r0, #0x20]
        ldr r2, [r4, #{28 + 16 * RING}]
        cmp r2, #0
        bne done
        str r1, [r0, #8]
        str r1, [r0, #0x18]
        ldr ip, [r4, #{16 + 16 * RING}]
        cmp ip, #0
        strne ip, [r0, #4]
        strne ip, [r0, #0x14]
        b done
    sized:
        ldr r2, [r0, #4]
        ldr ip, ={1620}
        cmp r2, ip
        beq lv
        cmp r2, #320
        beq thumb
        cmp r2, #640
        beq pv640
        ldr ip, ={1920}
        cmp r2, ip
        beq recpv
        b done
    lv:
        ldr r2, [r4, #{12 + 16 * RING}]
        cmp r2, #2
        beq dng16
        ldr r2, [r0, #8]
        ldr ip, ={911}
        cmp r2, ip
        bne done
        ldr r2, [r4, #{12 + 16 * RING}]
        cmp r2, #1
        bne done
        ldr r2, ={1080}
        str r2, [r0, #8]
        str r2, [r0, #0x18]
        str r2, [r3, #12]
        b done
    recpv:
        ldr r2, [r0, #8]
        ldr ip, ={1080}
        cmp r2, ip
        bne done
        ldr r2, [r0, #0x1c]
        cmp r2, #0
        bne done
        ldr r2, [r0, #0x20]
        cmp r2, #4
        bne done
        ldr r2, [r0, #0x2c]
        cmp r2, #0
        bne done
        ldr r2, [r4, #{12 + 16 * RING}]
        cmp r2, #1
        bne done
        ldr r2, ={1620}
        str r2, [r0, #4]
        str r2, [r0, #0x14]
        str r2, [r3, #12]
        b done
    pv640:
        ldr r2, [r4, #{12 + 16 * RING}]
        cmp r2, #3
        bne done
        ldr r2, [r0, #8]
        ldr ip, ={360}
        cmp r2, ip
        bne done
        ldr r2, [r0, #0x1c]
        cmp r2, #0
        bne done
        ldr r2, [r0, #0x20]
        cmp r2, #4
        bne done
        ldr r2, ={1280}
        str r2, [r0, #4]
        str r2, [r0, #0x14]
        ldr r2, ={720}
        str r2, [r0, #8]
        str r2, [r0, #0x18]
        str r2, [r3, #12]
        ldr r2, ={1843200}
        str r2, [r0, #0x24]
        b done
    dng16:
        ldr r2, [r0, #8]
        ldr ip, ={1080}
        cmp r2, ip
        bne done
        ldr r2, [r0, #0x1c]
        cmp r2, #0
        bne done
        ldr r2, [r0, #0x20]
        cmp r2, #4
        bne done
        ldr r2, [r0, #0x2c]
        cmp r2, #0
        bne done
        ldr r2, [r4]
        str r2, [r0, #8]
        str r2, [r0, #0x18]
        str r2, [r3, #12]
        b done
    thumb:
        ldr r2, [r4, #{12 + 16 * RING}]
        cmp r2, #2
        bne thumb1
        ldr r2, [r0, #8]
        cmp r2, #213
        bne done
        ldr r2, [r4, #{8 + 16 * RING}]
        str r2, [r0, #8]
        str r2, [r0, #0x18]
        str r2, [r3, #12]
        b done
    thumb1:
        ldr r2, [r0, #8]
        cmp r2, #180
        bne done
        ldr r2, [r4, #{12 + 16 * RING}]
        cmp r2, #1
        bne done
        mov r2, #213
        str r2, [r0, #8]
        str r2, [r0, #0x18]
        str r2, [r3, #12]
    done:
        pop {{r4, pc}}
        .ltorg
    """
    n = len(asm(src(0xC0700000), base))
    code = asm(src(base + 4 * n), base)
    assert len(code) == n
    return code + [h, 0] + [0] * (4 * RING) + [count, lv, wid, mw, mh, keep]


def bl_word(site, target):
    w = asm(f'bl #{target:#x}', site)
    assert len(w) == 1
    return w[0]


def data_at():
    base = json.load(open(STATE))['stub']
    return base + 4 * (len(stub(base)) - 8 - 4 * RING)


def words(base=None):
    """(site, stock word, patched word) for the five bl sites and the refresh store."""
    out = [(x, bl_word(x, COPY), base and bl_word(x, base + ENTRY2)) for x in SITES]
    return out + [(REFRESH, REFRESH_STOCK, base and bl_word(REFRESH, base))]


def main():
    cmd = sys.argv[1]
    sites = words()
    cur = [rd(x)[0] for x, _, _ in sites]
    stock = [k for _, k, _ in sites]
    if cmd == 'show':
        for (x, k, _), c in zip(sites, cur):
            print(f'{x:#x}: {c:#010x} ({"stock" if c == k else "patched"})')
        return
    if cmd == 'remove':
        for x, k, _ in sites:
            setw(x, k)
        flush()
        print('restored', [hex(rd(x)[0]) for x, _, _ in sites])
        return
    if cmd == 'height':                       # height H [N]: H 0 = log only; N 0 = keep the count
        d = data_at()
        setw(d, int(sys.argv[2]))
        setw(d + 8 + 16 * RING, int(sys.argv[3]) if len(sys.argv) > 3 else 0)
        flush()
        print('H', rd(d)[0], 'N', rd(d + 8 + 16 * RING)[0])
        return
    if cmd == 'lv':                           # lv 1: live view's output copies 3:2 (1080 / 213 rows)
        d = data_at()
        setw(d + 12 + 16 * RING, int(sys.argv[2]))
        flush()
        print('LV', rd(d + 12 + 16 * RING)[0])
        return
    if cmd == 'log':
        d = data_at()
        h, n = rd(d, 2)
        ring = rd(d + 8, 4 * RING)
        print(f'H {h}, N {rd(d + 8 + 16 * RING)[0]}, LV {rd(d + 12 + 16 * RING)[0]}, {n} calls; newest last:')
        for i in range(max(0, n - RING), n):
            c, e, hb, ha = ring[4 * (i % RING):4 * (i % RING) + 4]
            print(f'  #{i:4d} from {c - 4:#x} entry {e:#x} h {hb} -> {ha or "-"}')
        return
    if cur != stock:
        raise SystemExit(f'sites not stock: {[hex(c) for c in cur]} (remove first)')
    h = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    cnt = int(sys.argv[3]) if len(sys.argv) > 3 else 0
    lv = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    wid = int(sys.argv[5]) if len(sys.argv) > 5 else 0
    mw, mh = (int(x) for x in sys.argv[6].split('x')) if len(sys.argv) > 6 else (3840, 2160)
    keep = 1 if len(sys.argv) > 7 and sys.argv[7] == 'keep' else 0
    n = len(stub(0xC0700000))
    base = cave.claim(f'framepatch2_{n}', 4 * n)
    assert base % 4 == 0
    for i, x in enumerate(stub(base, h, cnt, lv, wid, mw, mh, keep)):
        setw(base + 4 * i, x)
    flush()
    for x, _, p in words(base):
        setw(x, p)
    flush()
    json.dump({'stub': base}, open(STATE, 'w'))
    print(f'installed: stub {base:#x} ({n} words), H {h} N {cnt} LV {lv} W {wid or 3840} on {mw}x{mh}'
          f'{" (keep w/h: bytes / count only)" if keep else ""}; sites', [hex(rd(x)[0]) for x, _, _ in sites])


if __name__ == '__main__':
    main()
