"""MOV at a width other than 3840 on stock MOV UHD 29.97 (RAM only).  set W H [MODE [LINES]] | undo

    FPSUP_CAMERA=fpl PYTHONPATH=fpSup/fp_usb_shell python3 fullwidth.py set 4784 3184

The pipeline is chosen by the movie size's token: the resolution-name function 0xC0437D60 compares
the sizes with the pairs at 0xC0BF60BC {4096x2160 "DCI4K", 3840x2160 "UHD", 1280x720 "HD"}, anything
else is "FHD" -> the FHD key, entry, profile and pool (MOV_CUSTOM_RES.md, 2026-12-16 width test).
This makes W x H the UHD pair, puts MOV UHD 29.97's entry on sensor mode 3 (the 2x2 4784x3190
full-sensor read) and gives profile p101's canvas a W x H raster / picture at resize 1023 x 4784 / W
(1023 = 1:1), reading 3190 lines. It also parks the RES-Custom core's frame / level / shading hooks
(stock words back) so framepatch.py / levelpatch.py / shadobj.py can go on.  Then, for the take:
    movretarget.py set W H; framepatch.py install H N 0 W; levelpatch.py install; shadobj.py install 1
"""
import json, os, struct, sys
import putfile as P
from recdiag import rd, flush

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, 'fullwidth.json')
ENTRY = 0xC0CBE804                     # {3, 101, 155, "UHD29_97FPS"}
UHD_PAIR = 0xC0BF60C4                  # {3840, 2160}: the token "UHD"
PID = 101


def cols():
    sys.path.insert(0, os.path.join(HERE, '..'))
    import canvas_compare as C
    img = open(os.path.join(HERE, '..', '..', '..', '..', 'out_fpl', 'MAIN_c0000000.bin'), 'rb').read()
    word = lambda a: struct.unpack_from('<I', img, a - 0xC0000000)[0]    # noqa: E731
    c = C.columns(img, C.FPL['builder'])
    m = word(C.FPL['mapping'] + 4 * PID)
    return {o: c[o] + 4 * m for o in (0x0C, 0x10, 0x20, 0x28, 0x60, 0xD0, 0xD8, 0xE0, 0xF8)}


def main():
    if sys.argv[1] == 'undo':
        for a, v in json.load(open(STATE)):
            P.mem_set(a, v)
        flush()
        print('restored')
        return
    w, h = int(sys.argv[2]), int(sys.argv[3])
    mode = int(sys.argv[4]) if len(sys.argv) > 4 else 3            # 3: 4784x3190; 155: stock 4784x2700
    lines = int(sys.argv[5]) if len(sys.argv) > 5 else (3190 if mode == 3 else 2700)
    c = cols()
    rz = (1023 * 4784 + w // 2) // w
    canvas = {0x0C: w, 0x10: h, 0x20: w, 0x28: h, 0xD8: w, 0xE0: h, 0xF8: lines, 0x60: rz, 0xD0: rz}
    writes = [(ENTRY + 8, mode), (UHD_PAIR, w), (UHD_PAIR + 4, h)] + [(c[o], v) for o, v in canvas.items()]
    import framepatch as F, levelpatch as LP, shadobj as SH
    writes += [(x, F.bl_word(x, F.COPY)) for x in F.SITES] + [(F.REFRESH, F.REFRESH_STOCK)]
    writes += [(LP.SITE, LP.site_word(LP.MEMCPY)), (SH.SITE, SH.SITE_STOCK)]
    undo = [(a, rd(a)[0]) for a, _ in writes]
    json.dump(undo, open(STATE, 'w'))
    for a, v in writes:
        P.mem_set(a, v)
    flush()
    print('entry', rd(ENTRY, 3), 'UHD pair', rd(UHD_PAIR, 2), 'p101', {hex(o): rd(a)[0] for o, a in c.items()},
          'resize', rz)


if __name__ == '__main__':
    main()
