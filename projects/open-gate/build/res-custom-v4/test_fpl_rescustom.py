"""res-custom built for the fp L (FPSUP_CAMERA=fpl): what can be checked before fp L formats exist.

    cd projects/open-gate/build/res-custom-v4 && python3 -B -m unittest test_fpl_rescustom

The build is run with FPSUP_CAMERA=fpl whatever this process's camera is; the checks read the fp L
image (out_fpl/MAIN_c0000000.bin).  The full emulated suite (test_v3/v4_rescustom) stays fp-only:
its camera model is the fp's and every format borrows IMX410 modes (port phase 3).

Static, plus one emulated boot (the real Loader v4); not on the camera.
"""
import json
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]
IMAGE = ROOT / 'out_fpl' / 'MAIN_c0000000.bin'
NAME = 'RES-Custom_v0.1.5.BIN'
PICKS = {0xC043BAB0: 0xC043D0A8, 0xC043BAE4: 0xC043D108, 0xC043BB10: 0xC043CE68}   # site -> lookup
KEYBLD_FPL = 0xC043BFB4            # the playback key builder's return (fp 0xC043BCBC)
_BUILT = {}


def built():
    if 'b' not in _BUILT:
        out = pathlib.Path(tempfile.mkdtemp(prefix='ogcfpl-')) / 'o'
        env = dict(os.environ, FPSUP_CAMERA='fpl')
        r = subprocess.run([sys.executable, '-B', str(HERE / 'build_v4_rescustom.py'), '--out', str(out)],
                           capture_output=True, text=True, env=env)
        if r.returncode:
            raise RuntimeError(r.stderr[-4000:])
        facts = json.loads((out / 'build.json').read_text())['files'][NAME]['facts']
        _BUILT['b'] = ((out / NAME).read_bytes(), facts, out)
    return _BUILT['b']


def word(img, a):
    return struct.unpack_from('<I', img, a - 0xC0000000)[0]


def bl_target(site, w):
    off = w & 0xFFFFFF
    off -= (1 << 24) if off & 0x800000 else 0
    return site + 8 + 4 * off


def movw_movt(code, value):
    """offsets of a Thumb movw/movt pair loading value into one register"""
    ops = []
    for i in range(0, len(code) - 4, 2):
        h1, h2 = struct.unpack_from('<2H', code, i)
        if h1 & 0xFBF0 in (0xF240, 0xF2C0) and not h2 & 0x8000:
            imm = (h1 & 0xF) << 12 | (h1 >> 10 & 1) << 11 | (h2 >> 12 & 7) << 8 | (h2 & 0xFF)
            ops.append((i, bool(h1 & 0x80), imm, h2 >> 8 & 0xF))
    return [i for k, (i, top, imm, rd) in enumerate(ops) if not top and imm == value & 0xFFFF
            and any(t and r == rd and v == value >> 16 for _, t, v, r in ops[k + 1:k + 6])]


@unittest.skipUnless(IMAGE.exists(), 'needs the fp L image')
class FplBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core, cls.f, cls.out = built()
        cls.img = IMAGE.read_bytes()

    def hooks(self):
        return [(int(h['site'], 16), h['kind']) for h in self.f['hooks']]

    def replays(self):
        return {int(h['site'], 16): int(h['replay'], 16) for h in self.f['hooks']}

    def test_the_formats_ship(self):
        """OG4K and OG48K; not UHDX (stock UHD under a new name would take every UHD-sized key, ogc_name)"""
        self.assertEqual(self.f['formats'], ['og4k', 'og48k', 'w48k', 'u48k', 'uhdc'])
        self.assertEqual(sorted(p.name for p in (self.out / 'RESCUS').iterdir()),
                         ['OG48K.RCD', 'OG4K.RCD', 'U48K.RCD', 'UHDC.RCD', 'W48K.RCD'])

    def test_og4k_rides_on_mode_98(self):
        import rcd
        d = rcd.decode((self.out / 'RESCUS' / 'OG4K.RCD').read_bytes(), self.img, None)
        self.assertEqual((d['profile'], d['base_row'], d['act'], d['aspect'], d['flags']),
                         (2061, 1841, (3840, 2552), 2, 9))           # clamp + RFLAG_MOV (2026-12-11)
        self.assertEqual({e['key'] for e in d['entries']},
                         {'OG4K23_98FPS', 'OG4K24FPS', 'OG4K25FPS', 'OG4K29_97FPS'})
        self.assertTrue(all(e['donor'] == 98 for e in d['entries']))

    def test_10_and_12_bit_follow_the_stock_profiles(self):
        """OG4K and OG48K offer 8/10/12; the core writes canvas +0x80/+0x84 by the picked depth with the
        fp L's stock values (p2061 / p2391 / p2721, UHD 23.98 8 / 10 / 12-bit: 9,10 / 9,9 / 7,7)"""
        import rcd
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        stock = []
        for pid in (2061, 2391, 2721):
            row = word(self.img, C.FPL['mapping'] + 4 * pid)
            stock.append((word(self.img, cols[0x80] + 4 * row), word(self.img, cols[0x84] + 4 * row)))
        self.assertEqual(stock, [(9, 10), (9, 9), (7, 7)])
        src = (HERE / 'ogc.c').read_text()
        self.assertIn('W(canvas + 0x80) = bd == BD12 ? 7u : 9u;', src)
        self.assertIn('W(canvas + 0x84) = bd == BD8 ? 10u : bd == BD10 ? 9u : 7u;', src)
        for name in ('OG4K', 'OG48K'):
            d = rcd.decode((self.out / 'RESCUS' / f'{name}.RCD').read_bytes(), self.img, None)
            self.assertEqual(d['bit_depths'], (8, 10, 12), name)

    def test_rate_rows_parse_the_fp_l_keys(self):
        """key_rate_row (the frame-rate menu's greying): the fp L's keys end in FPS; the fp parser saw none
        of them and greyed every stock rate but the virtual 17.98 (camera, 2026-11-04).  The function
        from ogc.c, compiled on the host with OGC_FPL, against every rate token and some near misses."""
        import shutil
        if not shutil.which('cc'):
            self.skipTest('needs a host C compiler')
        src = (HERE / 'ogc.c').read_text()
        a = src.index('static u32 key_rate_row(u32 key, u32 lab)')
        fn = src[a:src.index('\n}\n', a) + 3]
        keys = ['OG4K23_98FPS', 'OG4K24FPS', 'OG4K25FPS', 'OG4K29_97FPS', 'OG4K48FPS', 'OG4K50FPS',
                'OG4K59_94FPS', 'OG4K100FPS', 'OG4K119_88FPS',
                'OG4K23_98', 'OG4K24', 'OG4K24FPSCROP', 'OG4K23_9FPS', 'OG4K30FPS', 'OG48K24FPS', 'UHD24FPS']
        want = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 9, 9, 9, 9, 9]
        c = ['#include <stdio.h>', '#include <stdint.h>', '#include <string.h>', 'typedef uint32_t u32;',
             'static unsigned char M[4096];', '#define B8(a) M[(a)]', '#define OGC_FPL 1', fn,
             'int main(void) {', '  const char *k[] = {' + ', '.join('"%s"' % k for k in keys) + '};',
             '  strcpy((char *)M + 2048, "OG4K");',
             '  for (u32 i = 0; i < %d; i++) {' % len(keys),
             '    memset(M, 0, 32); strncpy((char *)M, k[i], 16);',
             '    printf("%u\\n", key_rate_row(0, 2048)); }', '  return 0; }']
        with tempfile.TemporaryDirectory() as t:
            (pathlib.Path(t) / 'k.c').write_text('\n'.join(c))
            subprocess.run(['cc', '-O1', '-o', t + '/k', t + '/k.c'], check=True)
            got = [int(x) for x in subprocess.run([t + '/k'], capture_output=True, text=True).stdout.split()]
        self.assertEqual(got, want)

    def test_3_2_live_view_uses_photo_modes_profiles(self):
        """every uncropped video live-view profile (width 1928, no raster) has a photo-mode twin with the
        same read and rate that keeps every row; while OG4K / OG48K is live each gets its twin's differing
        fields (camera, 2026-11-05: p51 live view, p1551 / p1516 half-press)"""
        import rcd
        import fpl_formats as F
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        mp = lambda p: word(self.img, C.FPL['mapping'] + 4 * p)
        cv = lambda p: {o: word(self.img, c + 4 * mp(p)) for o, c in cols.items()}
        read = lambda c: (c[0xF4], c[0xF8], c[0xFC], c[0x100], c[0x104], c[0x30])
        want = {}
        for v, t in F.LV_TWINS:
            cvv, cvt = cv(v), cv(t)
            self.assertEqual(read(cvv), read(cvt), (v, t))
            self.assertGreater(cvt[0x28], cvv[0x28], (v, t))              # the twin shows more rows
            want.setdefault(tuple((o, cvt[o]) for o in sorted(cols) if cvv[o] != cvt[o]), []).append(v)
        # no uncropped video live-view profile left out (photo ids are the twins)
        twins = {t for _, t in F.LV_TWINS}
        lv = [p for p in range(1, 2000) if mp(p) != 0xFFFFFFFF and cv(p)[0x0C] == 1928 and cv(p)[0x00] == 0
              and p not in twins and any(read(cv(p)) == read(cv(t)) for t in twins)]
        self.assertEqual(sorted(lv), sorted(v for v, _ in F.LV_TWINS))
        expect = sorted((sorted(ps), list(pairs), 0) for pairs, ps in want.items())
        for name in ('OG4K', 'OG48K'):
            d = rcd.decode((self.out / 'RESCUS' / f'{name}.RCD').read_bytes(), self.img, None)
            lv = [g for g in d['standby'] if g[2] != 3]                 # 3: MOV only (OG4K's p101)
            self.assertEqual(sorted((sorted(p), list(q), c) for p, q, c in lv), expect, name)

    def test_lvpub_records_and_passes_through(self):
        """the cine LV_Resolution publisher's hook: r0 / r1 into S.LVPUB_OBJ / VAL, then the stock code
        from its second word with the same arguments (unicorn; the replay goes back to 0xC059878C)"""
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
            from unicorn import arm_const as A
        except ImportError:
            self.skipTest('needs unicorn')
        facts = self.f
        L0, SC, S = int(facts['layout0'], 16), int(facts['s_coord'], 16), facts['S']
        h = next(h for h in facts['hooks'] if h['site'] == '0xC0598788')
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(0xC0000000, (len(self.img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(0xC0000000, self.img)
        mu.mem_write(L0, self.core[facts['img_off']: facts['img_off'] + (SC - L0) + 0x1000])
        mu.mem_map(0x10000000, 0x100000)
        put = lambda a, *v: mu.mem_write(a, struct.pack(f'<{len(v)}I', *v))
        put(int(h['next'], 16), int(h['replay'], 16))
        seen = []
        mu.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: (seen.append((uc.reg_read(A.UC_ARM_REG_R0),
                    uc.reg_read(A.UC_ARM_REG_R1))), uc.emu_stop()), begin=0xC059878C, end=0xC059878C)
        mu.reg_write(A.UC_ARM_REG_SP, 0x10080000)
        mu.reg_write(A.UC_ARM_REG_R0, 0xC37B7364)
        mu.reg_write(A.UC_ARM_REG_R1, 3)
        mu.reg_write(A.UC_ARM_REG_LR, 0x10004000)
        mu.emu_start(int(h['to'], 16), 0x10004000, count=100)
        self.assertEqual(seen, [(0xC37B7364, 3)])
        self.assertEqual(struct.unpack('<2I', mu.mem_read(SC + S['LVPUB_OBJ'], 8)), (0xC37B7364, 3))
        self.assertEqual(mu.reg_read(A.UC_ARM_REG_SP), 0x10080000 - 16)       # the replayed push only

    # ---- the live-view resolution label (fpl_formats LV_CLIPS / LV_GROUPS) ----
    @staticmethod
    def lv_keys_py(old, times, ids, prop):
        """the reference: every property gets a copy of its LAST key at each time, `prop` the ids"""
        out = bytearray(old[:28])
        count, src = struct.unpack('>I', old[12:16])[0], 28
        for p in range(count):
            keys = struct.unpack('>I', old[src:src + 4])[0]
            out += struct.pack('>I', keys + len(times)) + old[src + 4:src + 20 + 10 * keys]
            last = old[src + 20 + 10 * (keys - 1):src + 30 + 10 * (keys - 1)]
            for t, i in zip(times, ids):
                k = bytearray(last)
                k[2:6] = struct.pack('>I', t)
                if p == prop:
                    k[6:10] = struct.pack('>I', i)
                out += k
            src += 20 + 10 * keys
        assert src == len(old)
        out[4:8] = struct.pack('>I', len(out))
        return bytes(out)

    def test_lv_label_keys_c_matches_the_reference(self):
        """ogc.c lv_keys, compiled on the host, on the real live-view records: rows k = 2..7 (all six
        states), an image clip and a FrameRatePos clip; and the stock record is what the table expects"""
        import shutil
        import fpl_formats as F
        if not shutil.which('cc'):
            self.skipTest('needs a host C compiler')
        src = (HERE / 'ogc.c').read_text()
        fns = []
        for name in ('static u32 be32(', 'static void put_be32(', 'static void copy8('):   # one-liners
            a = src.index(name)
            fns.append(src[a:src.index('\n', a) + 1])
        a = src.index('static u32 lv_keys(')
        fns.append(src[a:src.index('\n}\n', a) + 3])
        times = [100 * k // 3 for k in range(2, 8)]
        ids = [0x40000010 + k for k in range(6)]
        cases = [(F.LV_CLIPS[0][0], 0), (F.LV_CLIPS[1][0], 0), (F.LV_CLIPS[4][0], 0xFFFFFFFF)]
        c = ['#include <stdio.h>', '#include <stdint.h>', 'typedef uint32_t u32; typedef uint8_t u8;',
             'static unsigned char M[8192];', '#define B8(a) M[(a)]', '#define u8at(a) M[(a)]'] + fns + [
             'int main(void) {', '  u32 t[6] = {%s}, i[6] = {%s};' % (', '.join(map(str, times)), ', '.join(map(str, ids))),
             '  int c; u32 n = 0; while ((c = getchar()) != EOF) M[n++] = (u8)c;',
             '  u32 prop = (u32)M[0] | (u32)M[1] << 8 | (u32)M[2] << 16 | (u32)M[3] << 24;',
             '  u32 len = lv_keys(4, n - 4, 4096, 2048, 6, t, i, prop);',
             '  fwrite(M + 4096, 1, len, stdout); return 0; }']
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / 'k.c').write_text('\n'.join(c))
            subprocess.run(['cc', '-O1', '-o', td + '/k', td + '/k.c'], check=True)
            for a, prop in cases:
                n = struct.unpack('>I', self.img[a - 0xC0000000 + 4:a - 0xC0000000 + 8])[0]
                old = self.img[a - 0xC0000000:a - 0xC0000000 + n]
                got = subprocess.run([td + '/k'], input=struct.pack('<I', prop) + old, capture_output=True).stdout
                want = self.lv_keys_py(old, times, ids, prop)
                self.assertEqual(got, want, hex(a))
                self.assertLessEqual(len(got), 1024, 'QS_CAP')
                # the copies are of the wide key: a width property's new keys say 138 / 113
                if prop == 0:
                    w = struct.unpack('>f', want[28 + 20 + 30 + 60 + 20 + 20 + 6:28 + 20 + 30 + 60 + 20 + 20 + 10])[0]
                    self.assertIn(w, (138.0, 113.0))

    def test_lv_label_records_are_in_the_core_table(self):
        """the 12 live-view rows (6 clips QS_LVCLONE, 6 groups QS_END), with the stock records' length
        and hash, in the table the core binary-searches (sorted by address)"""
        import fpl_formats as F
        import build_v3_rescustom as B3
        sys.path.insert(0, str(ROOT / 'fpSup' / 'uishare'))
        from ui import fpui
        tab = self.core[self.f['qstab_off']:]
        ver, n, rows_off = struct.unpack_from('<3I', tab)
        rows = [struct.unpack_from('<IIHBBHH', tab, rows_off + 16 * i) for i in range(n)]
        self.assertEqual([r[0] for r in rows], sorted(r[0] for r in rows))
        by = {r[0]: r for r in rows}
        for a, kind in F.LV_CLIPS:
            r = by[a]
            ln = struct.unpack('>I', self.img[a - 0xC0000000 + 4:a - 0xC0000000 + 8])[0]
            self.assertEqual(r[1:], (fpui.fnv(self.img[a - 0xC0000000:a - 0xC0000000 + ln]), ln, B3.QS_LVCLONE,
                                     0 if kind is None else 1, 0xFF if kind is None else kind, 0), hex(a))
        for a in F.LV_GROUPS:
            self.assertEqual(by[a][3], 1, hex(a))                                   # QS_END
            self.assertEqual(struct.unpack('>I', self.img[a - 0xC0000000 + 36:a - 0xC0000000 + 40])[0], 66)

    def test_lv_label_images_ride_in_each_format(self):
        """each format's pack: <label>_LVL 138x43 and <label>_LVM 113x35 (the stock DCI 4K label's
        size, whose key the rows copy), named in its UI block for ROW.LVID"""
        import rcd
        sys.path.insert(0, str(HERE.parent))
        import xci
        for name in ('OG4K', 'OG48K'):
            data = (self.out / 'RESCUS' / f'{name}.RCD').read_bytes()
            d = rcd.decode(data, self.img, None)
            off, ln = d['pack']
            pack = data[off:off + ln]
            dims, at = [], pack.find(xci.MAGIC)
            while at >= 0:
                dims.append(xci.decode(pack, at)[:2])
                at = pack.find(xci.MAGIC, at + 4)
            self.assertIn((138, 43), dims, name)
            self.assertIn((113, 35), dims, name)
            for suffix in ('LVL', 'LVM'):
                self.assertIn(f'{name}_{suffix}'.encode() + b'\0', pack, name)

    def test_w48k_is_mode_188s_band_at_the_stock_timings(self):
        """W48K: the 4784x1700 band (mode 188) recorded 1:1 at 4784x1696 / 4768x1680; every stock
        rate has the timing words of SIGMA's own mode for it (188..195), 17.98 the solver's"""
        import rcd
        d = rcd.decode((self.out / 'RESCUS' / 'W48K.RCD').read_bytes(), self.img, None)
        self.assertEqual((d['profile'], d['act'], d['aspect'], d['flags'], d['bit_depths']),
                         (2061, (4768, 1680), 9, 0, (8, 10, 12)))  # 9: its own 4768:1680 (ratio shim)
        rec = dict(d['canvas_rec'])
        self.assertEqual((rec[0x00], rec[0x04], rec[0xF4], rec[0xF8], rec[0xFC], rec[0x60]),
                         (4784, 1696, 4784, 1700, 0x40000000, 1023))
        tt = {}
        for i in range(85):
            w = struct.unpack_from('<3I', self.img, 0xC0B90FF8 + 0x20 * i - 0xC0000000)
            tt[w[0]] = w[1:]
        stock = {2398: 195, 2400: 194, 2500: 193, 2997: 192, 4800: 190, 5000: 189, 5994: 188}
        self.assertEqual({e['rank'] for e in d['entries']}, set(stock) | {1798})
        for e in d['entries']:
            self.assertEqual(e['donor'], 188)
            if e['rank'] in stock:
                self.assertEqual((e['w0'], e['w1']), tt[stock[e['rank']]], e['key'])

    def test_u48k_is_mode_155s_read_at_the_stock_timings(self):
        """U48K: the 4784x2700 read (mode 155) recorded 1:1 at 4784x2688 / 4768x2672; each stock rate
        has the timing words of SIGMA's own mode for it (155..158); nothing faster than 29.97"""
        import rcd
        d = rcd.decode((self.out / 'RESCUS' / 'U48K.RCD').read_bytes(), self.img, None)
        self.assertEqual((d['profile'], d['act'], d['aspect'], d['flags']), (2061, (4768, 2672), 3, 0))
        rec = dict(d['canvas_rec'])
        self.assertEqual((rec[0x00], rec[0x04], rec[0xF4], rec[0xF8]), (4784, 2688, 4784, 2700))
        tt = {}
        for i in range(85):
            w = struct.unpack_from('<3I', self.img, 0xC0B90FF8 + 0x20 * i - 0xC0000000)
            tt[w[0]] = w[1:]
        stock = {2398: 158, 2400: 157, 2500: 156, 2997: 155}
        self.assertEqual({e['rank'] for e in d['entries']}, set(stock) | {1798})
        for e in d['entries']:
            self.assertEqual(e['donor'], 155)
            if e['rank'] in stock:
                self.assertEqual((e['w0'], e['w1']), tt[stock[e['rank']]], e['key'])

    def test_every_recording_preview_is_within_3x_of_the_frame(self):
        """the recording preview (+0x0C / +0x10, else the base p2061's 1288 x 724) is at most
        PREVIEW_MAX_DOWN smaller than the recorded raster (+0x00 / +0x04) on each axis (U48K flashed at
        3.71x down, camera 2026-11-05), and the active preview is the buffer less 8 x 4 like p2061's"""
        import rcd
        import fpl_formats as F
        for p in sorted((self.out / 'RESCUS').iterdir()):
            d = rcd.decode(p.read_bytes(), self.img, None)
            rec = dict(d['canvas_rec'])
            pw, ph = rec.get(0x0C, 1288), rec.get(0x10, 724)            # else the base p2061's
            rw, rh = rec.get(0x00, 3856), rec.get(0x04, 2170)
            self.assertLessEqual(rw / pw, F.PREVIEW_MAX_DOWN, p.name)
            self.assertLessEqual(rh / ph, F.PREVIEW_MAX_DOWN, p.name)
            if p.name in ('U48K.RCD', 'W48K.RCD'):
                self.assertEqual((rec[0x20], rec[0x28]), (pw - 8, ph - 4), p.name)
                self.assertAlmostEqual(pw / ph, rec[0x00] / rec[0x04], delta=0.02, msg=p.name)

    def test_uhdc_is_stock_uhd_cut_from_mode_196(self):
        """UHDC: stock UHD's frame 1:1 from the middle of mode 196's 6288x2174 read; each stock rate
        at SIGMA's own words (196..203); no playback pairs"""
        import rcd
        d = rcd.decode((self.out / 'RESCUS' / 'UHDC.RCD').read_bytes(), self.img, None)
        self.assertEqual((d['profile'], d['act'], d['aspect'], d['flags'], d['canvas_pb']),
                         (2061, (3840, 2160), 3, 8, []))         # RFLAG_MOV (UHDC in MOV)
        rec = dict(d['canvas_rec'])
        self.assertEqual((rec[0xF4], rec[0xF8], rec[0x60], rec[0xD0]), (6288, 2174, 1023, 1023))
        # the recording live view (ISSUES.md 2, camera 2026-11-06): a centred window of the recorded
        # 3840 columns -- +0xD8 = the preview's width, +0xE0 = 3 x its height, as stock's crop steps;
        # window (+0xD8 - 8) x (+0xE0 / 3 - 14) = 1280 x 710 of the read / 3 box: 16:9, not squeezed
        self.assertEqual((rec[0x0C], rec[0x10], rec[0x20], rec[0x28]), (1288, 724, 1280, 720))
        self.assertEqual((rec[0xA4], rec[0xD8], rec[0xE0]), (42, rec[0x0C], 3 * rec[0x10]))
        self.assertAlmostEqual((rec[0xD8] - 8) / (rec[0xE0] // 3 - 14), 16 / 9, delta=0.03)
        self.assertNotIn(0x00, rec)                                  # p2061's own 3856 x 2170
        tt = {}
        for i in range(85):
            w = struct.unpack_from('<3I', self.img, 0xC0B90FF8 + 0x20 * i - 0xC0000000)
            tt[w[0]] = w[1:]
        stock = {2398: 203, 2400: 202, 2500: 201, 2997: 200, 4800: 198, 5000: 197, 5994: 196}
        self.assertEqual({e['rank'] for e in d['entries']}, set(stock) | {1798})
        for e in d['entries']:
            self.assertEqual(e['donor'], 196)
            if e['rank'] in stock:
                self.assertEqual((e['w0'], e['w1']), tt[stock[e['rank']]], e['key'])

    def test_name_skips_rows_without_playback_pairs(self):
        """ogc_name (compiled from ogc.c on the host, OGC_FPL): a UHD-sized request with OG4K live gets
        OG4K's label, not UHDC's (whose active size is stock UHD's but which has no playback pairs);
        an OG4K-sized request still finds OG4K (playback)"""
        import shutil
        import ogc_layout as L
        if not shutil.which('cc'):
            self.skipTest('needs a host C compiler')
        src = (HERE / 'ogc.c').read_text()
        a = src.index('u32 ogc_name(u8 *S, u32 out, u32 sizes, u32 caller)')
        fn = src[a:src.index('\n}\n', a) + 3]
        S, ROWS, RS = 0x100, 0x400, L.ROW['SIZE']
        c = ['#include <stdio.h>', '#include <stdint.h>', '#include <string.h>',
             'typedef uint32_t u32; typedef uint8_t u8;', 'static u32 M[0x4000];',
             '#define W(a) M[(a) >> 2]', '#define SW(S, o) W((u32)(uintptr_t)(S) + (o))',
             '#define OGC_FPL 1', '#define KEYBLD 0xDEADu',
             f'#define S_NROWS {L.S["NROWS"]}u', f'#define S_PBROW {L.S["PBROW"]}u',
             f'#define S_FLAG {L.S["FLAG"]}u', f'#define S_CUR {L.S["CUR"]}u',
             f'#define ROW_AW {L.ROW["AW"]}u', f'#define ROW_AH {L.ROW["AH"]}u',
             f'#define ROW_PB {L.ROW["PB"]}u', f'#define ROW_LABEL {L.ROW["LABEL"]}u',
             f'static u32 rowp(u8 *S, u32 r) {{ return (u32)(uintptr_t)S + {ROWS} + {RS} * r; }}',
             'typedef u32 (*fw3)(u32, u32, u32);', 'static u32 emitted;',
             'static u32 emit(u32 out, u32 lab, u32 n) { emitted = lab; return 0; }',
             '#define EMIT ((uintptr_t)&emit)', fn,
             'int main(void) {', f'  u8 *S = (u8 *)(uintptr_t){S}; u32 r0 = {S + ROWS}, r1 = r0 + {RS};',
             '  SW(S, S_NROWS) = 2; SW(S, S_FLAG) = 1; SW(S, S_CUR) = 2;',
             '  W(r0 + ROW_AW) = 3840; W(r0 + ROW_AH) = 2160; W(r0 + ROW_PB) = 0x800; W(0x100 + 0x800) = 0xFFFFFFFFu;',
             '  W(r1 + ROW_AW) = 3840; W(r1 + ROW_AH) = 2552; W(r1 + ROW_PB) = 0x810; W(0x100 + 0x810) = 0x0C;',
             '  u32 sz = 0x3000; W(sz + 8) = 3840; W(sz + 12) = 2160;',
             '  ogc_name(S, 0, sz, 0); printf("%u %u\\n", emitted == r1 + ROW_LABEL, SW(S, S_PBROW));',
             '  W(sz + 12) = 2552; emitted = 0;',
             '  ogc_name(S, 0, sz, 0); printf("%u %u\\n", emitted == r1 + ROW_LABEL, SW(S, S_PBROW));',
             '  return 0; }']
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / 'n.c').write_text('\n'.join(c))
            subprocess.run(['cc', '-O1', '-w', '-o', td + '/n', td + '/n.c'], check=True)
            out = subprocess.run([td + '/n'], capture_output=True, text=True).stdout.split()
        self.assertEqual(out, ['1', '0', '1', '2'])

    def test_og4k_resize_is_stock_p2001s(self):
        """canvas +0x60/+0x64/+0xD0/+0xD4: the read -> raster downscale x 1024.  OG4K reads mode 98's
        2x-binned 4784 wide into 3856 -- stock p2001's ratio (4784x2700 -> 3856x2170), not its base
        p2061's (9568 -> 3856, 2539; card r6 recorded a 1928-wide picture with it)"""
        import rcd
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        row = word(self.img, C.FPL['mapping'] + 4 * 2001)
        p2001 = {o: word(self.img, c + 4 * row) for o, c in cols.items()}
        self.assertEqual((p2001[0xF4], p2001[0x00], p2001[0xFC]), (4784, 3856, 0x40000000))
        d = rcd.decode((self.out / 'RESCUS' / 'OG4K.RCD').read_bytes(), self.img, None)
        rec = dict(d['canvas_rec'])
        self.assertEqual((rec[0xF4], rec[0x00], rec[0xFC]), (4784, 3856, 0x40000000))
        for off in (0x60, 0x64, 0xD0, 0xD4):
            self.assertEqual(rec[off], p2001[off], hex(off))

    def test_the_three_picks_are_bl_hooks_on_the_lookups_and_last(self):
        hooks = self.hooks()
        self.assertEqual([s for s, _ in hooks[-3:]], sorted(PICKS))
        for site, kind in hooks[-3:]:
            self.assertEqual(kind, 1, hex(site))                          # HOOK_BL
            w = word(self.img, site)
            self.assertEqual(w & 0xFF000000, 0xEB000000, hex(site))
            self.assertEqual(bl_target(site, w), PICKS[site], hex(site))

    def test_no_fp_only_hook(self):
        names = set(self.f['hook_names'].values())
        self.assertFalse(names & {'picker', 'v32', 'binpath'}, names)
        self.assertTrue({'pick8', 'pick10', 'pick12'} <= names)

    def test_every_site_is_in_the_image_and_claimed_once(self):
        claims = [int(c['address'], 16) for c in self.f['claims']]
        self.assertEqual(len(claims), len(set(claims)))
        for site, kind in self.hooks():
            self.assertIn(site, claims)
            self.assertTrue(0xC0000000 <= site < 0xC0000000 + len(self.img), hex(site))
            if not self.replays()[site]:                     # no replay: the way down is the stock bl
                self.assertEqual(word(self.img, site) & 0x0F000000, 0x0B000000, hex(site))

    def test_keybld_is_the_fp_l_playback_key_builder(self):
        self.assertTrue(movw_movt(self.core, KEYBLD_FPL))
        self.assertFalse(movw_movt(self.core, 0xC043BCBC), 'the fp address leaked')
        # the call it returns from: the playback key builder's one vtable+0xC call
        self.assertEqual(word(self.img, KEYBLD_FPL - 4), 0xE12FFF33)       # blx r3
        self.assertEqual(word(self.img, KEYBLD_FPL - 0x10), 0xE592300C)    # ldr r3, [r2, #0xc]

    def boot(self, with_rcd, rcd_name='OG4K.RCD'):
        sys.path.insert(0, str(ROOT / 'fpSup' / 'loader-v4'))
        if os.environ.get('FPSUP_CAMERA') != 'fpl':
            self.skipTest('the emulated boot runs the camera this process was started for (FPSUP_CAMERA=fpl)')
        import test_v4 as T4
        if T4.Uc is None:
            self.skipTest('needs unicorn')
        rcdb = (self.out / 'RESCUS' / rcd_name).read_bytes()
        files, dirs = T4.card((NAME, self.core), extra=[('RESCUS', 0x10, 0)])
        files['\\fpSup\\LOAD.LOG'] = b''
        dirs['\\fpSup\\RESCUS'] = []
        if with_rcd:
            files['\\fpSup\\RESCUS\\' + rcd_name] = rcdb
            dirs['\\fpSup\\RESCUS'] = [(rcd_name, 0x20, len(rcdb))]
        cam = T4.Camera(files, dirs)
        cam.boot()
        self.assertIsNone(cam.error)
        log = cam.loadlog()
        self.assertNotIn(T4.CODES['REPAIRED'], [c for c, *_ in log])
        self.assertNotIn(T4.CODES['CONFLICT'], [c for c, *_ in log])
        return T4, log

    def test_boots_under_loader_v4_and_lets_go_without_formats(self):
        T4, log = self.boot(False)
        self.assertIn((T4.CODES['RELEASED'], NAME), [(c, t) for c, _, _, t in log], log)

    def test_with_a_format_the_claims_and_the_bit_menu_go_in(self):
        """found 1, accepted 1, one row; then the claims, veneers and the bit-depth menu pass and the
        core reaches its menu rows (OCO: none here, the bare harness has no GUI -- the same point the
        fp core reaches with OG3K in this harness)"""
        T4, log = self.boot(True)
        texts = [t for c, _, _, t in log]
        self.assertIn('OCD01010100', texts, log)
        self.assertIn('OCO00000000', texts, log)

    def test_imx455_searches_find_the_donor_row_for_a_virtual_id(self):
        """lk_x3c / x5c / x0c (RESCUSTOM_PORT.md: the three IMX455-only per-mode tables): the shims run
        against the real search code.  A virtual id gets the donor's row (161 -> row 26 in all three),
        a real id goes straight down (217 -> 84), an id outside the range still misses (-1).  FN_DONOR is
        a stub answering 161 (ogc_donor: the vm's DONOR word)."""
        try:
            from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM
            from unicorn import arm_const as A
        except ImportError:
            self.skipTest('needs unicorn')
        core, facts = self.core, self.f
        L0, SC, sh = int(facts['layout0'], 16), int(facts['s_coord'], 16), facts['shims']
        S = facts['S']
        mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(0xC0000000, (len(self.img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(0xC0000000, self.img)
        lay = core[facts['img_off']: facts['img_off'] + (SC - L0) + 0x1000]
        mu.mem_write(L0, lay)                        # at its own coordinates: no pair rewrite needed
        WORK, STUB, OBJ, VM, DONE = 0x10000000, 0x10001000, 0x10002000, 0x10003000, 0x10004000
        mu.mem_map(WORK, 0x100000)
        put = lambda a, *v: mu.mem_write(a, struct.pack(f'<{len(v)}I', *v))
        put(STUB, 0xE3A000A1, 0xE12FFF1E)            # mov r0, #161; bx lr
        put(OBJ, 0xC0B98DE0, 0xC0BB05CC, 0xC0BB01C8)  # the sensor object 0xC343C5B4's three words
        put(VM + facts['VM']['DONOR'], 161)
        put(SC + S['VMID0'], 230)
        put(SC + S['NVM'], 1)
        put(SC + S['VMS'], (VM - SC) & 0xFFFFFFFF)
        put(SC + facts['fns']['DONOR'], STUB)
        hooks = {h['site']: h for h in facts['hooks']}

        def run(site, ident):
            h = hooks[f'0x{site:08X}']
            put(int(h['next'], 16), int(h['replay'], 16))
            mu.reg_write(A.UC_ARM_REG_SP, WORK + 0x80000)
            mu.reg_write(A.UC_ARM_REG_R0, OBJ)
            mu.reg_write(A.UC_ARM_REG_R1, ident)
            mu.reg_write(A.UC_ARM_REG_LR, DONE)
            mu.emu_start(int(h['to'], 16), DONE, count=2000)
            return mu.reg_read(A.UC_ARM_REG_R0)

        for site in (0xC032C658, 0xC032C6C0, 0xC032C728):
            with self.subTest(site=hex(site)):
                self.assertEqual(run(site, 230), 26)
                self.assertEqual(run(site, 217), 84)
                self.assertEqual(run(site, 231), 0xFFFFFFFF)
                self.assertEqual(run(site, 161), 26)

    def test_uhdc_declares_its_crop_factor(self):
        """UHDC carries SEC_CROP 248 (9568 / 3856: stock's largest UHD crop step), the others none; the
        core boots with it and accepts the file (the section is required: a core without it refuses)"""
        import rcd
        import ogc_layout as L
        for p in sorted((self.out / 'RESCUS').iterdir()):
            d = rcd.decode(p.read_bytes(), self.img, None)
            self.assertEqual(d['crop100'], 248 if p.name == 'UHDC.RCD' else 0, p.name)
        src = (HERE / 'ogc.c').read_text()
        self.assertIn('if (c) W(req + 0x48) = c;', src)
        T4, log = self.boot(True, 'UHDC.RCD')
        self.assertIn('OCD01010100', [t for c, _, _, t in log], log)

    def test_uhdc_live_view_is_the_recorded_crop(self):
        """UHDC: live view and every focus view show its 3840 x 2160 (2.5x) crop -- each stock 16:9
        window x 3840 / 9552 on both axes (camera 2026-11-11, RAM)"""
        import rcd
        import fpl_formats as F
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        mp = lambda p: word(self.img, C.FPL['mapping'] + 4 * p)
        cv = lambda p, o: word(self.img, cols[o] + 4 * mp(p))
        d = rcd.decode((self.out / 'RESCUS' / 'UHDC.RCD').read_bytes(), self.img, None)
        got = {p: dict(q) for ps, q, c in d['standby'] for p in ps if c != 3}     # 3: MOV only
        self.assertEqual(sorted(got), sorted(v for v, _ in F.LV_TWINS))
        k = 3840 / 9552
        for p, q in got.items():
            self.assertLessEqual(abs(q[0x20] - cv(p, 0x20) * k), 1.5, p)
            self.assertLessEqual(abs(q[0x28] - cv(p, 0x28) * k), 2.0, p)
            self.assertEqual((q[0x0C], q[0xD8], q[0x10], q[0xE0]),
                             (q[0x20] + 8, q[0x20] + 8, q[0x28] + 10, q[0x28] + 10), p)
        self.assertLessEqual(len(d['standby']), 8)

    def test_w48k_letterboxed_aspect_is_accepted(self):
        """W48K declares aspect 9: on the fp L the ratio shim answers it with the row's active size
        (4768:1680), so the live, recording and tap views frame what W48K records (camera 2026-12-16;
        aspect 5, the 21:9 still-size entry, warped them to 2.33:1); no other fp L format uses 9"""
        import rcd
        d = rcd.decode((self.out / 'RESCUS' / 'W48K.RCD').read_bytes(), self.img, None)
        self.assertEqual(d['aspect'], 9)
        others = {p.name: rcd.decode(p.read_bytes(), self.img, None)['aspect']
                  for p in (self.out / 'RESCUS').iterdir() if p.name != 'W48K.RCD'}
        self.assertNotIn(9, others.values(), others)
        # live view (p51) and every focus / half-press view (LV_TWINS) show the recorded band: each
        # stock 16:9 window's height scaled by (1920 / 1071) / (4784 / 1700)
        import fpl_formats as F
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        mp = lambda p: word(self.img, C.FPL['mapping'] + 4 * p)
        cv = lambda p, o: word(self.img, cols[o] + 4 * mp(p))
        k = (1920 / 1071) / (4784 / 1700)
        got = {}
        for pids, pairs, _ in d['standby']:
            for p in pids:
                got[p] = dict(pairs)
        self.assertEqual(sorted(got), sorted(v for v, _ in F.LV_TWINS))
        for p, q in got.items():
            self.assertLessEqual(abs(q[0x28] - cv(p, 0x28) * k), 1.0, p)
            if 0xE0 in q:                                  # a profile with its own +0xE0 window
                self.assertEqual((q[0x10], q[0xE0]), (q[0x28] + 10, q[0x28] + 10), p)
        T4, log = self.boot(True, 'W48K.RCD')
        self.assertIn('OCD01010100', [t for c, _, _, t in log], log)


# ==== OG4K in MOV (milestone 1, 2026-12-11: projects/fpl-port/MOV_CUSTOM_RES.md "OG4K in MOV") ====
# fp L addresses (the firmware the core runs against; fwtarget.fw of the fp ones in ogc.c)
FPL_FW = dict(GET_OBJ=0xC0055120, GET_FMT=0xC00594C8, GET_RES=0xC0059690, FR_GET=0xC0059728,
              CROP_GET=0xC00591D0, EXCL_MGR=0xC049AEB8, EXCL_RECOMPUTE=0xC049B0D8, LV_HOLDER=0xC0423E60,
              LVPUB=0xC0598788)
SETTINGS_PTR, SETTINGS = 0xC30751F0, 0xC3F00000          # [0xC3075194 + 0x5C] -> the live movie settings
SIG = (3840, 2160, 4, 1, 1, 2, 0, 3840, 2160)              # movsize.py: MOV UHD GOP's settings
REC_H = 0xC073F994                                          # MenuItemMovieRecSize UHD's height
GOP_H = [a + 4 for a in (0xC0BC1E28, 0xC0BC1E4C, 0xC0BC1E70, 0xC0BC1E94)]
ALLI_H = [a + 4 for a in (0xC0BC1C54, 0xC0BC1C78, 0xC0BC1C9C, 0xC0BC1CC0)]
LIVE_H = [REC_H] + GOP_H + ALLI_H
M3 = (0xC0B91A5C, 0xC0B91A60, 0xC0B93B44)                   # sensor mode 3's timing words and nominal fps
M3_STOCK = (0x026C0244, 0x000E102E, 30)
M3_RATE = {'29_97': M3_STOCK, '25': (0x05B40244, 0x000E1364, 25), '24': (0x03340244, 0x000E1434, 24),
           '23_98': (0x05DC0244, 0x000E1438, 24)}
MODE_W = 0xC0CBE804 + 8                                     # the stock MOV UHD 29.97 entry's mode (155 -> 3)
PLAY, OUTL = 0xC2F04998, 0xC0BF60BC                        # playback 640x480 entry, output list 4096x2160
LCD, PLANNER = 0xC00DBCD8, 0xC375E208                       # the display unit's set-up; the frame planner
COPY, MEMCPY, LEVEL_BACK = 0xC0436750, 0xC001510C, 0xC071D894
CFG_HDR = 48                                                # v4: the BIN settings area at file +48


def sec_off(data, typ):
    import ogc_layout as L
    ns, so = struct.unpack_from('<2I', data, L.RCD['NSEC'])
    for i in range(ns):
        t, off, ln, _ = struct.unpack_from('<4I', data, so + 16 * i)
        if t == typ:
            return off, ln
    raise KeyError(typ)


def with_record(core, label):
    """the core file with a BIN record naming `label` (ogc_save's bytes): the boot restores it"""
    import ogc_layout as L
    C = L.CFG
    cfg = bytearray(C['BYTES'])
    struct.pack_into('<3I', cfg, 0, L.CFG_MAGIC, L.CFG_VERSION, 0)
    cfg[C['SEL']:C['SEL'] + 8] = label.encode().ljust(8, b'\0')
    struct.pack_into('<I', cfg, C['SEL_STOCK'], 3)
    h = 0x811C9DC5
    for x in cfg[:C['SUM']]:
        h = ((h ^ x) * 0x01000193) & 0xFFFFFFFF
    struct.pack_into('<I', cfg, C['SUM'], h)
    return core[:CFG_HDR] + bytes(cfg) + core[CFG_HDR + C['BYTES']:]


@unittest.skipUnless(IMAGE.exists(), 'needs the fp L image')
class FplMovStaticTests(unittest.TestCase):
    """the OG4K row's MOV data against the image and the RAM recipe (mov32 / movsrc / movsize)"""
    @classmethod
    def setUpClass(cls):
        cls.core, cls.f, cls.out = built()
        cls.img = IMAGE.read_bytes()

    def test_og4k_mov_section_is_the_ram_recipe(self):
        import rcd
        import fpl_formats as F
        data = (self.out / 'RESCUS' / 'OG4K.RCD').read_bytes()
        d = rcd.decode(data, self.img, None)
        self.assertEqual(struct.unpack_from('<I', data, 0x2C)[0], 5)          # MINCORE: an older core refuses it
        m = d['mov']
        # p101 / p121 / p141 on mode 3, with the frame timing of modes 155..158 (29.97 / 25 / 24 / 23.98)
        self.assertEqual(m['entries'], [(2997, 101, 3 | 155 << 16), (2500, 121, 3 | 156 << 16), (2400, 141, 3 | 157 << 16),
                                        (2398, 161, 3 | 158 << 16)])
        self.assertEqual((m['size'], m['frames']), ((3840, 2160, 2560), 5))  # framepatch.py install 2560 5
        self.assertEqual([(a, s, v) for a, s, v in m['live']], [(a, 2160, 2560) for a in LIVE_H] + [(MODE_W, 155, 3)]
                         + [(MODE_W + 16, 159, 3), (MODE_W + 32, 160, 3), (MODE_W + 48, 161, 3)] + [(a, v, v) for a, v in zip(M3, M3_STOCK)]
                         + [(GOP_H[0] + 0x10, 0, 5), (GOP_H[0] + 0x1C, 118500, 438500)])     # 29.97 GOP = ALL-I
        play = [(PLAY + 4 * i, s, v) for i, (s, v) in enumerate(((640, 3840), (480, 2560), (3, 4), (1, 1), (0, 0)))]
        self.assertEqual(m['boot'], play + [(OUTL, 4096, 3840), (OUTL + 4, 2160, 2560)])
        # the playback / output UHD entries stay stock while live (stock UHD clips must still play)
        self.assertNotIn(0xC2F0495C + 4, [a for a, _, _ in m['live']])
        self.assertNotIn(0xC0BF60C4 + 4, [a for a, _, _ in m['live']])
        # p101's 3:2 picture, MOV only (condition 3), exactly mov32.py's CANVAS over its stock values
        g = [x for x in d['standby'] if x[2] == 3]
        self.assertEqual(g, [([101], [(0x0C, 3856), (0x10, 2570), (0x20, 3840), (0x28, 2560), (0xD8, 3856),
                                      (0xE0, 2570), (0xF8, 3190)], 3), ([121, 141, 161], F.MOV_P121, 3)])
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        row = word(self.img, C.FPL['mapping'] + 4 * 101)
        self.assertEqual({o: word(self.img, cols[o] + 4 * row) for o in F.MOV_P101_STOCK}, F.MOV_P101_STOCK)
        # p121 / p141 with their pairs = p101 with its own, but for the pid's own +0x30 cadence (25.0 / 24.0)
        cv = lambda p: {o: word(self.img, c + 4 * word(self.img, C.FPL['mapping'] + 4 * p)) for o, c in cols.items()}  # noqa: E731
        want = {**cv(101), **dict(F.MOV_P101)}
        for p, fps in ((121, 25.0), (141, 24.0), (161, 24.0)):
            got = {**cv(p), **dict(F.MOV_P121)}
            self.assertEqual({o for o in cols if got[o] != want[o]}, {0x30})
            self.assertEqual(struct.unpack('<f', struct.pack('<I', got[0x30]))[0], fps)
        # mode 3 is the 3:2 binned read at 29.97: the timing OG4K's donor 98 solves to at 29.97
        tt = {struct.unpack_from('<I', self.img, 0xC0B90FF8 + 0x20 * i - 0xC0000000)[0]:
              struct.unpack_from('<2I', self.img, 0xC0B90FF8 + 0x20 * i + 4 - 0xC0000000) for i in range(85)}
        e = next(e for e in d['entries'] if e['rank'] == 2997)
        self.assertEqual(tt[3], (e['w0'], e['w1']))

    def test_mov_section_is_checked(self):
        """rcd.decode refuses a MOV section without RFLAG_MOV / MINCORE 5, an optional one, a word whose
        stock is not the image's, an unknown rate (each a mutation of the real file)"""
        import rcd
        import ogc_layout as L
        data = bytearray((self.out / 'RESCUS' / 'OG4K.RCD').read_bytes())
        off, ln = sec_off(data, L.SEC_MOV)
        rcd.decode(bytes(data), self.img, None)

        def bad(fn):
            b = bytearray(data)
            fn(b)
            with self.assertRaises(rcd.RcdError) as cm:
                rcd.decode(rcd.reseal(bytes(b)), self.img, None)
            return cm.exception.why
        self.assertEqual(bad(lambda b: struct.pack_into('<I', b, L.RCD['FLAGS'], 1)), 'MOV')
        self.assertEqual(bad(lambda b: struct.pack_into('<I', b, L.RCD['MINCORE'], 4)), 'MOV')
        self.assertEqual(bad(lambda b: struct.pack_into('<I', b, off + 0x20, 2400 + 1)), 'MOV')
        self.assertEqual(bad(lambda b: struct.pack_into('<I', b, off + 0x20 + 12 * 4 + 4, 2161)), 'MOV')
        ns, so = struct.unpack_from('<2I', data, L.RCD['NSEC'])
        i = next(i for i in range(ns) if struct.unpack_from('<I', data, so + 16 * i)[0] == L.SEC_MOV)
        self.assertEqual(bad(lambda b: struct.pack_into('<I', b, so + 16 * i + 12, 0)), 'MOV')

    def test_mov_hook_sites_are_the_probes_and_the_picks_stay_last(self):
        hooks = [(int(h['site'], 16), h['kind'], int(h['replay'], 16)) for h in self.f['hooks']]
        names = {int(k, 16): v for k, v in self.f['hook_names'].items()}
        self.assertEqual([s for s, _, _ in hooks[-3:]], sorted(PICKS))       # pick12 still the last veneer
        self.assertLessEqual(len(hooks), 96)
        site = {names[s]: (s, k, r) for s, k, r in hooks if s in names}
        bl = lambda a: bl_target(a, word(self.img, a))                     # noqa: E731
        self.assertEqual(bl(0xC043BC98), 0xC043CF88)                       # the MOV table (+0x30)
        self.assertEqual(bl(0xC043BC2C), 0xC043CEC8)                       # the EIS one (+0x38)
        for n in ('frame1', 'frame2', 'frame3', 'frame4', 'frame5'):
            self.assertEqual(bl(site[n][0]), COPY, n)
            self.assertEqual(site[n][1:], (1, 0), n)                       # bl, the copier itself below
        self.assertEqual({site[n][0] for n in ('frame1', 'frame2', 'frame3', 'frame4', 'frame5')},
                         {0xC0436AB4, 0xC0437038, 0xC0437060, 0xC0437080, 0xC04370CC})
        self.assertEqual(word(self.img, 0xC0437264), 0xE8820003)           # stm r2, {r0, r1}
        self.assertEqual(self.img[0x71D890:0x71D894], bytes.fromhex('f7f43ce4'))   # Thumb blx memcpy
        self.assertEqual(word(self.img, 0xC02BE0C0), 0xFAF978F4)          # ARM blx 0xC011C498
        self.assertEqual(site['level'][1], 2)                             # tw
        self.assertEqual(self.img[0xDBCD8:0xDBCDC], bytes.fromhex('2de9f04b'))     # push.w {r4-r9, fp, lr}
        self.assertEqual(site['lcd'][:2], (LCD, 2))                       # tw
        self.assertEqual(self.img[0x12CB78:0x12CB7C], bytes.fromhex('2de90041'))   # push.w {r8, lr}
        self.assertEqual(site['vd'][:2], (0xC012CB78, 2))
        for n in ('framestm', 'level', 'shade', 'lcd', 'vd'):
            self.assertTrue(site[n][2], n)                                 # an explicit replay
        # every other caller of the copier: none (the five are all of them)
        callers = [0xC0000000 + o for o in range(0, 0x1000000, 4)
                   if (struct.unpack_from('<I', self.img, o)[0] & 0xFF000000) == 0xEB000000
                   and bl_target(0xC0000000 + o, struct.unpack_from('<I', self.img, o)[0]) == COPY]
        self.assertEqual(sorted(callers), sorted(site[n][0] for n in ('frame1', 'frame2', 'frame3', 'frame4', 'frame5')))


class MovRig:
    """the core file under plain unicorn at BLOCK: its shims at their run address (PC-relative S),
    its C (ogc_movh / ogc_pick / ogc_canvas ...) at BLOCK + fn_offs; S made by hand: one OG4K row
    with its SEC_MOV (the built OG4K.RCD in memory), one MOV entry"""
    BLOCK, WORK, DONE, STUB = 0x60000000, 0x10000000, 0x10F00000, 0x10E00000

    def __init__(self, core, facts, rcd_bytes, img, flag=2, mov_on=1):
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
        from unicorn import arm_const as A
        import ogc_layout as L
        self.A, self.f, self.L = A, facts, L
        mu = self.mu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        mu.mem_map(0xC0000000, (len(img) + 0xFFFF) & ~0xFFFF)
        mu.mem_write(0xC0000000, img)
        mu.mem_map(0xC3000000, 0x01000000)
        mu.mem_map(self.BLOCK, (facts['block'] + 0xFFFF) & ~0xFFFF)
        mu.mem_write(self.BLOCK, core)
        mu.mem_map(self.WORK, 0x01000000)
        L0, SC = int(facts['layout0'], 16), int(facts['s_coord'], 16)
        self.run = lambda coord: self.BLOCK + facts['img_off'] + (coord - L0)     # noqa: E731
        S = self.S = self.run(SC)
        Sx = facts['S']
        self.rcd = self.WORK + 0x80000
        mu.mem_write(self.rcd, rcd_bytes)
        m = self.rcd + sec_off(rcd_bytes, L.SEC_MOV)[0]
        row = S + 0x2000
        self.put(row + L.ROW['ASPECT'], 2)
        self.put(row + L.ROW['ON'], 1)
        self.put(row + L.ROW['STOCK'], 3)
        self.put(row + L.ROW['MOV'], m)
        mu.mem_write(row + L.ROW['LABEL'], b'OG4K\0\0\0\0')
        ent = S + 0x2400
        self.put(ent, 3, 101, 3, ent + L.MOVE['KEY'])
        mu.mem_write(ent + L.MOVE['KEY'], b'OG4K29_97FPS'.ljust(16, b'\0'))
        self.put(ent + L.MOVE['ROW'], 0, 2997)
        self.put(ent + L.MOVE['SKEY'], struct.unpack_from('<I', img, 0xC0CBE804 + 12 - 0xC0000000)[0], 0xC0CBE804)
        self.ent = ent
        for k, v in dict(FLAG=flag, CUR=1, NROWS=1, ROWS=0x2000, MOV_ON=mov_on, MOVN=1, MOVENT=0x2400,
                         PICKOK=1).items():
            self.put(S + Sx[k], v)
        self.put(S + facts['fns']['MOVH'], self.BLOCK + facts['fn_offs']['ogc_movh'])
        self.put(S + facts['fns']['PICK'], self.BLOCK + facts['fn_offs']['ogc_pick'])
        self.put(SETTINGS_PTR, SETTINGS)
        self.put(SETTINGS, *SIG)
        if mov_on:                                   # the tables as mov_apply leaves them
            for a in LIVE_H:
                self.put(a, 2560)
            self.put(MODE_W, 3)
            self.put(SETTINGS + 4, 2560)
            self.put(SETTINGS + 0x20, 2560)
        self.hooks = {h['site']: h for h in facts['hooks']}
        self.names = {v: k for k, v in facts['hook_names'].items()}     # name -> its site
        self.seen = []
        mu.hook_add(UC_HOOK_CODE, self._stub, begin=self.STUB, end=self.STUB)
        mu.hook_add(UC_HOOK_CODE, lambda uc, a, n, d: uc.emu_stop(), begin=self.DONE, end=self.DONE)
        mu.hook_add(UC_HOOK_CODE, self._stub, begin=LEVEL_BACK, end=LEVEL_BACK)

    def put(self, a, *v):
        self.mu.mem_write(a, struct.pack(f'<{len(v)}I', *(x & 0xFFFFFFFF for x in v)))

    def w(self, a, n=1):
        v = struct.unpack(f'<{n}I', self.mu.mem_read(a, 4 * n))
        return v if n > 1 else v[0]

    def sw(self, k):
        return self.w(self.S + self.f['S'][k])

    def _stub(self, uc, a, n, d):
        A = self.A
        self.seen.append(tuple(uc.reg_read(r) for r in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2,
                                                       A.UC_ARM_REG_R3, A.UC_ARM_REG_R4, A.UC_ARM_REG_LR,
                                                       A.UC_ARM_REG_SP, A.UC_ARM_REG_CPSR)) + (a,))
        uc.emu_stop()

    def hook(self, name, below):
        """the hook's shim run address; its S.NEXT word = `below` ('replay': its own replay)"""
        site = self.names[name]                          # the MOV hooks' sites are fp L ones (NATIVE_SITES)
        if site not in self.hooks:                       # an fp site: where it is on the fp L
            import build_v3_rescustom as B
            site = f'0x{B._fw(int(site, 16)):08X}'
        h = self.hooks[site]
        self.put(self.run(int(h['next'], 16)), self.run(int(h['replay'], 16)) if below == 'replay' else below)
        return self.run(int(h['to'], 16))

    def go(self, pc, **regs):
        A = self.A
        self.mu.reg_write(A.UC_ARM_REG_SP, self.WORK + 0x7FF00)
        self.mu.reg_write(A.UC_ARM_REG_LR, self.DONE)
        for k, v in regs.items():
            self.mu.reg_write(getattr(A, 'UC_ARM_REG_' + k.upper()), v & 0xFFFFFFFF)
        self.seen = []
        self.mu.emu_start(pc, self.DONE, count=200000)
        return self.mu.reg_read(A.UC_ARM_REG_R0)


@unittest.skipUnless(IMAGE.exists(), 'needs the fp L image')
class FplMovShimTests(unittest.TestCase):
    """each new MOV shim with the real ogc_movh / ogc_pick behind it (unicorn), and the probes' rules:
    the stock case and the gated-off case are part of each test (a stub that ignored FLAG, MOV_ON or the
    pool entry's fingerprint fails them)"""
    @classmethod
    def setUpClass(cls):
        try:
            import unicorn                                         # noqa: F401
        except ImportError:
            raise unittest.SkipTest('needs unicorn')
        cls.core, cls.f, cls.out = built()
        cls.img = IMAGE.read_bytes()
        cls.rcdb = (cls.out / 'RESCUS' / 'OG4K.RCD').read_bytes()

    def rig(self, **k):
        return MovRig(self.core, self.f, self.rcdb, self.img, **k)

    UHD = (3840, 2160, 0, 0, 3840, 2160, 1, 6, 8294400, 1, 1)       # 0xC2F31298 + 0x134 (the recording's)

    def frame(self, r, entry, name='frame1'):
        W = r.WORK
        r.put(W + 0x200, *entry)
        r.mu.mem_write(W + 0x100, bytes(0x40))
        pc = r.hook(name, COPY)
        r.go(pc, r0=W + 0x100, r1=W + 0x200, r2=0x51501000, r3=7, r4=0x4444)
        self.assertEqual(r.mu.reg_read(r.A.UC_ARM_REG_R4), 0x4444)
        self.assertEqual(r.mu.reg_read(r.A.UC_ARM_REG_SP), W + 0x7FF00)
        return r.w(W + 0x100, 13)

    def test_frame_copies_take_the_tall_frames(self):
        """framepatch.py install 2560 5 1: the 4K fmt-1 x6 bank-1 copy -> 2560 rows, 3840 x 2560 bytes, 5
        frames; FHD stays; live view's 1620x911 / 320x180 -> 1080 / 213; nothing at FLAG 1 or with the
        MOV words out (MOV_ON 0)"""
        r = self.rig()
        got = self.frame(r, self.UHD)
        self.assertEqual(got, (0x51501000, 3840, 2560, 0, 0, 3840, 2560, 1, 5, 3840 * 2560, 1, 1, 7))
        self.assertEqual(r.sw('MOV_FRM'), 1)
        for n in ('frame2', 'frame3', 'frame4', 'frame5'):
            self.assertEqual(self.frame(r, self.UHD, n)[2], 2560, n)
        fhd = (1920, 1080, 0, 0, 1920, 1080, 1, 6, 2088960, 1, 1)
        self.assertEqual(self.frame(r, fhd)[1:12], fhd)
        uhd5 = self.UHD[:7] + (4,) + self.UHD[8:]                  # not the recording's x6 pool
        self.assertEqual(self.frame(r, uhd5)[1:12], uhd5)
        lv = (1620, 911, 0, 0, 1620, 911, 3, 4, 2951640, 1, 0)
        self.assertEqual(self.frame(r, lv)[1:12], (1620, 1080, 0, 0, 1620, 1080) + lv[6:])
        th = (320, 180, 0, 0, 320, 180, 3, 4, 115200, 1, 0)
        self.assertEqual(self.frame(r, th)[1:12], (320, 213, 0, 0, 320, 213) + th[6:])
        # the take's preview copy (fmt 0, x4, bank 0): the whole 3:2 frame squeezed -> 1620 columns, so
        # tap-to-focus's view is 3:2 too (camera 2026-12-16); other 1920x1080 entries stay
        pv = (1920, 1080, 0, 0, 1920, 1080, 0, 4, 4177920, 1, 0)
        self.assertEqual(self.frame(r, pv)[1:12], (1620, 1080, 0, 0, 1620, 1080) + pv[6:])
        for other in (pv[:6] + (3,) + pv[7:], pv[:7] + (6,) + pv[8:], pv[:10] + (1,)):
            self.assertEqual(self.frame(r, other)[1:12], other)
        for k in (dict(flag=1), dict(mov_on=0)):
            q = self.rig(**k)
            self.assertEqual(self.frame(q, self.UHD)[1:12], self.UHD, k)
            self.assertEqual(self.frame(q, lv)[1:12], lv, k)
            self.assertEqual(self.frame(q, pv)[1:12], pv, k)
        # CinemaDNG (FLAG 1), a format that is not 3:2: the 3:2 base profile's take preview copies
        # 1620x1080 fmt 0 / 320x213 -> rows for the row's aspect, as the recording view frames it
        # (W48K aspect 5 = 21:9: 694 / 137, camera 2026-12-16; 16:9: stock's 911 / 180); live view's
        # own (bank 1) and a 3:2 row's stay
        dpv = (1620, 1080, 0, 0, 1620, 1080, 0, 4, 4177920, 1, 0)
        dth = (320, 213, 0, 0, 320, 213, 3, 4, 76800, 1, 0)
        for asp, ph, th_h in ((5, 694, 137), (3, 911, 180), (9, 571, 113)):
            q = self.rig(flag=1, mov_on=0)
            q.put(q.S + 0x2000 + q.L.ROW['ASPECT'], asp)
            q.put(q.S + 0x2000 + q.L.ROW['AW'], 4768, 1680)          # W48K's active size (aspect 9)
            self.assertEqual(self.frame(q, dpv)[1:12], (1620, ph, 0, 0, 1620, ph) + dpv[6:], asp)
            self.assertEqual(self.frame(q, dth)[1:12], (320, th_h, 0, 0, 320, th_h) + dth[6:], asp)
        self.assertEqual(self.frame(q, dpv[:10] + (1,))[1:12], dpv[:10] + (1,))
        self.assertEqual(self.frame(q, self.UHD)[1:12], self.UHD)
        q = self.rig(flag=1, mov_on=0)                               # OG4K / OG48K: 3:2, right as it is
        self.assertEqual(self.frame(q, dpv)[1:12], dpv)
        self.assertEqual(self.frame(q, dth)[1:12], dth)

    def test_the_refresh_store_is_done_then_fixed(self):
        """0xC0437264 `stm r2, {r0, r1}` -> bl framestm: the store happens, then the slot (r2 - 0x28, its
        entry ip - 0x24) gets the same rule; back to the caller through the replay"""
        r = self.rig()
        W, slot = r.WORK, r.WORK + 0x400
        r.put(W + 0x200, *self.UHD)
        r.put(slot + 4, *self.UHD[:9])                     # the first nine words: the three stm! before it
        pc = r.hook('framestm', 'replay')
        r.go(pc, r0=1, r1=1, r2=slot + 0x28, ip=W + 0x200 + 0x24, r4=0x4444)
        self.assertEqual(r.w(slot + 4, 11), (3840, 2560, 0, 0, 3840, 2560, 1, 5, 3840 * 2560, 1, 1))
        self.assertEqual(r.mu.reg_read(r.A.UC_ARM_REG_R4), 0x4444)
        q = self.rig(flag=1)
        q.put(W + 0x200, *self.UHD)
        q.put(slot + 4, *self.UHD[:9])
        q.go(q.hook('framestm', 'replay'), r0=1, r1=1, r2=slot + 0x28, ip=W + 0x200 + 0x24)
        self.assertEqual(q.w(slot + 4, 11), self.UHD)

    def outd(self, r, idx=0):
        """the main output descriptor hook (r0 obj, r1 idx): (r0 back, whether it went down to stock)"""
        W = r.WORK
        r.put(r.S + self.f['fns']['OUT'], r.BLOCK + self.f['fn_offs']['ogc_out'])
        D = 0xC3F00000 + 0x100 * idx                               # the hook takes RAM descriptors only
        r.put(W + 0xC00 + 8 * idx, D)                              # obj: idx -> the stock descriptor
        r.put(D, *((1620, 911) if idx == 0 else (320, 180)), *range(9))
        got = r.go(r.hook('out', r.STUB), r0=W + 0xC00, r1=idx)
        return got, bool(r.seen)

    def test_ratio_nine_is_the_rows_own(self):
        """the ratio shim (aspect -> {w, h}): fp L aspect 9 = the live row's active size (W48K 4768x1680,
        camera 2026-12-16); 9 with no row of ours live, and every stock enum, go down to the firmware"""
        r = self.rig(flag=1, mov_on=0)
        row = r.S + 0x2000
        r.put(row + r.L.ROW['ASPECT'], 9)
        r.put(row + r.L.ROW['AW'], 4768, 1680)
        r.put(r.S + self.f['S']['ASPECT'], 9)
        got = r.go(r.hook('ratio', r.STUB), r0=9)
        self.assertFalse(r.seen)
        self.assertEqual(got, row + r.L.ROW['AW'])
        self.assertEqual(r.w(got, 2), (4768, 1680))
        for asp, a in ((0, 9), (9, 5), (9, 3)):                      # S.ASPECT, the enum asked
            r.put(r.S + self.f['S']['ASPECT'], asp)
            r.go(r.hook('ratio', r.STUB), r0=a)
            self.assertEqual(len(r.seen), 1, (asp, a))
            self.assertEqual(r.seen[0][0], a)

    def test_out_template_only_in_cinemadng(self):
        """ogc_out: CinemaDNG (FLAG 1) gets the 1080 / 213-row template; live in MOV (FLAG 2) the firmware
        keeps its own descriptor -- our copy there stalled the UI at every take (card r34, 2026-12-16:
        slow counter, ~30 s hang at stop; with the hook off the take stopped at once, view still 3:2)"""
        q = self.rig(flag=1)
        got, down = self.outd(q)
        self.assertFalse(down)
        self.assertEqual(q.w(got, 2), (1620, 1080))
        self.assertEqual(q.sw('OUT_HITS'), 1)
        got, down = self.outd(q, 2)
        self.assertEqual((down, q.w(got, 2)), (False, (320, 213)))
        r = self.rig()
        got, down = self.outd(r)
        self.assertTrue(down)
        self.assertEqual(r.seen[0][:2], (r.WORK + 0xC00, 0))
        self.assertEqual(r.sw('OUT_HITS'), 0)

    def level(self, r, settings_h):
        W = r.WORK
        sps = bytes([0, 0, 0, 0x10, 0x67, 0x64, 0x00, 51]) + bytes(range(248))
        r.mu.mem_write(W + 0x700, sps)
        r.mu.mem_write(W + 0x600, bytes(0x100))
        r.put(SETTINGS + 4, settings_h)
        pc = r.hook('level', MEMCPY)
        r.go(pc, r0=W + 0x600, r1=W + 0x700, r2=0x100, lr=0x5555)
        self.assertEqual(len(r.seen), 1, 'back at 0xC071D894')
        r0, r1, r2, r3, r4, lr, sp, cpsr, at = r.seen[0]
        self.assertEqual((at, lr, cpsr & 0x20, r0, r1, r2), (LEVEL_BACK, LEVEL_BACK | 1, 0x20, W + 0x600,
                                                            W + 0x700, 0x100))
        self.assertEqual(sp, W + 0x7FF00)
        got = bytes(r.mu.mem_read(W + 0x600, 0x100))
        self.assertEqual(got[:7] + got[8:], sps[:7] + sps[8:])            # memcpy's copy
        return got[7]

    def test_level_6_0_for_a_frame_above_level_5_1(self):
        """levelpatch.py: the avcC writer's copy, level_idc 51 -> 60 when the live settings' frame is more
        than 36,864 macroblocks (3840x2560: 38,400); 3840x2160 (32,400) and FLAG 1 keep 51"""
        self.assertEqual(self.level(self.rig(), 2560), 60)
        self.assertEqual(self.level(self.rig(), 2160), 51)
        self.assertEqual(self.level(self.rig(flag=1), 2560), 51)

    ENC, PV = 0x51501000, 0x54477000                                 # the take's frames / its preview (camera)

    def lcd_desc(self, r, unit=3, kind=0xE, size=(3840, 2160), crop=None, first=None, pv=(1280, 720), fhd=1, fmt=0, n=3):
        """the planner as in a UHDC 59.94 take and the description the firmware hands to 0xC00DBCD8"""
        r.put(r.S + self.f['S']['MOV_FHD'], fhd)
        r.put(PLANNER + 0x18, self.ENC, 3840, 2160, 0, 0, 3840, 2160, 1, 6, 8294400, 1, 1, 0)
        r.put(PLANNER + 0x4C, self.PV, *pv, 0, 0, *pv, fmt, n, 2 * pv[0] * pv[1], 1, 0, 1)
        d = bytearray(0xAC)
        first = self.ENC if first is None else first
        struct.pack_into('<21I', d, 0, *[(first + 8294400 * (k % 6) - 0x40000000) >> 2 for k in range(21)])
        struct.pack_into('<I', d, 0x58, 0x1FFFFF)
        struct.pack_into('<6H', d, 0x64, *size, *(crop or size + (0, 0)))
        d[0x83], d[0x84] = unit, kind
        r.mu.mem_write(r.WORK + 0x1000, bytes(d))
        return bytes(d)

    def lcd(self, r):
        r.go(r.hook('lcd', r.STUB), r0=r.WORK + 0x1000, r4=0x4444)
        self.assertEqual(len(r.seen), 1)
        self.assertEqual((r.seen[0][0], r.seen[0][4], r.seen[0][5], r.seen[0][6]),
                         (r.WORK + 0x1000, 0x4444, r.DONE, r.WORK + 0x7FF00))
        return bytes(r.mu.mem_read(r.WORK + 0x1000, 0xAC))

    def test_the_lcd_of_a_uhdc_high_rate_take_gets_the_preview(self):
        """previewfeed.py: unit 3, kind E, 3840x2160 on planner slot 0 -> the preview's buffers in turn, the
        one before the counter's, its size, kind C; every other description passes as it is; S.LCDLOG has each"""
        for pv, cnt in (((1280, 720), 3), ((640, 360), 4)):
            r = self.rig()
            was = self.lcd_desc(r, pv=pv, n=cnt)
            got = self.lcd(r)
            n = 2 * pv[0] * pv[1]
            self.assertEqual(struct.unpack_from('<21I', got),
                             tuple((self.PV + n * ((k % 6 - 1) % cnt) - 0x40000000) >> 2 for k in range(21)))
            self.assertEqual(struct.unpack_from('<6H', got, 0x64), pv + pv + (0, 0))
            self.assertEqual((got[0x83], got[0x84]), (3, 0xC))
            self.assertEqual(got[0x54:0x64] + got[0x70:0x84] + got[0x85:], was[0x54:0x64] + was[0x70:0x84] + was[0x85:])
            self.assertEqual(r.sw('MOV_LCD'), 1)
            self.assertEqual(self.lcd(r), got)                          # the firmware's re-apply: as it is
            self.assertEqual(r.sw('MOV_LCD'), 1)
            log = r.w(r.S + self.f['S']['LCDLOG'], 4)
            self.assertEqual((r.sw('LCDLOG_N'), log), (2, (3840 | 2160 << 16, 0x4540400, pv[0] | pv[1] << 16,
                             struct.unpack_from('<I', got)[0] | 1 << 28)))
        r = self.rig()                                                  # a part of the frame: the same part
        self.lcd_desc(r, crop=(1920, 1080, 960, 540))
        self.assertEqual(struct.unpack_from('<6H', self.lcd(r), 0x64), (1280, 720, 640, 360, 320, 180))
        for k, rk, why in ((dict(unit=0), {}, None), (dict(kind=0xC), {}, 1), ({}, dict(flag=1), 2),
                           ({}, dict(mov_on=0), 2), (dict(fhd=0), {}, 3), (dict(size=(1920, 1080)), {}, 4),
                           (dict(first=0x50000000), {}, 5), (dict(pv=(1920, 1080)), {}, 6), (dict(fmt=3), {}, 6),
                           (dict(n=6), {}, 6)):
            r = self.rig(**rk)
            was = self.lcd_desc(r, **k)
            self.assertEqual(self.lcd(r), was, (k, rk))
            self.assertEqual((r.sw('LCDLOG_N'), r.w(r.S + self.f['S']['LCDLOG'] + 4) >> 28), (why is not None, why or 0))
        for _ in range(9):                                              # the log wraps inside its 8 entries
            self.lcd(r)
        self.assertEqual((r.sw('LCDLOG_N'), r.w(r.S + self.f['S']['LCDLOG'] + 64)), (10, r.w(r.S + 0x5FC)))
        self.assertEqual(self.f['S']['LCDLOG'] + 64, 0x5FC)

    def test_the_hold_at_the_stop_gets_the_same_frame_of_the_preview(self):
        """camera 2026-12-22 (r42's S.LCDLOG 30, 31): at the stop, the planner live view's again, the firmware
        points every slot at one finished encoder buffer (0x4934C00, the third) -> the preview's of that frame; then
        live view (kind C) forgets the take, so the same request later stays (playback).  A slot that is
        empty counts as the first; a first slot that is not one of the six leaves the description alone"""
        def request(r, words, size=(3840, 2160), kind=0xE):
            self.lcd_desc(r)
            r.put(PLANNER + 0x18, 0x49801000, 1620, 911, 0, 0, 1620, 911, 0, 4, 0x3FC000, 1, 1, 3)
            r.put(PLANNER + 0x4C, *[0] * 13)
            r.put(r.WORK + 0x1000, *words)
            r.mu.mem_write(r.WORK + 0x1064, struct.pack('<6H', *size, *size, 0, 0))
            r.mu.mem_write(r.WORK + 0x1084, bytes([kind]))
            was = bytes(r.mu.mem_read(r.WORK + 0x1000, 0xAC))
            return was, self.lcd(r)
        enc = [0x4540400 + 0x1FA400 * k for k in range(6)]
        pv = [0x511DC00 + 0x70800 * k for k in range(3)]
        for k in range(6):
            r = self.rig()
            self.lcd_desc(r)
            self.lcd(r)                                                 # the take
            r.go(r.hook('lcd', r.STUB), r0=r.WORK + 0x1000)             # our own set-up again: still known
            was, got = request(r, [enc[k]] * 21)
            self.assertEqual(struct.unpack_from('<21I', got), (pv[(k - 1) % 3],) * 21, k)
            self.assertEqual((struct.unpack_from('<6H', got, 0x64), got[0x84]), ((1280, 720, 1280, 720, 0, 0), 0xC))
            was, got = request(r, [enc[k]] + [0xF0000000] * 20)
            self.assertEqual(struct.unpack_from('<21I', got), (pv[(k - 1) % 3],) * 21, k)
            was, got = request(r, [enc[k] + 1] + [enc[k]] * 20)
            self.assertEqual(got, was)
            was, got = request(r, [0x2600400] * 21, (1620, 911), 0xC)   # live view
            self.assertEqual(got, was)
            was, got = request(r, [enc[k]] * 21)
            self.assertEqual(got, was)
        r = self.rig()                                                  # no take before it
        was, got = request(r, [enc[2]] * 21)
        self.assertEqual(got, was)

    def test_the_writers_distance_is_measured_and_followed(self):
        """MH_VD: encoder ring 6, preview ring 3, started 0..2 frames apart -> after six VDs in a row the LCD's
        slots point at the preview's last finished buffer (camera: the LCD's index is the encoder's - 1); no change for a passing glitch,
        during the hold, with live view's rings, or without a take; the re-applied set-up and the hold at the
        stop keep the distance; the next take starts from 1"""
        PV = [0x511DC00 + 0x70800 * k for k in range(3)]
        SLOT = [0x30190190, 0x30190194, 0x30190198, 0x3019019C, 0x30191100, 0x30191104]

        def vd(r, f, d, cfg=(5, 2)):
            r.put(0x30220074, cfg[0])
            r.put(0x30220210, cfg[1])
            r.put(0x301832E8, 0x30200 | f % 6)
            r.put(0x301835E8, 0x100 | (f - d) % 3)
            r.go(r.hook('vd', r.STUB), r0=1, r1=2, r4=0x4444)
            self.assertEqual((r.seen[0][0], r.seen[0][1], r.seen[0][4], r.seen[0][5], r.seen[0][6]),
                             (1, 2, 0x4444, r.DONE, r.WORK + 0x7FF00))
            return [r.w(a) for a in SLOT]

        def take(r):
            self.lcd_desc(r)
            got = struct.unpack_from('<21I', self.lcd(r))
            for a, v in zip(SLOT, got):
                r.put(a, v)
            r.put(0x301902C0, 0x072C0222)
            return list(got[:6])

        def right(slots, d):        # encoder on f, the LCD's index f - 1, the preview's writer on f - d: the one before
            return all(slots[(f - 1) % 6] == PV[(f - d - 1) % 3] for f in range(6))
        for d in range(3):
            r = self.rig()
            r.mu.mem_map(0x30180000, 0x20000)
            r.mu.mem_map(0x30220000, 0x1000)
            zero = [0] * 6
            self.assertEqual(vd(r, 1, d), zero)                         # no take
            first = take(r)
            self.assertTrue(right(first, 1))
            for f in range(5):
                self.assertEqual(vd(r, f, d), first)
            self.assertEqual(vd(r, 5, 1), first)                        # a glitch: the count starts again
            for f in range(5):
                self.assertEqual(vd(r, f, d, (3, 3)), first)            # live view's rings
                self.assertEqual(vd(r, f, d), first)
            got = vd(r, 5, d)
            self.assertTrue(right(got, d), d)
            self.assertEqual((r.sw('LCD_D'), r.sw('LCD_FIX')), (d, int(d != 1)))
            for f in range(20):
                self.assertEqual(vd(r, f, d), got)
            self.assertEqual(r.sw('LCD_FIX'), int(d != 1))
            self.assertEqual(take(r), got)                              # the same take set up again
            self.lcd_desc(r)                                            # the hold: encoder buffer 4
            r.put(r.WORK + 0x1000, *[0x4540400 + 0x1FA400 * 4] * 21)
            held = struct.unpack_from('<21I', self.lcd(r))
            self.assertEqual(held, (PV[(4 - d) % 3],) * 21)
            for a in SLOT:
                r.put(a, held[0])
            for f in range(9):
                self.assertEqual(vd(r, f, d + 1), [held[0]] * 6)
            self.lcd_desc(r, kind=0xC, size=(1620, 911))                # live view, then the next take
            self.lcd(r)
            self.assertEqual(take(r), first)
            self.assertEqual(r.sw('LCD_D'), 1)

    def lcd_set_up(self, fhd):
        """the firmware's own 0xC00E64D0 -> 0xC00DBCD8 with the hook in front of the latter, on a display
        library description of the take; what it hands to its register writers, kind and sync"""
        import unicorn
        from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_UNMAPPED
        from unicorn import arm_const as A
        real = unicorn.Uc

        def a15(arch, mode):                                            # sdiv / VFP, as the camera's A9 code needs
            u = real(arch, mode)
            u.ctl_set_cpu_model(A.UC_CPU_ARM_CORTEX_A15)
            return u
        with mock.patch.object(unicorn, 'Uc', a15):
            r = self.rig()
        mu, got = r.mu, {}
        mu.reg_write(A.UC_ARM_REG_C1_C0_2, mu.reg_read(A.UC_ARM_REG_C1_C0_2) | 0xF << 20)
        mu.reg_write(A.UC_ARM_REG_FPEXC, 0x40000000)
        self.lcd_desc(r, fhd=fhd)                                       # the planner
        mu.mem_map(0x30000000, 0x400000)
        mu.hook_add(UC_HOOK_MEM_UNMAPPED, lambda uc, t, a, n, v, d: uc.mem_map(a & ~0xFFFF, 0x10000) or True)
        r.put(0x30190000, 0x38070)
        r.put(0x30190014, 0x03370222)
        r.put(0x301902C0, 0x072C0222)
        o = bytearray(0x9C)
        struct.pack_into('<IB', o, 0, 3, 21)
        struct.pack_into('<21I', o, 8, *[self.ENC + 8294400 * (k % 6) for k in range(21)])
        struct.pack_into('<6H2I8H', o, 0x60, 3840, 2160, 3840, 2160, 0, 0, 0, 1, 0, 0, 1024, 600, 1024, 576, 0, 12)
        struct.pack_into('<I', o, 0x94, 3)
        mu.mem_write(r.WORK + 0x3000, bytes(o))

        def ret0(uc, a, n, d):                                          # the semaphore's take / give
            uc.reg_write(A.UC_ARM_REG_R0, 0)
            uc.reg_write(A.UC_ARM_REG_PC, uc.reg_read(A.UC_ARM_REG_LR))

        def args(uc, a, n, d):
            regs = [uc.reg_read(x) for x in (A.UC_ARM_REG_R0, A.UC_ARM_REG_R1, A.UC_ARM_REG_R2, A.UC_ARM_REG_R3)]
            got[a] = regs + list(struct.unpack('<3I', uc.mem_read(uc.reg_read(A.UC_ARM_REG_SP), 12)))
        for a in (0xC0016B54, 0xC0016BE4):
            mu.hook_add(UC_HOOK_CODE, ret0, begin=a, end=a)
        for a in (0xC00E4950, 0xC00E51D8, 0xC00E5270):
            mu.hook_add(UC_HOOK_CODE, args, begin=a, end=a)
        shim = r.hook('lcd', 'replay')

        def enter(uc, a, n, d):                                         # the site's B.W and its veneer
            uc.reg_write(A.UC_ARM_REG_CPSR, uc.reg_read(A.UC_ARM_REG_CPSR) & ~0x20)
            uc.reg_write(A.UC_ARM_REG_PC, shim)
        mu.hook_add(UC_HOOK_CODE, enter, begin=LCD, end=LCD)
        self.assertEqual(r.go(0xC00E64D1, r0=r.WORK + 0x3000), 0)
        self.assertEqual(mu.reg_read(A.UC_ARM_REG_SP), r.WORK + 0x7FF00)
        g, s0, s4 = (got[a] for a in (0xC00E4950, 0xC00E51D8, 0xC00E5270))
        return dict(steps=(g[3], g[4]), pitch=g[6], slots=s0[:4] + s4[:2], kind=r.w(0x301902C0) >> 16 & 15,
                    lsync=r.w(0x30190068))

    def test_the_firmwares_own_set_up_makes_the_cameras_registers(self):
        """behind the hook the firmware arrives at the registers that showed a live picture in a UHDC 59.94
        take (camera 2026-12-22); without the rule at the frozen take's (steps, pitch, slots, kind read there)"""
        pv = [0x51FEC00, 0x511DC00, 0x518E400]                         # three, the one before the counter's
        self.assertEqual(self.lcd_set_up(1), dict(steps=(0x500, 0x500), pitch=0x280, slots=pv + pv, kind=0xC,
                                                  lsync=0x100001))
        got = self.lcd_set_up(0)
        got.pop('lsync')                                                # from the display timing, not set up here
        self.assertEqual(got, dict(steps=(0xF00, 0xF00), pitch=0x780, kind=0xE, slots=[
            0x4540400, 0x473A800, 0x4934C00, 0x4B2F000, 0x4D29400, 0x4F23800]))

    def test_the_high_rate_preview_copy_is_1280x720(self):
        """MOV on an FHD key: the take's preview copy 640x360 (fmt 0, x4, bank 0) -> 1280x720 x3; else untouched"""
        pv = (640, 360, 0, 0, 640, 360, 0, 4, 460800, 1, 0)
        r = self.rig()
        self.assertEqual(self.frame(r, pv)[1:12], pv)
        r.put(r.S + self.f['S']['MOV_FHD'], 1)
        self.assertEqual(self.frame(r, pv)[1:12], (1280, 720, 0, 0, 1280, 720, 0, 3, 1843200, 1, 0))
        for o in (pv[:6] + (3,) + pv[7:], pv[:7] + (6,) + pv[8:], pv[:10] + (1,)):
            self.assertEqual(self.frame(r, o)[1:12], o)

    def shade(self, r, obj):
        W = r.WORK
        r.put(W + 0x800, *obj)
        pc = r.hook('shade', r.STUB)
        r.go(pc, r0=W + 0x800, r4=0x4444)
        self.assertEqual(len(r.seen), 1)
        r0, r1, r2, r3, r4, lr, sp, cpsr, at = r.seen[0]
        self.assertEqual((r0, r4, lr, sp), (W + 0x800, 0x4444, r.DONE, W + 0x7FF00))   # a tail call
        return r.w(W + 0x800, 6)

    def test_shading_centre_outside_the_frame_is_put_in_the_middle(self):
        """shadobj.py install 1: the 3:2 recording's object {3856, 2570, 2, 2, 1928, -6773110} -> centre y
        1285; live view's {1928, 1082, 0, 96, 963, 542} passes; FLAG 1 passes the garbage untouched"""
        rec = (3856, 2570, 2, 2, 1928, 0xFF98A68A)
        self.assertEqual(self.shade(self.rig(), rec)[5], 1285)
        self.assertEqual(self.shade(self.rig(), rec[:5] + (2571,))[5], 1285)
        lv = (1928, 1082, 0, 96, 963, 542)
        self.assertEqual(self.shade(self.rig(), lv), lv)
        self.assertEqual(self.shade(self.rig(flag=1), rec)[5], 0xFF98A68A)
        # with no layer below, the way down is the wrapper itself (chain_next of the blx: Thumb)
        h = next(h for h in self.f['hooks'] if h['site'] == '0xC02BE0C0')
        self.assertEqual(word(self.img, 0xC02BE0C0) >> 24, 0xFA)
        self.assertTrue(int(h['replay'], 16))

    def pick(self, r, key, name='movpick', crop=100):
        """(the shim's own answer or None when it went to the stock lookup, the key the lookup got)"""
        W = r.WORK
        r.mu.mem_write(W + 0x900, key.encode().ljust(16, b'\0'))
        r.put(W + 0xB00 + 0x48, crop)
        pc = r.hook(name, r.STUB)
        got = r.go(pc, r0=W + 0xA00, r1=W + 0x900, r4=W + 0xB00, r6=0x6666)
        self.assertEqual(r.mu.reg_read(r.A.UC_ARM_REG_R4), W + 0xB00)
        if r.seen:
            self.assertEqual(r.seen[0][:2], (W + 0xA00, W + 0x900))       # the stock lookup's r0, r1
            self.assertEqual(r.seen[0][5], r.DONE)                        # ... called as by the builder
        return (got if not r.seen else None), bytes(r.mu.mem_read(W + 0x900, 16)).rstrip(b'\0').decode()

    def test_mov_pick_hands_the_stock_entry_with_the_mov_words_in(self):
        """movpick (bl C043BC98, request in r4): OG4K29_97FPS at crop 1.00 -> the MOV words in (the stock
        entry's mode 155 -> 3 among them) and the stock lookup with UHD29_97FPS: the firmware gets its own
        entry 0xC0CBE804 (the core's own froze card r33); another key of ours (48p, EIS, a crop step) ->
        the stock key with the words out; a stock key -> untouched; FLAG 1 -> untouched"""
        r = self.rig(mov_on=0)
        self.assertEqual((r.w(REC_H), r.w(MODE_W)), (2160, 155))
        self.assertEqual(self.pick(r, 'OG4K29_97FPS'), (None, 'UHD29_97FPS'))
        self.assertEqual((r.sw('MOV_ON'), r.w(REC_H), r.w(GOP_H[0]), r.w(ALLI_H[3]), r.w(SETTINGS + 4),
                          r.w(MODE_W), r.sw('PICKOK'), r.sw('MOV_HITS')), (1, 2560, 2560, 2560, 2560, 3, 1, 1))
        # the stock lookup itself, on the live words: the firmware's own entry, now mode 3
        self.assertEqual(r.w(0xC0CBE804, 3), (3, 101, 3))
        self.assertEqual(self.pick(r, 'OG4K48FPS'), (None, 'UHD48FPS'))
        self.assertEqual((r.sw('MOV_ON'), r.w(REC_H), r.w(GOP_H[2]), r.w(SETTINGS + 4), r.w(MODE_W),
                          r.sw('PICKOK')), (0, 2160, 2160, 2160, 155, 0))
        self.assertEqual(self.pick(r, 'OG4K29_97FPS', 'movpick_eis'), (None, 'UHD29_97FPS'))
        self.assertEqual(r.w(MODE_W), 3)
        self.assertEqual(self.pick(r, 'OG4K29_97FPSEIS', 'movpick_eis'), (None, 'UHD29_97FPSEIS'))
        self.assertEqual(r.w(MODE_W), 155)
        self.assertEqual(self.pick(r, 'OG4K29_97FPS', crop=124), (None, 'UHD29_97FPS'))
        self.assertEqual(r.sw('MOV_ON'), 0)
        self.assertEqual(self.pick(r, 'OG4K29_97FPS'), (None, 'UHD29_97FPS'))
        self.assertEqual(self.pick(r, 'UHD29_97FPS'), (None, 'UHD29_97FPS'))
        self.assertEqual((r.sw('MOV_ON'), r.w(MODE_W)), (1, 3))           # a stock key leaves them
        q = self.rig(flag=1, mov_on=0)
        self.assertEqual(self.pick(q, 'OG4K29_97FPS'), (None, 'OG4K29_97FPS'))
        self.assertEqual((q.w(REC_H), q.w(MODE_W)), (2160, 155))

    def test_the_stock_lookup_finds_the_stock_entry_for_the_rewritten_key(self):
        """the real 0xC043CF88 on a descriptor whose +0x30 is the stock MOV table {0xC0CBE804, 17} (as
        0xC043DB7C sets it): UHD29_97FPS -> 0xC0CBE804 itself, the entry whose mode the live words set"""
        r = self.rig()
        W = r.WORK
        r.put(W + 0xC00, W + 0xC40)                       # slot -> descriptor
        r.put(W + 0xC40 + 0x30, 0xC0CBE804, 17)
        r.mu.mem_write(W + 0x900, b'UHD29_97FPS'.ljust(16, b'\0'))
        self.assertEqual(r.go(0xC043CF88, r0=W + 0xC00, r1=W + 0x900), 0xC0CBE804)
        self.assertEqual(r.w(0xC0CBE804 + 8), 3)


class MovBootCamera:
    """Loader v4's emulated camera (test_v4.Camera) with the fp L firmware the restore and the setters
    call answered here, and the core's row menu block accepted (the bare harness has no GUI)."""

    @staticmethod
    def make(T4, facts, fmt, res=3, stale=None, files=None, dirs=None):
        A = __import__('unicorn').arm_const
        stubs = {v: k for k, v in FPL_FW.items()}

        class Cam(T4.Camera):
            def __init__(self):
                super().__init__(files, dirs, stale=stale)
                self.fmt, self.res, self.rate, self.base, self.excl = fmt, res, 3, None, 0
                self.put(SETTINGS_PTR, SETTINGS)
                self.mu.mem_write(SETTINGS, struct.pack('<9I', *SIG))
                self.holder = 0xC3F10000

            def _hook(self, mu, addr, size, data):
                if self.base is None and addr == ((self.r(A.UC_ARM_REG_R0) + facts['entry']) & ~1) \
                        and self.r(A.UC_ARM_REG_R0) & 0x40000000:
                    self.base = self.r(A.UC_ARM_REG_R0)
                if self.base is not None and addr == ((self.base + facts['uia_apply_off']) & ~1):
                    blk = bytes(mu.mem_read(self.r(A.UC_ARM_REG_R0), self.r(A.UC_ARM_REG_R1)))
                    if b'OG4K' in blk or b'OG48K' in blk or b'UHDC' in blk:   # a row's block: slot 2, 3 ..
                        out = self.r(A.UC_ARM_REG_R2)
                        self.slots = getattr(self, 'slots', 1) + 1
                        mu.mem_write(out, struct.pack('<3I8I2I', 0, 0, 0, self.slots, *([0] * 7), 1, 0))
                        return self._ret(0)
                name = stubs.get(addr)
                if name:
                    v = dict(GET_OBJ=0xC3F20000, GET_FMT=self.fmt, GET_RES=self.res, FR_GET=self.rate,
                             LV_HOLDER=self.holder).get(name, 0)
                    if name == 'EXCL_RECOMPUTE':
                        self.excl += 1
                    return self._ret(v)
                return super()._hook(mu, addr, size, data)
        return Cam()


@unittest.skipUnless(IMAGE.exists(), 'needs the fp L image')
class FplMovBootTests(unittest.TestCase):
    """the real Loader v4 and the real core (FPSUP_CAMERA=fpl): boot with OG4K chosen, the setters and the
    pick called through S.FN as the shims call them"""
    @classmethod
    def setUpClass(cls):
        cls.core, cls.f, cls.out = built()
        cls.img = IMAGE.read_bytes()

    def boot(self, fmt, label='OG4K', rcds=('OG4K.RCD',), stale=None):
        sys.path.insert(0, str(ROOT / 'fpSup' / 'loader-v4'))
        if os.environ.get('FPSUP_CAMERA') != 'fpl':
            self.skipTest('the emulated boot runs the camera this process was started for (FPSUP_CAMERA=fpl)')
        import test_v4 as T4
        if T4.Uc is None:
            self.skipTest('needs unicorn')
        files, dirs = T4.card((NAME, with_record(self.core, label)), extra=[('RESCUS', 0x10, 0)])
        files['\\fpSup\\LOAD.LOG'] = b''
        dirs['\\fpSup\\RESCUS'] = []
        for n in rcds:
            b = (self.out / 'RESCUS' / n).read_bytes()
            files['\\fpSup\\RESCUS\\' + n] = b
            dirs['\\fpSup\\RESCUS'].append((n, 0x20, len(b)))
        cam = MovBootCamera.make(T4, self.f, fmt, stale=stale, files=files, dirs=dirs)
        cam.boot()
        self.assertIsNone(cam.error)
        log = cam.loadlog()
        codes = [c for c, *_ in log]
        self.assertNotIn(T4.CODES['REPAIRED'], codes)
        self.assertNotIn(T4.CODES['CONFLICT'], codes)
        self.assertIn((T4.CODES['LOADED'], NAME), [(c, t) for c, _, _, t in log], log)
        L0, SC = int(self.f['layout0'], 16), int(self.f['s_coord'], 16)
        cam.S = cam.base + self.f['img_off'] + (SC - L0)
        cam.T4, cam.log = T4, log
        return cam

    def sw(self, cam, k):
        return cam.w(cam.S + self.f['S'][k])

    def fn(self, cam, name, r1=0, r2=0, r3=0):
        from unicorn.arm_const import UC_ARM_REG_R3
        cam.mu.reg_write(UC_ARM_REG_R3, r3)
        f = cam.w(cam.S + self.f['fns'][name])
        return cam.call(f & ~1, r0=cam.S, r1=r1, r2=r2, thumb=bool(f & 1))[0]

    def words(self, cam):
        return [cam.w(a) for a in LIVE_H] + [cam.w(SETTINGS + 4), cam.w(SETTINGS + 0x20)]

    def test_boot_in_mov_goes_live_with_flag_2_and_the_formats_move_it(self):
        """OG4K chosen, MOV at boot: restored (RLOG 1) live with FLAG 2, the MOV words and the settings at
        2560, its MOV entry {3, 101, 3, "OG4K29_97FPS"}; CinemaDNG -> FLAG 1, every word stock, the
        frame-rate class recomputed after the setter; MOV again -> FLAG 2; FHD -> down, stock"""
        cam = self.boot(1)
        S = self.f['S']
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'CUR', 'MOV_ON', 'MOVN', 'MOV_WHY')], [2, 1, 1, 4, 0])
        rlog = [cam.w(cam.S + S['RLOG'] + 4 * i) for i in range(4)]
        self.assertEqual((rlog[2], rlog[3]), (1, 1))                    # MOV, R_RESTORED
        self.assertEqual(self.words(cam), [2560] * 11)
        self.assertEqual(cam.w(MODE_W), 3)
        e = cam.S + self.sw(cam, 'MOVENT')
        self.assertEqual([cam.w(e + 4 * i) for i in range(3)], [3, 101, 3])
        self.assertEqual(cam.cstr(cam.w(e + 12)), 'OG4K29_97FPS')
        self.assertIn('OCM04000000', [t for c, _, _, t in cam.log])
        stock = self.words(cam)
        self.fn(cam, 'FMT', 0, 0)                                       # CinemaDNG, before the setter
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'CUR', 'MOV_ON')], [1, 1, 0])
        self.assertEqual(self.words(cam), [2160] * 11)
        self.assertEqual(cam.w(MODE_W), 155)
        self.assertEqual(cam.excl, 0)
        self.fn(cam, 'FMT', 0, 1)                                       # after it
        self.assertEqual(cam.excl, 1)
        self.fn(cam, 'FMT', 1, 0)
        self.fn(cam, 'FMT', 1, 1)
        self.assertEqual(([self.sw(cam, k) for k in ('FLAG', 'MOV_ON')], cam.excl), ([2, 1], 2))
        self.assertEqual(self.words(cam), stock)
        self.fn(cam, 'FMT', 1, 0)                                       # MOV again: nothing moves
        self.fn(cam, 'FMT', 1, 1)
        self.assertEqual(cam.excl, 2)
        self.fn(cam, 'SEL', 2, 0)                                       # FHD: the row is left
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'CUR', 'MOV_ON', 'SEL')], [0, 0, 0, 0])
        self.assertEqual(self.words(cam), [2160] * 11)

    def test_boot_words_are_claimed_and_put_back(self):
        """the playback entries: in at boot while OG4K is on (whatever the format), held by the loader with
        their stock bytes, back at power-off -- and the MOV live words too"""
        import fpl_formats as F
        cam = self.boot(0)
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'MOV_ON')], [1, 0])
        self.assertEqual(self.words(cam), [2160] * 11)                 # CinemaDNG: the tables stay
        self.assertEqual([cam.w(PLAY + 4 * i) for i in range(5)], [3840, 2560, 4, 1, 0])
        self.assertEqual([cam.w(OUTL), cam.w(OUTL + 4)], [3840, 2560])
        j = {a: b for a, n, b in cam.journal()}
        for a, st, _ in F.MOV_LIVE + F.MOV_BOOT:
            self.assertEqual(j.get(a), struct.pack('<I', st), hex(a))
        self.fn(cam, 'FMT', 1, 0)
        self.assertEqual(self.words(cam), [2560] * 11)
        cam.power_off()
        self.assertEqual([cam.w(PLAY + 4 * i) for i in range(5)], [640, 480, 3, 1, 0])
        self.assertEqual([cam.w(OUTL), cam.w(OUTL + 4)], [4096, 2160])
        self.assertEqual([cam.w(a) for a in LIVE_H], [2160] * 9)
        self.assertEqual(cam.w(MODE_W), 155)

    def test_mov_rates_canvas_and_pick_after_boot(self):
        """live in MOV: the type-3 pick through S.FN; p101 gets its 3:2 picture (standby condition 3), the
        virtual profile is left alone (no +0x80 / +0x30), live view keeps LV32; in CinemaDNG p101 is
        stock; the frame-rate limit is 29.97 in MOV"""
        cam = self.boot(1)
        key, req, cv = 0xC3F30000, 0xC3F31000, 0xC3F32000
        cam.mu.mem_write(key, b'OG4K29_97FPS'.ljust(16, b'\0'))
        cam.put(req + 0x48, 100)
        self.assertEqual(self.fn(cam, 'PICK', 4, key, req), 0)             # the stock lookup follows
        self.assertEqual((cam.cstr(key), cam.w(MODE_W)), ('UHD29_97FPS', 3))
        m3 = lambda: tuple(cam.w(a) for a in M3)                          # noqa: E731
        self.assertEqual(m3(), M3_STOCK)
        for i, (rate, stock) in enumerate((('25', 159), ('24', 160), ('29_97', 155), ('23_98', 161), ('24', 160)), 1):
            cam.mu.mem_write(key, f'OG4K{rate}FPS'.encode().ljust(16, b'\0'))
            self.assertEqual(self.fn(cam, 'PICK', 4, key, req), 0)
            self.assertEqual((cam.cstr(key), m3()), (f'UHD{rate}FPS', M3_RATE[rate]))
            self.assertEqual([cam.w(MODE_W + 16 * k) for k in range(4)], [3, 3, 3, 3])
            self.assertEqual(self.words(cam), [2560] * 11)
        self.fn(cam, 'FMT', 0, 0)                                       # leaving MOV: mode 3 is SIGMA's again
        self.assertEqual((m3(), [cam.w(MODE_W + 16 * k) for k in range(4)]), (M3_STOCK, [155, 159, 160, 161]))
        self.fn(cam, 'FMT', 1, 0)
        cam.mu.mem_write(key, b'OG4K48FPS'.ljust(16, b'\0'))
        self.assertEqual(self.fn(cam, 'PICK', 4, key, req), 0)
        self.assertEqual(cam.cstr(key), 'UHD48FPS')
        self.assertEqual(m3(), M3_STOCK)
        self.assertEqual(self.words(cam), [2160] * 11)
        self.assertEqual(cam.w(MODE_W), 155)
        cam.mu.mem_write(key, b'OG4K29_97FPS'.ljust(16, b'\0'))
        self.fn(cam, 'PICK', 4, key, req)
        self.assertEqual(self.words(cam), [2560] * 11)

        def canvas(pid):
            cam.mu.mem_write(cv, bytes(0x108))
            return self.fn(cam, 'CANVAS', cv, pid), struct.unpack('<66I', cam.mu.mem_read(cv, 0x108))
        got, c = canvas(101)
        self.assertEqual(got, 2)
        self.assertEqual({o: c[o // 4] for o in (0x0C, 0x10, 0x20, 0x28, 0xD8, 0xE0, 0xF8)},
                         {0x0C: 3856, 0x10: 2570, 0x20: 3840, 0x28: 2560, 0xD8: 3856, 0xE0: 2570, 0xF8: 3190})
        vpid = cam.w(cam.S + self.f['S']['POOL'])
        got, c = canvas(vpid)
        self.assertEqual((got, c[0x80 // 4], c[0x30 // 4]), (0, 0, 0))
        self.assertEqual(canvas(51)[0], 2)                               # LV32: the 3:2 live view
        self.assertEqual(self.fn(cam, 'GATE', 2, 7), 3)                 # 119.88 -> 29.97 (enum 3)
        # the frame-rate list (vrate_follow -> rate_row_ok): one CSV copy's 13 rows' "a,b" at a scratch
        # place (the bare harness has no B2_5 page: VR_UI is set by hand)
        S, csv = self.f['S'], 0xC3F40000
        cam.put(cam.S + S['VR_UI'], 1)
        for j in range(13):
            cam.put(cam.S + S['VR_EN_AT'] + 4 * j, csv + 4 * j)
            cam.put(cam.S + S['VR_EN_ON'] + 4 * j, ord('1') | ord('2') << 16)
        on = lambda: [j for j in range(13) if bytes(cam.mu.mem_read(csv + 4 * j, 3))[::2] != b'00']   # noqa: E731
        self.fn(cam, 'FMT', 1, 0)                                       # MOV (no change): follows anyway
        self.assertEqual(on(), [0, 1, 2, 3])                               # 23.98 .. 29.97
        self.fn(cam, 'FMT', 0, 0)
        self.assertEqual(on(), [0, 1, 2, 3, 11])                        # CinemaDNG: 23.98 .. 29.97, 17.98
        self.assertEqual(canvas(101), (0, (0,) * 66))
        self.assertEqual(canvas(vpid)[0], 1)                             # CinemaDNG: the virtual profile
        self.fn(cam, 'FMT', 1, 0)
        self.assertEqual(on(), [0, 1, 2, 3])

    def test_restore_in_mov_needs_a_mov_row(self):
        """OG48K (no SEC_MOV) chosen, MOV at boot: not restored (R_FORMAT), FLAG 0, the tables stock"""
        cam = self.boot(1, 'OG48K', ('OG48K.RCD',))
        rlog = [cam.w(cam.S + self.f['S']['RLOG'] + 4 * i) for i in range(4)]
        self.assertEqual((rlog[3], self.sw(cam, 'FLAG'), self.sw(cam, 'MOVN')), (3, 0, 0))
        self.assertEqual(self.words(cam), [2160] * 11)

    def test_a_word_not_stock_keeps_the_row_out_of_mov(self):
        """one MOV word not its stock value at boot (another sup's, a different firmware): nothing claimed
        or written for the row, it stays out of MOV (MOV_WHY row 0, 1), CinemaDNG unaffected"""
        cam = self.boot(1, stale={GOP_H[1]: 2161})
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'MOVN', 'MOV_WHY')], [0, 0, 1])
        self.assertEqual(cam.w(REC_H), 2160)
        self.assertEqual([cam.w(PLAY + 4 * i) for i in range(2)], [640, 480])
        self.assertNotIn(REC_H, {a for a, _, _ in cam.journal()})
        self.assertEqual(cam.w(cam.S + self.f['S']['RLOG'] + 12), 3)    # R_FORMAT: as before in MOV



# ==== UHDC in MOV (2026-12-16: RESCUSTOM_PORT.md "UHDC in MOV") ====================================
# (rank, pid, UHDC's mode, the stock entry, its stock mode, its key, FHD) -- every UHDC rate
UHDC_MOV = [(2997, 101, 200, 0xC0CBE804, 155, 'UHD29_97FPS', 0), (2500, 121, 201, 0xC0CBE814, 159, 'UHD25FPS', 0),
            (2400, 141, 202, 0xC0CBE824, 160, 'UHD24FPS', 0), (2398, 161, 203, 0xC0CBE834, 161, 'UHD23_98FPS', 0),
            (5000, 216, 197, 0xC0CBE854, 167, 'FHD50FPS', 1),
            (4800, 251, 198, 0xC0CBE864, 168, 'FHD48FPS', 1)]
UHDC_KEY = {2997: 'UHDC29_97FPS', 2500: 'UHDC25FPS', 2400: 'UHDC24FPS', 2398: 'UHDC23_98FPS',
            5000: 'UHDC50FPS', 4800: 'UHDC48FPS'}
FHD_ROWS = (0xC0BC1F24, 0xC0BC1F48, 0xC0BC1D50, 0xC0BC1D74)   # rate codes 7 / 6: GOP, ALL-I


@unittest.skipUnless(IMAGE.exists(), 'needs the fp L image')
class FplUhdcMovStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core, cls.f, cls.out = built()
        cls.img = IMAGE.read_bytes()

    def test_uhdc_mov_section_names_the_firmwares_own_entries(self):
        """UHDC.RCD: RFLAG_MOV, MINCORE 5; an entry per UHDC rate on the stock entry of that rate (the
        UHD keys, the FHD ones for 48 / 50 / 59.94), whose mode word -> UHDC's stock mode (capture_modes)
        is a live word; the FHD bit-rate rows of codes 8 / 7 / 6 (GOP, ALL-I) answer for 3840x2160; no
        size change, no boot words; CinemaDNG UHDC as before (entries, timing, canvas, crop 248)"""
        import rcd
        import ogc_layout as L
        import fpl_formats as F
        data = (self.out / 'RESCUS' / 'UHDC.RCD').read_bytes()
        d = rcd.decode(data, self.img, None)
        self.assertEqual((d['flags'], struct.unpack_from('<I', data, 0x2C)[0], d['crop100']), (L.RFLAG_MOV, 5, 248))
        m = d['mov']
        self.assertEqual(m['entries'], [(r, p, md) for r, p, md, *_ in UHDC_MOV])
        self.assertEqual({**{r: md for r, _, md, *_ in UHDC_MOV}, 5994: 196}, F.ROWS['uhdc']['capture_modes'])
        self.assertEqual((m['size'], m['boot']), ((3840, 2160, 2160), []))
        live = {a: (s, v) for a, s, v in m['live']}
        table = {a: (p, md, key) for a, _, p, md, key in F.mov_table(self.img)}
        for rank, pid, mode, st, smode, key, _ in UHDC_MOV:
            self.assertEqual(table[st], (pid, smode, key.encode()), rank)
            self.assertEqual(live[st + 8], (smode, mode), rank)
        for r in FHD_ROWS:
            self.assertEqual(word(self.img, r + 12) in (7, 6), True, hex(r))
            self.assertEqual((live[r], live[r + 4]), ((1920, 3840), (1080, 2160)), hex(r))
        for g, a in zip(FHD_ROWS[:2], FHD_ROWS[2:]):                          # GOP = the ALL-I row while live
            self.assertEqual([live[g + o][1] for o in (0x14, 0x20)], [word(self.img, a + o) for o in (0x14, 0x20)])
        self.assertEqual(len(live), 6 + 8 + 4)
        # no FHD row of another rate code, nor any UHD row, moves (stock UHD's sizes stay)
        self.assertFalse({a for a in live} & set(LIVE_H))
        old = rcd.decode((ROOT / 'projects/fpl-port/cards/20261216-rescustom-og4kmov-r6/fpSup/RESCUS/UHDC.RCD')
                         .read_bytes(), self.img, None)
        for k in ('entries', 'canvas_rec', 'canvas_pb', 'capture_timing', 'bit_depths', 'act', 'aspect', 'modes'):
            self.assertEqual(d[k], old[k], k)
        self.assertEqual(d['standby'][:len(old['standby'])], old['standby'])          # UHDC_LV as it was

    def test_uhdc_mov_profiles_are_the_stock_2_48x_crop_step_with_uhdcs_read(self):
        """each MOV pid UHDC's entries name, with its MOV-only standby pairs, equals the stock MOV UHD
        2.48x crop step (p119 / 139 / 159 / 179: 1:1 from the read, the 3856x2170 / 3840x2160 frame) but
        for UHDC's 6288x2174 read and the pid's own +0x30 cadence"""
        import rcd
        sys.path.insert(0, str(ROOT / 'projects' / 'fpl-port' / 'tools'))
        import canvas_compare as C
        cols = C.columns(self.img, C.FPL['builder'])
        cv = lambda p: {o: word(self.img, c + 4 * word(self.img, C.FPL['mapping'] + 4 * p)) for o, c in cols.items()}  # noqa: E731
        d = rcd.decode((self.out / 'RESCUS' / 'UHDC.RCD').read_bytes(), self.img, None)
        mov = [g for g in d['standby'] if g[2] == 3]
        pairs = {p: dict(q) for ps, q, _ in mov for p in ps}
        self.assertEqual(sorted(pairs), sorted(p for _, p, *_ in UHDC_MOV))
        for _, pid, *_ in UHDC_MOV:
            got = dict(cv(pid))
            got.update(pairs[pid])
            crop = cv(pid + 18 if pid in (101, 121, 141, 161) else 119)
            diff = {o for o in cols if got[o] != crop[o]}
            self.assertEqual(diff, {0xF4, 0xF8} | ({0x30} if pid > 161 else set()), pid)
            self.assertEqual((got[0xF4], got[0xF8], got[0x30]), (6288, 2174, cv(pid)[0x30]), pid)
        self.assertLessEqual(len(d['standby']), 8)


@unittest.skipUnless(IMAGE.exists(), 'needs the fp L image')
class FplUhdcMovBootTests(FplMovBootTests):
    """the real Loader v4 and core with UHDC (and OG4K) on the card: UHDC live in MOV at every rate"""
    test_boot_in_mov_goes_live_with_flag_2_and_the_formats_move_it = None                    # FplMovBootTests' own: run there once
    test_boot_words_are_claimed_and_put_back = None                    # FplMovBootTests' own: run there once
    test_mov_rates_canvas_and_pick_after_boot = None                    # FplMovBootTests' own: run there once
    test_restore_in_mov_needs_a_mov_row = None                    # FplMovBootTests' own: run there once
    test_a_word_not_stock_keeps_the_row_out_of_mov = None                    # FplMovBootTests' own: run there once
    def uwords(self, cam):
        return [cam.w(st + 8) for _, _, _, st, *_ in UHDC_MOV] + [cam.w(r) for r in FHD_ROWS] \
            + [cam.w(r + 4) for r in FHD_ROWS]

    STOCK = [155, 159, 160, 161, 167, 168] + [1920] * 4 + [1080] * 4
    LIVE = [200, 201, 202, 203, 197, 198] + [3840] * 4 + [2160] * 4

    def pick(self, cam, key):
        k, req = 0xC3F30000, 0xC3F31000
        cam.mu.mem_write(k, key.encode().ljust(16, b'\0'))
        cam.put(req + 0x48, 100)
        self.assertEqual(self.fn(cam, 'PICK', 4, k, req), 0)          # always the stock lookup
        return cam.cstr(k)

    def stock_lookup(self, cam, key):
        """the firmware's own MOV lookup 0xC043CF88 on crop step 1.00's table, with the key it gets"""
        slot, desc, k = 0xC3F32000, 0xC3F32100, 0xC3F30000
        cam.put(slot, desc)
        cam.mu.mem_write(desc + 0x30, struct.pack('<2I', 0xC0CBE804, 17))
        cam.mu.mem_write(k, key.encode().ljust(16, b'\0'))
        return cam.call(0xC043CF88, r0=slot, r1=k)[0]

    def test_uhdc_picks_at_every_rate_get_the_stock_entry_with_uhdcs_mode(self):
        """UHDC chosen, MOV: live (FLAG 2, 6 MOV entries, 18 words in, the UHD sizes and the settings
        stock); each rate's key -> the stock entry's key; the firmware's lookup finds its own entry,
        whose mode is UHDC's for the rate; FHD keys flag the FHD route; a key without an entry (59.94) and
        CinemaDNG / FHD take everything back; power-off leaves the image's words"""
        cam = self.boot(1, 'UHDC', ('UHDC.RCD',))
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'CUR', 'MOV_ON', 'MOVN', 'MOV_WHY')], [2, 1, 1, 6, 0])
        self.assertEqual(self.uwords(cam), self.LIVE)
        self.assertEqual(self.words(cam), [2160] * 11)                 # OG4K's words: stock
        self.assertEqual([cam.w(SETTINGS + 4 * i) for i in range(9)], list(SIG))   # settings: stock
        for rank, pid, mode, st, smode, key, fhd in UHDC_MOV:
            with self.subTest(rank=rank):
                self.assertEqual(self.pick(cam, UHDC_KEY[rank]), key)
                self.assertEqual((self.sw(cam, 'MOV_FHD'), self.sw(cam, 'MOV_ON'), self.sw(cam, 'PICKOK')), (fhd, 1, 1))
                e = self.stock_lookup(cam, key)
                self.assertEqual((e, cam.w(e + 4), cam.w(e + 8)), (st, pid, mode))
        self.assertEqual(self.pick(cam, 'UHDC59_94FPS'), 'UHD59_94FPS')         # no entry: stock, words out
        self.assertEqual((self.sw(cam, 'MOV_ON'), self.uwords(cam)), (0, self.STOCK))
        self.assertEqual(self.pick(cam, 'UHDC50FPS'), 'FHD50FPS')
        self.assertEqual(self.uwords(cam), self.LIVE)
        self.assertEqual(self.pick(cam, 'UHD25FPS'), 'UHD25FPS')            # a stock key: untouched
        self.assertEqual(self.uwords(cam), self.LIVE)
        self.fn(cam, 'FMT', 0, 0)                                           # CinemaDNG
        self.assertEqual((self.sw(cam, 'FLAG'), self.uwords(cam)), (1, self.STOCK))
        self.assertEqual(self.pick(cam, 'UHDC25FPS'), 'UHDC25FPS')          # FLAG 1: not ours to answer
        self.fn(cam, 'FMT', 1, 0)
        self.assertEqual(self.uwords(cam), self.LIVE)
        self.fn(cam, 'SEL', 2, 0)                                           # FHD: the row is left
        self.assertEqual((self.sw(cam, 'FLAG'), self.uwords(cam)), (0, self.STOCK))
        e = self.stock_lookup(cam, 'UHD25FPS')
        self.assertEqual((e, cam.w(e + 8)), (0xC0CBE814, 159))             # stock UHD 25p: its own mode
        cam.power_off()
        self.assertEqual(self.uwords(cam), self.STOCK)

    def test_uhdc_frame_rules_in_mov_and_cinemadng(self):
        """in MOV: an FHD-key take's FHD pool copy (1920x1080 fmt 1 x6 bank 1) -> the UHD frame (3840x2160,
        8294400 B, x6); on a UHD key it stays; the UHD pool copy is never touched (no 2560 rule for
        UHDC); a 16:9 row's take preview (1920x1080 fmt 0 x4 bank 0) and live view stay stock.
        CinemaDNG UHDC: its take preview rule (1620x1080 -> 911) as before"""
        cam = self.boot(1, 'UHDC', ('UHDC.RCD',))
        out = 0xC3F40000
        fhd = (1920, 1080, 0, 0, 1920, 1080, 1, 6, 2088960, 1, 1)
        uhd = (3840, 2160, 0, 0, 3840, 2160, 1, 6, 8294400, 1, 1)
        prev = (1920, 1080, 0, 0, 1920, 1080, 0, 4, 4177920, 1, 0)
        lv = (1620, 911, 0, 0, 1620, 911, 3, 4, 2951640, 1, 0)

        def movh(entry):
            cam.mu.mem_write(out, struct.pack('<12I', 0, *entry))
            r = self.fn(cam, 'MOVH', 0, out, out + 0x100)                     # MH_FRAME
            return r, tuple(cam.w(out + 4 + 4 * i) for i in range(11))
        self.pick(cam, 'UHDC50FPS')
        frm = self.sw(cam, 'MOV_FRM')
        self.assertEqual(movh(fhd), (3, (3840, 2160, 0, 0, 3840, 2160, 1, 6, 8294400, 1, 1)))
        self.assertEqual(self.sw(cam, 'MOV_FRM'), frm + 1)
        self.assertEqual(movh(uhd), (0, uhd))
        for x in (prev, lv):
            self.assertEqual(movh(x), (0, x))
        self.pick(cam, 'UHDC29_97FPS')
        self.assertEqual(movh(fhd), (0, fhd))                               # a UHD key: FHD copies stay
        self.assertEqual(movh(uhd), (0, uhd))
        self.assertEqual(self.sw(cam, 'MOV_FRM'), frm + 1)
        self.fn(cam, 'FMT', 0, 0)
        p32 = (1620, 1080, 0, 0, 1620, 1080, 0, 4, 3499200, 1, 0)
        self.assertEqual(movh(p32)[1][:2], (1620, 911))

    def test_uhdc_canvases_follow_the_format(self):
        """MOV: each MOV pid gets UHDC's read (1:1, 6288x2174), p51 its live-view window (UHDC_LV);
        CinemaDNG: the MOV pids stock, UHDC's virtual profile as before"""
        cam = self.boot(1, 'UHDC', ('UHDC.RCD',))
        cv = 0xC3F50000

        def canvas(pid):
            cam.mu.mem_write(cv, bytes(0x108))
            return self.fn(cam, 'CANVAS', cv, pid), struct.unpack('<66I', cam.mu.mem_read(cv, 0x108))
        for _, pid, *_ in UHDC_MOV:
            got, c = canvas(pid)
            self.assertEqual((got, c[0xF4 // 4], c[0xF8 // 4], c[0x60 // 4], c[0xA4 // 4]), (2, 6288, 2174, 1023, 0), pid)
        self.assertEqual(canvas(51)[1][0x20 // 4], 772)                       # the crop's live view
        self.assertEqual(canvas(1)[0], 0)
        self.fn(cam, 'FMT', 0, 0)
        self.assertEqual(canvas(121), (0, (0,) * 66))
        self.assertEqual(canvas(cam.w(cam.S + self.f['S']['POOL']))[0], 1)

    def test_og4k_and_uhdc_on_one_card_hand_over(self):
        """both MOV rows on the card: OG4K live -> its words (mode 3 on the shared 0xC0CBE80C); choosing
        UHDC puts OG4K's back first, then UHDC's (200); back to OG4K -> 3 and UHDC's all stock"""
        cam = self.boot(1, 'OG4K', ('OG4K.RCD', 'UHDC.RCD'))
        self.assertEqual([self.sw(cam, k) for k in ('FLAG', 'MOVN', 'MOV_WHY')], [2, 10, 0])
        self.assertEqual((self.words(cam), cam.w(MODE_W)), ([2560] * 11, 3))
        L = __import__('ogc_layout')
        rows = cam.S + self.sw(cam, 'ROWS')
        mrow = {cam.cstr(rows + L.ROW['SIZE'] * r + L.ROW['LABEL']): cam.w(rows + L.ROW['SIZE'] * r + L.ROW['MROW'])
                for r in range(2)}
        var = 0xC3F60000

        def choose(label):
            cam.put(var + 8, mrow[label])
            self.fn(cam, 'CMT', var)
            self.fn(cam, 'SEL', 3, 0)
        choose('UHDC')
        self.assertEqual((self.sw(cam, 'CUR'), self.sw(cam, 'MOV_ON')), (2, 2))
        self.assertEqual((self.words(cam), self.uwords(cam)), ([2160] * 11, self.LIVE))
        self.assertEqual(self.pick(cam, 'UHDC29_97FPS'), 'UHD29_97FPS')
        choose('OG4K')
        self.assertEqual((self.words(cam), cam.w(MODE_W)), ([2560] * 11, 3))
        self.assertEqual(self.uwords(cam), [3] * 4 + self.STOCK[4:])     # 23.98 .. 29.97: OG4K's too
        self.assertEqual(self.pick(cam, 'OG4K29_97FPS'), 'UHD29_97FPS')
        self.assertEqual(self.sw(cam, 'MOV_FHD'), 0)


if __name__ == '__main__':
    unittest.main()
