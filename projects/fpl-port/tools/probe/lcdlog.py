"""Core r42's log of the LCD's set-ups (S.LCDLOG, ogc_movh MH_LCD), read only:  ... python3 lcdlog.py BUILD_JSON

Finds S by the core's own `lcd` hook: the site's B.W -> the Thumb veneer (ldr pc) -> the shim's run address."""
import json, struct, sys
from recdiag import rd

WHY = ['-> preview', 'kind not E', 'not live in MOV', 'not an FHD-key take', 'size', 'not the planner\'s frames', 'preview slot']


def bw_target(site):
    a, b = struct.unpack('<2H', struct.pack('<I', rd(site)[0]))
    if a & 0xF800 != 0xF000 or b & 0xD000 != 0x9000:
        raise SystemExit(f'{site:#x}: no B.W there -- is the core loaded?')
    s, j1, j2 = a >> 10 & 1, b >> 13 & 1, b >> 11 & 1
    v = s << 24 | (1 ^ j1 ^ s) << 23 | (1 ^ j2 ^ s) << 22 | (a & 0x3FF) << 12 | (b & 0x7FF) << 1
    return site + 4 + v - (s << 25)


def state(path):
    j = json.load(open(path))
    f = next(v['facts'] for k, v in j['files'].items() if k.endswith('.BIN'))
    ven = bw_target(0xC00DBCD8)
    if rd(ven)[0] != 0xF000F8DF:
        raise SystemExit(f'{ven:#x}: not our veneer')
    to = next(int(h['to'], 16) for h in f['hooks'] if int(h['site'], 16) == 0xC00DBCD8)
    return rd(ven + 4)[0] - to + int(f['s_coord'], 16), f['S']


if __name__ == '__main__':
    S, o = state(sys.argv[1])
    print(f'S {S:#x}', {k: rd(S + o[k])[0] for k in ('FLAG', 'CUR', 'MOV_ON', 'MOV_FHD', 'MOV_FRM', 'MOV_LV', 'MOV_LCD', 'LCDLOG_N')})
    if 'LCD_D' in o:
        print('writers\' distance: slots set for', rd(S + o['LCD_D'])[0], ' corrections since boot', rd(S + o['LCD_FIX'])[0],
              ' VDs that measured 0 / 1 / 2 in the last take:', rd(S + o['LCD_HIST'], 3))
    n, e = rd(S + o['LCDLOG_N'])[0], rd(S + o['LCDLOG'], 16)
    for i in range(max(0, n - 8), n):
        wh, x = e[2 * (i & 7)], e[2 * (i & 7) + 1]
        print(f'{i:4} {wh & 0xFFFF}x{wh >> 16} first {x & 0xFFFFFFF:#x}  {WHY[x >> 28]}')
