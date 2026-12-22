# res-custom on the fp L (phase 2, started 2026-11-04)

Source: `projects/open-gate/build/res-custom-v4` (Loader v4 build of v0.1.4test). Loader v4 runs on the fp L
(`LOADER_V4.md`).

## Hook sites (54, `ogc_layout.HOOKS`)

Compared against the fp L image (fp site mapped; the same word, or a branch with the same condition whose
target maps to the fp L target):

- **42 identical** at their mapped sites.
- **fps1–fps4** (0xC02092CC, 0xC0218AEC, 0xC0219260, 0xC03AA568): the same calls; their target fp
  0xC032C750 is fp L **0xC032C820** (54 of its 55 fp callers map to calls of it). Fine.
- **canvas** 0xC043A19C → **0xC0439934**, **vpro** 0xC043A18C → **0xC0439924**, **save** 0xC0088C60 →
  **0xC00862D4**: unique pattern matches (13 / 13 / 9 instructions, branch offsets and constants masked).
  Rows `verify`: confirm by reading each function before use.
- **angtv** 0xC052DCFC → 0xC052A3B4: same instruction, different constant (`movw r2, #0x2400` on the fp,
  `#0x2930` on the fp L). To read: what the constant is (a shutter/angle limit?) and whether the shim
  depends on it.
- **picker** 0xC043CCF8 (the recording-resolution picker entry) and **mag** 0xC043B6A4 (`movw r1, #0x46F0`,
  "MAG4"): no pattern match, no mapped caller. To find in the fp L's recording-settings code.
- **v32** 0xC03249A0 and **binpath** 0xC0325228: methods of `XC_ImageSensorIMX410` (vtable fp 0xC0B5FC80,
  slots +0xC8 and +0xDC). The fp L's sensor vtable is at **0xC0B90DF4** (slots +0x90, +0x94, +0xE0..+0x120
  hold the mapped fp functions). Its slot +0xC8 is 0xC0326210 and +0xDC is 0xC0326268, and **both are
  empty stubs** (`return`). Many other IMX410-specific slots hold one shared default (0xC01F1F24) on the
  fp L. So the IMX455 driver does not serve a mode's row through v32, nor adjust binning through binpath:
  res-custom's virtual modes need the IMX455's own path for these. Next: find who calls slots +0xC8 / +0xDC
  on the fp and what the fp L does at the same call sites.

The generic table accessors res-custom hooks (`lk_tim`, `lk_meta`, `lk_r28`, `lk_r38`, `lk_r14`, `lk_r68`,
`lk_reg`, `lk_r10`; FUN_c0320xxx / c0326db8 / c031ffa0) are identical on the fp L.

## Which sensor routines the fp L really calls (camera, 2026-11-04)

Call counters in RAM only (`cave.claim` block, three stubs; each entry's first word branched to its stub,
the camera's own D/I-cache routines run through the borrowed `echo`; removed and read back afterwards).
Card r4, cold boot. The user changed resolution, frame rate and crop, and recorded a clip:

| entry | calls |
|---|---|
| IMX455 v32 (vtable 0xC0B90DF4 +0xC8, 0xC0326210, an empty stub) | **0** |
| IMX455 binpath (+0xDC, 0xC0326268, an empty stub) | **0** |
| generic geometry lookup F_GEOM (0xC0325140) | **42,129** |

The fp L never calls v32 or binpath: mode rows come through the generic lookups, which res-custom also hooks
(`lk_*`, identical code on the fp L). **On the fp L the v32 and binpath hooks are left out**; the virtual
modes go through the generic hooks. Binning on the IMX455: start from `binkernel1/2` (mapped exactly).

Also seen: the USB shell does not answer after a Fast Start restart with Loader v4 (card r4), though
LOAD.LOG says it loaded; after a cold boot it answers. Open (Loader v4).

## picker, mag (static, 2026-11-04)

**mag** (fp 0xC043B6A4, `movw/movt r1` of "MAG4" at 0xC0BE46F0): the fp has two MAG4/MAG8 copies,
loaded at 0xC043B2A4 (first) and the hook site (second). The fp L has its copies at 0xC0CBE118 / 0xC0CBE16C,
loaded at 0xC043B618 (first) and **0xC043B8E8** (second): the hook site by that correspondence (the function
changed: 12 of 120 masked words agree). `verify`. ogc.c's G_MAG returns the fp's MAG8 low half (0x46F8)
as a constant: on the fp L it must be the fp L's (MAG8 = MAG4 + 8 in both: return v + 8).

**picker** (fp 0xC043CCF8): a loop over a table of 16-byte entries (key at +0xC, strncmp 15) returning the
match. The fp has **ten** such functions, one per table (26, 32, 48, 28, 16, 8, 4, 36, 18, 6 entries,
0xC043CCF8 … 0xC0441358). The fp L has **one** (0xC043D5B8, 6 entries, = the fp's 0xC0441358), and right after
it a **generic** lookup (0xC043D618) that takes each table's base and count from a descriptor
(`[obj + 0x588 + index × 4]`, +0x18 base, +0x1C count). So on the fp L the recording-resolution picker res-custom
hooks is not a function of its own: the hook belongs on the generic lookup, gated on which table is
searched, and ogc_pick's `table == TAB1/2/3` test needs the fp L's tables. Next: the fp L's callers of the
generic lookup for the 8/10/12-bit recording tables, and those tables' entry layout.

**angtv** still to read.

## angtv and the picker's data (static, 2026-11-04)

**angtv** (fp 0xC052DCFC): the hooked word is the `movw` of a `movw/movt r2` pair loading fp 0xC0D02400 = fp L
**0xC0D12930** (site fp L 0xC052A3B4; the code around it is identical). The shim's replay writes the fp's
low half as a bare `movw r2, #0x2400`, which no address rewrite sees: it must be
`#:lower16:0xC0D02400`. Rows added.

**The picker's tables.** The fp's recording-resolution tables (TAB1/2/3 = 0xC0BE5810 / 59B0 / 5B50, 8/10/12-bit,
26 entries of {5, sensor mode, id, key*}, keys "UHD30" … "FHD100CROP") have no counterpart of the same shape on
the fp L. The fp L's entries (around 0xC0CBE7F0..0xC0CBED80) are {**key*** first, a type 1/3/5 (likely 8/10/12-bit),
an id, …}, keys composed differently ("UHD23_98FPS", "FHD119_88FPS", plus "8B/10B/12B", "PINP", "MAG4" parts),
in several runs per type, searched by the generic lookup (descriptor base +0x18, count +0x1C). res-custom's
picker returns entries in the fp's layout, so on the fp L it is a **redesign**, not a re-address: understand the
fp L's key composition and the meaning of the id, then serve our formats' entries in the fp L's layout.

## Where the 54 hooks stand

| state | hooks |
|---|---|
| identical, or the same call via a mapped target | 46 (42 + fps1..4) |
| found by pattern / correspondence (`verify`) | canvas, vpro, save, mag |
| found, needs a shim change | angtv (`#:lower16:`) |
| not needed on the fp L (never called) | v32, binpath |
| redesigned: three `bl` hooks pick8 / pick10 / pick12 | picker |

Code changes for the fp L besides addresses: angtv's replay; ogc.c's G_MAG constant (return v + 8); leave out
v32/binpath; the picker.

## The picker on the fp L (static, 2026-11-04)

The fp's chain: FUN_c043b828 copies a 16-byte key template, two vtable calls (+0xC, +0x10) append the
resolution and rate, "CROP" is appended in Crop Mode, then by raw bit type `[r6+0x20]` (4 → TAB1 8-bit,
3 → TAB2 10-bit, else TAB3 12-bit) the picker 0xC043CCF8 walks that table's 16-byte entries {.., .., .., key*}.

The fp L's counterpart is **0xC043BA20** (reached from the dispatcher 0xC043C0B8): the same template copy and
the same two vtable calls, **no CROP append**, then:

- `index = FUN_c043ccf8(r6 + 0x48)`: looks the value up in a 33-entry list at 0xC0CBE3A4 = **the crop
  factors × 100** (100, 105, 111, 117 … 318 … 496), i.e. the crop step;
- `desc = [obj + 0x588 + index × 4]`: one descriptor per crop step, with {base, count} pairs: +0x48 the 8-bit
  table, +0x50 presumably 10-bit, +0x58 the 12-bit table (also +0x10, +0x18, +0x28 used by neighbours);
- by bit type: **0xC043D0A8** (8-bit), **0xC043D108** (10-bit), **0xC043CE68** (12-bit), each the fp's picker
  loop over {base, count} of 16-byte entries, **key at +0xC as on the fp**, returning the entry or 0.

So the entry layout is the fp's; what changed is the table choice: per crop step instead of a "…CROP" key.
Plan for res-custom on the fp L: hook the three lookups (r0 = the descriptor slot, r1 = the key), call
ogc_pick with the bit depth the hooked lookup stands for, and return our entry in the same layout; the
crop test moves from the key suffix to the crop step. Next: read a live descriptor (capture r0/r1 at one
lookup on the camera) to see its tables' contents (sensor modes per crop step).

## The live tables (camera, 2026-11-04)

A RAM-only capture on the three lookups (cold boot, card r4; removed and read back): the 8-bit lookup
0xC043D0A8 ran 1,018 times with key "FHD23_98FPS", descriptor slot 0xC375F82C (= obj + 0x588, obj 0xC375F2A4),
descriptor 0xC375F918; the 10/12-bit ones not at all (the camera's current setting).

Each entry is **{type (1 stills/LV, 3 and 5 CinemaDNG), profile id, IMX455 sensor mode, key*}**: the third field
is the sensor mode of `imx455_modes.csv` (UHD23_98FPS = 161, FHD23_98FPS = 173 at 1.00×, as the takes' profiles
said). All 33 crop steps' descriptors, read once: `imx455_recording_tables.txt`. In short:

| crop step | UHD 23.98 | FHD 23.98 | FHD 59.94 |
|---|---|---|---|
| 1.00, 1.05 … | 161 | 173 | 166 |
| 1.37, 1.53 … | 187 | 173 | 166 |
| 2.00, 2.48 … | 187 | 187 | 188 |
| 3.18 and up (FHD only) | — | 187 | 196 |

This is also the menu-setting → sensor-mode map asked for earlier (`imx455_modes.csv`). EIS variants have their
own keys ("…EIS"); DCI4K has its own table (+0x40).

For res-custom: the picker hook goes on the three lookups (each with its bit depth), returns entries in this
layout (sensor mode in the third word: the virtual mode's id), and the "crop" test becomes the crop step.

## The build (2026-11-04)

`FPSUP_CAMERA=fpl python3 -B build_v4_rescustom.py --out DIR` builds the core for the fp L
(RES-Custom_v0.1.5.BIN, 321,728 B, no format files); the fp build is unchanged (sha 7b575c72…).

- C: preprocessed, then `fwtarget.translate_c` maps the 0xC… constants; `-D` hex values go in decimal so
  nothing is mapped twice; LAYOUT0 / S_COORD (our own coordinates) are written in decimal for the same reason.
- Shims: armasm maps them; `OGC_FPL` leaves out binpath, picker, v32 and switches mag / angtv.
- Claims: 62 = the fp's 62 less picker, v32, binpath, plus pick8 / pick10 / pick12; each at fw(fp site) (the picks
  at their own fp L sites, `ogc_layout.NATIVE_SITES`) with the fp L image's stock word.
- Formats: none. The five (og3k, og2k, s16, og35k, og4k) borrow IMX410 sensor modes; rcd.decode refuses them
  against the fp L's mode table (ENTRY), so `FORMATS` is empty on the fp L until phase 3.
- Emulated (test_v4's harness, the real Loader v4): the core runs, logs OCD / OCR with no files and releases
  itself, as the fp core does. The full emulated suite (test_v3/v4_rescustom) is fp-only: its camera model
  holds ~125 fp addresses and a mode descriptor built from the IMX410 tables; porting it needs fp L formats.

## The picker, done (static, 2026-11-04)

The fp L recording key builder FUN_c043ba20 is the only caller of the three lookups, so the hooks go on its
three `bl` sites rather than the lookups' entries (no replay; at the call r5 = obj, r6 = the request):

| hook | site | stock | bit depth |
|---|---|---|---|
| pick8 | 0xC043BAB0 | `bl 0xC043D0A8` | 8 (TAB code 1) |
| pick10 | 0xC043BAE4 | `bl 0xC043D108` | 10 (2) |
| pick12 | 0xC043BB10 | `bl 0xC043CE68` | 12 (3) |

Each shim calls ogc_pick(S, bit code, key, `[r6+0x48]` = crop factor x 100); ours -> our entry (the
firmware's 16-byte layout, as on the fp), else down to the stock lookup with r0 / r1 untouched. They are
patched last, as the fp's picker was; pick12's veneer is the last one, so `VRC_PICKER` (RES-Lab's way to
the virtual-RCD endpoint) is 0xC043BB10 on the fp L and `vrc_find` accepts a `bl` there.

Crop: the fp L key never ends in "CROP". ogc_pick takes Crop Mode as "crop step above 1.00x"
(**provisional**, phase 3: the fp L's 33 steps change the sensor mode at 1.37x and 2.00x) and then matches a
Crop Mode format's twin entry as key + "CROP".

**KEYBLD.** The name hook leaves the *playback* key builder's key stock (fp FUN_c043bc68, return 0xC043BCBC; a
format label there picked the wrong playback profile on the fp, 2026-09-13). The fp L's is FUN_c043bf60
(same template copy, one vtable+0xC call, return **0xC043BFB4**; template 0xC0CBE218 = 16 zero bytes as on
the fp), now in the address table (`verify`), so KEYBLD needs no fp L special case.

Untested: ogc_pick only runs with a format, and fp L formats are phase 3.

## Tests (2026-11-04)

- `test_fpl_rescustom.py` (new): builds with FPSUP_CAMERA=fpl and checks no formats, the three picks
  (site, kind, last, stock bl to the right lookup), no picker / v32 / binpath, every hook site claimed once and
  chainable, KEYBLD = 0xC043BFB4 (and not the fp's), and, run under FPSUP_CAMERA=fpl, one emulated boot under
  the real Loader v4 (no REPAIRED / CONFLICT, released for want of formats).
- test_v3/v4_rescustom, test_rcd_bitdepth, test_lv_text_style: fp-only, skipped (setUpModule) under fpl.
- Found on the way, not from the port: armasm.py (linked into open-gate/build) imported fwtarget only when
  the caller had put fp_usb_shell on the path (build_v3_og.py had not); test_rcd_bitdepth lacked NAME / HL
  after CoreTests got them; test_lv_text_style's two string-installer tests fail on the committed tree too
  (their mutation seam `#define MAX_STRBASE MAX_STRINGS` is no longer in uishare's ui_apply.c) -- left alone.
- fp, this machine (Fedora, clang 22.1.8): test_v4_rescustom 78/79, test_rcd_bitdepth 7/7. The one failure,
  V3UnchangedTests (the v3 build = released 32RESCUS.BIN), gives the same 714c921a… on the committed tree:
  the compiler, not the port (the release was built on macOS; the core comes out 1,920 B shorter here).

## Phase 3 groundwork (static, 2026-11-04)

**Per-mode tables: confirmed.** The fp L's lookups (lk_tim / meta / r28 / r38 / r14 / r68 / r10 and the
magnifier copier ac38) are the fp's instruction for instruction (only branch offsets differ): same
descriptor fields, same strides (0x20, 0x64, 0x28, 0x38, 0x14, 0x68, 8; magnifier +0x128, 0x5C). REG is
0x460. The "unverified strides" caveat in ogc_layout is gone.

**Sensor clock.** The IMX455 timing words use the same 72 MHz as the IMX410 (UHD 23.98: 3,003,000 cycles
a frame), so ogc_layout.solve's arithmetic carries over; MIN_TAIL and the hmax limits are the IMX410's and
still need checking against `imx455_modes.csv`.

**Open-gate donors already in the firmware.** Full-sensor 2x2-binned modes: id 3 (4784x3190 read, 30 fps,
hmax 580), id 98 (4784x3190, out 4768x3168, 38 fps), id 143 (10 fps); full-sensor unbinned id 0 / 97 / 142
(9568x6380, out 9520x6328, 9-17 fps). A 3:2 open-gate format can start from these rather than new
register programming.

**The mapping table** (0xC0BF6820) has 4,000 entries (fp: 500 at 0xC0BD05D4, bounded at 0x200 by the
core). `ogc_layout.PID_MAX` = 0xF9F on the fp L (0x200 on the fp, so the fp build is unchanged); ogc.c and
rcd.py use it.

**Profile ids of the recording entries** are static data (0xC0CBE840..): per crop step, UHD23_98FPS is
type 3 p161.. (+0x30), type 3 p3081.. (+0x40), type 5 p2061.. (+0x48, 8-bit CinemaDNG), p2391.. (+0x50,
10-bit), p2721.. (+0x58, 12-bit); 19 crop-step copies (p161..179, sensor mode 161 then 187 from the 6th).

**The classifier** 0xC0439F70 returns flags, not a class: 1 = 1..33, 2 = 51..83, 4 = 101..989, 8 =
2001..2989 (CinemaDNG), 0x10 = 1771..1838, 0x20 = 1841..1978, 0x100 = [obj+0xE0] == 11. The fp's
classifier gives its CinemaDNG donor p83 no flag, and the fp formats record through flag-0 profiles on
purpose (OG3K_PLAYBACK_PROFILE_CLASSES.md: p83 fixed the S-size stills freeze). The fp L pool keeps that
choice (34..50, 84..90, 97..100, no flag); whether CinemaDNG records through a flag-0 profile on the fp L,
or our profiles must carry flag 8 (empty slots inside 2001..2989), is a camera question.

**Still needed for a first fp L format:** the canvas profile's fields on the fp L (the fp formats write
fp offsets: +0x0C/+0x10 sizes, +0x30 engine fps, +0xB0, ...), the register overrides for a new readout
window (0x460-byte records), the menu pack (NBR images), and the user's choice of formats.

**The canvas: same fields.** The canvas builder (fp FUN_c0439d18, fp L FUN_c043a090) fills the canvas
column-wise (canvas + off = column[row]); `tools/canvas_compare.py` reads both builders and compares a
profile pair. fp p132 (UHD23_98, 8-bit CinemaDNG) against fp L p2061 (UHD23_98FPS, 8-bit, crop 1.00): 67
fields on the fp, 65 on the fp L (no +0xF0, no +0x108), and the identifying ones agree at the same offsets
-- +0x00/+0x04 raster 3856x2170, +0x24/+0x2C output 3840x2160, +0x30 engine fps 24.0, +0xFC..+0x104 1.0f
-- while +0xF4/+0xF8 hold each sensor's read area (fp 6064x3412, fp L 9568x5382) and the preview sizes
(+0x0C/+0x10/+0x20/+0x28, +0x60/+0x64, +0xD0..+0xE0) differ. So the fp formats' canvas pairs keep their
meaning on the fp L, except any at +0xF0 / +0x108. The fp's stock CinemaDNG profiles (p131.., keys
"UHD30") carry classifier flag 8 like the fp L's p2001..; only the fp formats' donor p83 has none.

## OG48K: the first fp L format (2026-11-04, static + emulated)

`res-custom-v4/fpl_formats.py`. The fp's OG3K recipe carried over: donor sensor mode 98 (full sensor, 2x2
binned, 4784x3190 read, 38.4 fps ceiling), base profile p1003 (the stock 4768x3168 still, no classifier flag,
like the fp's p83), recording raster 4784x3184, active 4768x3168 (3:2), the video values +0x90 = 1 /
+0xC0 = 0, and the sensor read area / scale set to the binned readout (+0xF4/+0xF8 4784x3190, +0xFC..+0x104
2.0f -- p1003 itself reads the whole sensor unbinned). Video clamp on: on the fp L too only video modes have
the receiver row's +0x04 bit 3 (table 0xC0B94BBC, added `checked`). No preview group (prev_h 0). Rates
23.98 / 24 / 25 / 29.97 (+ the core's virtual 17.98); 29.97 solves to the firmware's own mode 3 timing
(hmax 580, tail 620, vmax 4142). 8/10/12-bit. Resolution value 10 (uishare ui/enums.py 'OG48K').

What had to change for it:
- keys: the fp L's rate tokens are the true rate + "FPS" ("23_98FPS" .. "119_88FPS", strings 0xC0CBE2D0..);
  ogc.c key_make and ogc_layout.RATES carry them under OGC_FPL / FPL.
- uishare's ui package (options.py, qs.py, chain.py) was fp-only: image, resource-set index, NBU base,
  the file-redirect site / cave words and every UI-data address now go through fwtarget (identity on the
  fp). Before, the fp L core's menu block named the fp's redirect site and the applier refused it
  (UIA_HOOK, found with a diagnostic build). build_v3_rescustom no longer maps the template's sites again.
- rcd.py / vr_ui.py imported fwtarget with a silent identity fallback; now a plain import.

Emulated (test_fpl_rescustom, 8/8): with OG48K.RCD the core accepts the file (OCD01010100), every claim,
the donor's timing claim, the veneers and the bit-depth menu go in, and it reaches the menu rows (OCO0: the
bare harness has no GUI) -- the same point the fp core reaches with OG3K there. Beyond that only the camera.
fp: core and all five .RCDs unchanged; uishare test_options / test_qs / test_qs_option / test_qs_layer /
test_ui_strings / test_layer_compat / test_qs_c pass.

Card: `cards/20261104-rescustom-og48k-r1` = card r4 (rebuilt, byte-identical) + `fpSup\RES-Custom_v0.1.5.BIN`
(`33537573…`) + `fpSup\RESCUS\OG48K.RCD` (`2015d873…`).

**OG48K on the camera (r1, 2026-11-04):** live view showed the 3:2 open gate; recording (at the virtual
17.98) crashed the camera at once (colourful lines, battery pull, no file). Reading: the recording engine
got a 4784-wide raster where its stock maximum is UHD's 3856 -- the raster is what it processes (stock FHD
reads 3184x1796 and records 1936x1090; UHD reads 9568x5382 and records 3856x2170; Jose's fp OG4K records
3840x2560 from a 6030x4020 read). Not built any more (kept in fpl_formats.py as the record).

**OG4K (r2):** Jose's fp OG4K recipe: base p2061 (the stock UHD 8-bit CinemaDNG video profile, flag 8 like
his p171), raster 3856x2568 / active 3840x2552 / preview 1296x861, 1280x851 (the stock 3840x2552 still
p1004's), read mode 98's binned 4784x3190 at scale 2.0 (1.24x down on both axes), UHD's resolution value
(3), clamp on. 9.9 Mpx (his: 9.8). Card `cards/20261104-rescustom-og4k-r2`.

**OG4K on the camera (r2, 2026-11-04):** the same crash at record start. So not (only) the raster width. Next,
card r3: **UHDX**, stock UHD under a new name (mode 161 at its exact stock timing through the capture-timing
section, base p2061, no canvas change, 16:9) -- separates the core's recording path from the open-gate content.

**UHDX on the camera (r3) and the USB probe (2026-11-04):** UHDX crashed too, so it is the core, not the
open-gate content. The probe: live view makes no picker call; record calls it ~31 times, each returning our
entry {type 5, profile 34, mode 230, stock timing}; then the whole camera stops, no assertion. The lead: our
profile ids (34..50) carry no classifier flag -- on the fp L that is the still-profile class (1001..) --
where every stock CinemaDNG profile is 2001..2989 (flag 8). Card r4 moves the pool into the CinemaDNG
8-bit block's empty slots (2020, 2040, ..., 2325) and offers UHDX in 8-bit only.

## The recording crash, narrowed on the camera (2026-11-04, USB, RAM only)

Tools: `tools/probe/recdiag.py` (the core's state found from the pick8 veneer, the entry it hands out,
the virtual-mode record; `setent PID MODE` edits the 23.98 entry live; the assertion routine 0xC0011100
hooked) and `tools/probe/vecprobe.py` (VBAR 0xC0000000, literal vectors; a catcher on undefined /
prefetch abort / data abort that records the first fault and parks the task). Card r4 (UHDX, profile pool
2020..2325), always 23.98 CinemaDNG 8-bit:

| entry handed to the camera | result |
|---|---|
| p2061 + mode 161 (stock ids, our entry in our memory) | records |
| p2020 (our virtual profile) + mode 161 | records |
| p2020 + mode 230 (our virtual mode; r1..r4) | crash |
| p2020 + mode 60 (the virtual mode moved below the fp L's 217) | crash |

- Live view never calls the recording lookups; record calls the picker about 20 times a second.
- The virtual mode's six cloned rows equal mode 161's word for word except the id; the register row
  (regfilled) was still unfilled when it crashed.
- The configurator's consumer (v5, 0xC043C2E8) recognises entries only by address range, as on the fp:
  our entry falls through to the same pipeline in every test, so not that. The index lookups' callers are
  the fp's code instruction for instruction.
- **No CPU fault**: with the catcher on, nothing was caught, and the shell kept answering for about a
  minute after the colourful lines appeared. So the image / recording hardware is set up wrong from
  something selected by the mode id, and the system dies later -- not a bad pointer in the CPU.

Next (user, option 2): no invented mode id on the fp L. The entry carries the donor's real id, and while
a res-custom row is live the core's lookup hooks give that id the format's rows.

## Hunting the mode-id consumer (option 1, 2026-11-04, USB, RAM only)

The user's description of the failure: first a semi-transparent overlay of colourful vertical lines, then
after a second or two the live-view image itself gets lines at 45 degrees (a buffer read with the wrong
line width). The CPU does not fault (vecprobe) and the shell sometimes lives on for a minute.

Probes (`tools/probe/`), all with UHDX (virtual mode 230, donor 161), always pressing record at 23.98:

- `magprobe.py`: the five magnifier-table scanners (index starts at -1: an unknown id reads the row
  before the table). In live view they see only modes 9 and 12. A version that also swaps 230 -> 161
  in r0/r1 did not prevent the lines.
- `wideprobe.py`: all 19 functions with an inline per-mode scan, logging any call with 230 in r0..r3:
  none, ever; the record start wakes six of them, all with real ids.
- `cmpprobe.py`: the compare inside all 29 per-mode loops (21 inline scans and the firmware loops behind
  the core's 8 hooked lookups), counting searches for 230 however the id got there: **none**. At record
  start every loop runs, always for real ids; the hooked lookups never pass 230 down.
- Static: no compare chains on mode ids; the only `cmp #161` is USB request handling; the index getters
  (0xC03250E0..) turn the fake index back into a row pointer with the same stride, as on the fp; id 0x77
  means "the current mode", read from the sensor object's +4.

So no firmware code on the CPU looks our id up and gets it wrong -- yet the image hardware is set up
wrong. The id must leave the lookup world: stored (sensor object +4) and handed on as a number, to code
or hardware that keys its own setup on it (an image-processor command, a register value) rather than
through any table the CPU scans.

**Following the mode change (fnprobe, same day).** The sensor-control task (main loop 0xC0207AD0, waiting on
event flags at object +0x52C) runs once per frame in live view and, when a change is requested, calls the
mode-switch routine 0xC0207D38 (target mode at object +0x48), which calls 0xC0310E98 -> sensor task message
(mode at +0x1C4) -> 0xC032A108 (the register-record handler, through the hooked lk_reg).
- Reference (entry = p2020 + mode 161): at record start 0xC0310E98 is called with 161 from 0xC020808C
  (inside 0xC0207D38), then 0xC03253A8 and 0xC032A108 with 161; at stop, back to 9.
- Failing (entry = p2020 + mode 230): 0xC0207D38 is never entered; the per-frame calls of the loop freeze
  at about the moment record is pressed, the shell dies ~10 s later.
So the image path breaks at record start before any sensor mode change is even requested -- in the step
that reconfigures the image pipeline for the recording entry, which reads the entry (its mode 230) and
works with 161. None of the per-mode lookups (cmpprobe), inline scans (wideprobe) or compares saw 230 there.

**Who reads the entry's sensor mode (2026-11-04, cont.).** The only firmware reader of the recording
entry's mode (+8) is the helper 0xC0437290 ("ask the configurator for the entry, return its mode"); the
other configurator users read its profile (+4, into the canvas code the core handles) or work on the
pipeline object v5 picked. Its 21 callers: the four fps sites the core hooks (+ a fifth at 0xC068704C,
0xC032C820 = the geometry row's fps, the clone answers), two 12-byte tables (0xC0910F28: five stills
modes, 161 is not in it either -> no difference), the AE program-line model, a pipeline job that stores
the mode at +0x60 (0xC0374480), comparisons. `tools/probe/idswap.py` gave all 21 the donor id (161)
instead of 230: still the lines; only the per-frame fps site was even called before the camera died.
So nothing reads the virtual id directly at record start. Remaining: the image pipeline breaks first
(the sensor-control task's per-frame loop freezes at the press), from something that depends on the id
only through the core's own answers -- the fake row indices, vm_zoom, R10 -- as the fp L uses them.

**The id itself (2026-11-04, the decisive tests).**
- `tools/probe/realidx.py`: every lookup for 230 returning mode 161's REAL row index (26) instead of the
  fake index: still the lines. The fake indices are not the cause.
- The virtual mode moved to **id 3** (a real IMX455 mode, binned 30p, unused by UHD), same cloned 161
  rows, same entry, same profile: **UHDX records.** With 60 (free, not a real mode) or 230: lines.
So the fp L keeps per-mode data that exists only for real mode ids and reaches it by the id itself -- no
search or compare any probe saw. Leads: `SensorAdjustment` (src/library/CameraController/SensorAdjustment,
0xC051xxxx; also the biggest caller of the mode-change message) builds per-mode adjustment data at boot
from the R68 rows (FUN_c051c490: row +0 id, +4 the mode whose adjustment it uses, +0x60/+0x64), i.e. for
real ids only -- colourful vertical lines fit wrong column/defect correction. Not yet: how it finds the
recording mode's entry at record start. (The 0xD9 compares in AfMgr are the 7 x 31 AF grid, not mode ids.)
Fallback that already works: virtual ids taken from real mode ids.

**id 3 vs 230 with fnprobe on SensorAdjustment (2026-11-04).** With id 3 (records): SensorAdjustment's
builders (0xC051C490, 0xC05227D8) are never called at record start -- not the path. The geometry helper
0xC032C930 is called with the recording id (3) from **0xC0316224, in ImagerController (ImagerDefect.cpp /
ImagerMode.cpp)**, and with 0x77 ("current mode") from 0xC0685xxx (CoordinateMgr / AfLogParser area).
The failing run (230) was not captured (the poller had hung). 0xC03161F0 (the ImagerDefect-side caller)
first calls 0xC032D0D8(out, mode): a mode id from 0xC0122050 (Thumb, outside the sensor module) goes to
0xC0324818 (R28 row, hooked), 0xC032D078 / 0xC032D0A8 (geometry, hooked) and 0xC032DF58 (not read yet).
Next: 0xC032DF58, 0xC0122050 and the defect-correction setup that follows in 0xC03161F0 -- defect /
column correction keyed by the imager mode is the best fit for the vertical lines.

**The camera writes its own evidence (user's idea, 2026-11-04).** `tools/probe/sdprobe.py` + `sd/sdtrig.S`:
a trigger on the configurator's dispatcher (0xC043C0B8) writes a RAM block (the fnprobe records, or the
caller's stack) to \PROBEn.BIN with the firmware's file calls (f_ctor 0xC03660A8, create 0xC03661C8,
write 0xC0366300, close 0xC0366238, dtor 0xC03660E8; mem_heap/get/free as the loader) -- after cleaning
the D-cache (the card write reads memory, not the cache: the first dumps were zeros / stale). The files
survive the crash. Results:
- fnprobe (6 fns), id 3 vs 230: with 230 nothing after the first dispatcher calls -- no ImagerDefect
  call (0xC03161F0: 140 calls while recording with 3, 0 with 230), no mode change.
- stack dumps at dispatcher calls 5/40/200 (id 3) and 5/25/60 (230): the same chain in both -- task
  0xC036F068 -> 0xC0203DA8 -> 0xC02042F8 -> 0xC02076E8 -> 0xC0205A00 -> 0xC04CBF80 -> 0xC0205BA8 (AE,
  the fps1 site; also the AE program line 0xC0227xxx) -> 0xC0437290. The dispatcher calls are auto-exposure
  asking for the recording mode every frame, in both runs: not the stall.
Next suspect: the R10 value (descriptor +0x10 {value, mode} pairs; "FUN_c0320008 programs the readout
with it"): the core returns the donor's value only when the donor has a pair, else the firmware's
lookup falls back to pair 0 for an id it does not know -- a real id (3) finds its own pair.
**R10 ruled out (r10check.py, camera):** the R10 table (0xC0B93BCC, 85 pairs) has a pair for every real
mode (161 -> 2, 3 -> 1, ...); the core answers its virtual mode itself with the donor's value (R10OK 1,
R10 2). No fallback to pair 0. ImagerMode / ImagerShoot (0xC0319050..) reach the per-mode data through
the hooked lookups as well. Still open: what keys on the id number itself.

**id tests and memory searches (2026-11-04, cont.).** Virtual id 98 (real) records; 1 (free, small) gives
the lines -- it is membership in the firmware's mode set, not the number's size. No structure in RAM marks
the real ids: ramdump/ramsearch(2)/ramsearch_hi over 0xC0B00000-0xC0E00000, 0xC2D00000-0xC8000000 and
the whole upper gigabyte (0x80000000-0xBFFFFFFF, physical RAM only the uncached window reaches; dumped
through MEM1 in 8 MiB pieces -- a 16 MiB request is over the worker's limit and wedges the shell): no
bitmap, id->index / id->pointer map, per-id "present" record (zero or constant absent), or id list. The
descriptor holds only the tables the core already covers. The six inline R10 scans (0xC03EBAE0..) are the
factory test commands (mode_list, testpattern, adj_init ...). So the membership test is a search of the
mode tables themselves; next: cmpprobe on all 29 loops, its counters written to the card by sdtrig
(`CMPPROBE_COUNTS=1 sdprobe.py cmp`), so a search for 230 just before the camera dies is kept.

## Three IMX455-only per-mode tables the core does not know (static, 2026-11-04)
Searching the image for tables in the timing table's row order (85 rows, ids 0, 129, 97, ...) found three
more, all reached through a second sensor object, 0xC343C5B4, built by FUN_c0329f68 from three getters:
[0] = 0xC0B98DE0 (REG, hooked as lk_reg = 0xC032C5F0), [4] = 0xC0BB05CC, [8] = 0xC0BB01C8.

| table | descriptor {base, count} | stride | index search (id -> i, -1 on a miss) | row copier (dst, obj, id) | copier's callers |
|---|---|---|---|---|---|
| T3C | 0xC0BB05D4 {0xC0BB2468, 85} | 0x3C | 0xC032C658 | 0xC032C4E0 | 0xC0329498, 554, 608, 868 |
| T5C | 0xC0BB05CC {0xC0BB05DC, 85} | 0x5C | 0xC032C6C0 | 0xC032C548 | 0xC0329A90, BB8, C08, C70, D0C, DA4 |
| T0C | 0xC0BB01C8 {0xC0BB01D0, 85} | 0x0C | 0xC032C728 | 0xC032C598 | 0xC0327AEC, BE0, C0C, C34 |

None has a counterpart in the core: a virtual id misses, the search returns -1 and the copier copies the
row before the table (row -1), which is what reads differently for a real id and a virtual one. Mode 161
is row 26 in all three (as in the timing table). Live test: `tablepatch.py apply 230 161` copies donor
161's row over row 84 (mode 217) in each table, relabelled 230; `restore` puts the image's rows back.

**The fix (static + emulated, 2026-11-04):** three fp L-native `b` hooks, `lk_x3c` 0xC032C658, `lk_x5c`
0xC032C6C0, `lk_x0c` 0xC032C728 (ogc_layout.XLOOKS). For an id in the core's virtual range, one shared shim
body (`xlook`, ogc_shims.S) asks `ogc_donor` (FN DONOR, fp L only) for the vm's donor and runs the search
with it, so each copier gets the donor's row; any other id goes straight down. Their return addresses
are written in decimal, so fwtarget doesn't map them. test_fpl_rescustom
`test_imx455_searches_find_the_donor_row_for_a_virtual_id` runs the shims against the real search code
in unicorn (230 -> 26, 217 -> 84, 231 -> -1, 161 -> 26); with the swap removed it fails with -1, the
crash mechanism. fp core unchanged (7b575c72). fp L core `77d0dd65…`; card
`cards/20261104-rescustom-uhdx-r5-xlook` = r4 with only that BIN changed (UHDX.RCD `a2375fd0…` as r4).

**UHDX on the camera (r5, 2026-11-04): it records.** Cold boot, UHDX at 23.98, virtual mode 230 → the
recording starts and stops normally, no lines. The three IMX455-only tables were the cause of every
RES-Custom recording crash on the fp L (OG48K, OG4K, UHDX r3/r4).
Clip `A001_136` (r5, UHDX): 104 frames, 4.3 s, 3856x2170 8-bit uncompressed, ActiveArea 0,0,2170,3856,
DefaultCrop 3840x2160 at (8,5), FrameRate 23.976 -- the same tags and file size (8,447,488 B) as a
stock UHD clip (A001_131). Frame 50 is a clean picture, no lines.

**Card r6 (2026-11-04): OG4K retried.** `cards/20261104-rescustom-og4k-r6` = r5 + `RESCUS\OG4K.RCD`
(`24d5daa4…`): the r2 recipe (p2061, raster 3856x2568, active 3840x2552, mode 98 read 4784x3190 at
scale 2.0, clamp on), now 8-bit only (the virtual pids are in the 8-bit CinemaDNG block). Entries:
23.98 / 24 / 25 / 29.97 and the virtual 17.98, all on mode 98. Core and UHDX.RCD as r5.

**OG4K on the camera (r6, 2026-11-04): records, but the files are UHD.** The user recorded OG4K at 23.98
and at 17.98; no crash. LOAD.LOG `OCD02020200` (2 found, 2 accepted, 2 rows); the BIN's saved record says
OG4K at the virtual 17.98 (SEL "OG4K", FLAGS 0x70601). But A001_137 (104 frames) and A001_138 (161) are
3856x2170, DefaultCrop 3840x2160, FrameRate 23.976 -- tag for tag the stock UHD / UHDX clip (A001_136), and
16:9 pictures. So the recording path did not take OG4K's raster (canvas_rec 3856x2568) nor the virtual
rate's DNG rate. (Audio length / frame count is no rate measure here: UHDX at 23.98 gives 17.8 too.)
Open: what live view showed, and what the picker handed out at record (recdiag over USB).

**Why r6 recorded UHD: ogc_name's size match picks UHDX (camera, USB, 2026-11-04).** recdiag at OG4K
17.98: the picker's last entry was `UHDX23_98FPS` (pid 2040, mode 231), PBROW 2. ogc_name matches the
request's sizes against every row's active size before it looks at S.CUR; UHDX's active size is stock
UHD's 3840x2160, so the key built for OG4K's recording (base p2061, UHD sizes) got UHDX's label. A
diagnostic format that is stock UHD under a new name collides with UHD itself -- it must not ship beside
other formats (or with stock UHD: a stock UHD clip's playback would say UHDX too).
RAM test: UHDX row (S+0xB74) +0x10 AW := 0 -> the picker hands out `OG4K23_98FPS` (pid 2020, mode 230,
donor 98, vm filled), PBROW 0.

**OG4K's first recording (A001_139, same session, 17.98):** no crash; 53 frames, 3856x2568 8-bit,
DefaultCrop 3840x2552 at (8,8), FrameRate 17.982 -- the format's tags are right. The pictures are not:
frame means jump 16..229 frame to frame, and the frames are mosaics -- the scene appears twice in the left
half (one copy shifted a Bayer phase: green vs magenta), the right half is a different, noisy image,
some frames are washed out pink. Reading: the recorder writes a buffer whose geometry is not the
raster the DNG declares (the 4784x3190 read not scaled to 3856x2568, or a different line pitch), and
exposure is not under control (per-frame brightness swings). Next: what the fp L's recording path takes
the read size / scale / line pitch from (canvas +0xF4..+0x104 were the fp's) and the exposure for mode 230.

**The mosaic: OG4K kept its base profile's downscale (static, 2026-11-04).** Over all stock fp L canvases,
+0xFC..+0x104 is the read's binning (1.0 full, 2.0 2x2, 3.0 ...), not a downscale, and +0x60/+0x64/+0xD0
/+0xD4 hold one value, the read -> raster downscale x 1024 at that crop step: p2001..2005 (read 4784x2700
binned -> 3856x2170) 1269, 1203, 1141, 1084, 1028; p2021.. / p2061 (9568x5382 -> 3856x2170) 2539, ...;
p2081.. (3184 -> 1936) 1684, .... OG4K set the 4784 read and binning 2.0 but kept p2061's 2539: the
picture came out 4784 / 2.48 = 1928 wide (and 1284 high) in a 3856x2568 raster -- the small copy in
A001_139's corner, the rest of the buffer stale memory (the brightness swings). Card r7
(`cards/20261104-rescustom-og4k-r7-resize`, OG4K.RCD `e42a4501…`) sets the four to 1269 (p2001's: the
same 4784 -> 3856 width ratio; 3190 -> 2568 is 1.242, the same within a line) and drops UHDX.RCD.

**OG4K records on the fp L (card r7, 2026-11-04).** A001_140 (23.98, 54 frames) and A001_141 (17.98,
65 frames): 3856x2568 8-bit, DefaultCrop 3840x2552 at (8,8), FrameRate 23.976 / 17.982; clean 3:2
open-gate pictures, edge to edge, frame brightness steady (the earlier swings were the stale buffer).

**Card r8 (2026-11-04): OG48K retried, on OG4K's pattern.** `cards/20261104-rescustom-og48k-r8` = r7 +
`RESCUS\OG48K.RCD` (`ae7584e4…`): base p2061 (video, flagged) instead of the still p1003, 8-bit only,
raster 4784x3184 / active 4768x3168 from mode 98's 4784x3190 binned read, downscale 1023 (1:1, stock's
unscaled value), preview p1003's (1616x1066 / 1590x1056), clamp on. 23.98 / 24 / 25 / 29.97 + 17.98.
Open: the recorder at 4784 wide (stock's widest recording is 4096) and the card rate: 15.2 MB a frame
(UHD 8.4 MB; UHD 23.98 already stops at ~104 frames on this card).

**OG48K records on the fp L (card r8, 2026-11-04).** LOAD.LOG `OCD02020200`. A001_142 (23.98, 23
frames) and A001_143 (17.98, 32 frames): 4784x3184 8-bit (15,312,384 B a frame), DefaultCrop 4768x3168
at (8,8), FrameRate 23.976 / 17.982; clean full-sensor 3:2 pictures, edge to edge, steady exposure. So
the recorder takes 4784 wide -- r1's crash was the mode searches, not the width. The clips are short
(about 1 and 1.8 s): the camera stopped by itself -- the user's test SD card is slow (the 104-frame
UHD clips likewise). Longer takes need a fast card or an external SSD (the fp L supports one; not tried).
Rates for the SSD test (MB/s, decimal): OG48K (15.31 MB a frame) 17.98 ~275, 23.98 ~367, 24 ~367, 25 ~383,
29.97 ~459; OG4K (9.98 MB) ~180 / ~240 / ~240 / ~250 / ~300. The user expects the SSDs to sustain
350-400 MB/s or more.

## 10 / 12-bit (static, 2026-11-04)
Stock UHD 23.98 per depth: p2061 / p2391 / p2721 (8-bit block 2001..2329, 10-bit 2331..2659, 12-bit
2661..2989; empty slots parallel to the 8-bit pool at +330 / +660). Their canvases differ only in +0x80 /
+0x84 (9,10 / 9,9 / 7,7) -- and p2721 reads the 2x-binned 4784 like our formats. The fp's core writes
+0x80 = 10 for 8/10-bit; the fp L's stock value is 9 (OGC_FPL). No firmware code found that classifies
a profile id by block (the classifier flags all of 2001..2989 as 8; the 0xA64 "2660" uses are offsets
and addresses). So one virtual id (8-bit block) for all depths, the depth by the picker's table
(pick8/10/12 -> S.BITLATCH -> canvas +0x80/+0x84), as on the fp. If 10/12-bit record as 8-bit or fail,
next: per-depth ids from the 10/12-bit blocks.
Card r9 (`cards/20261104-rescustom-bitdepth-r9`): core `af0fcc41…`, OG4K.RCD `0c28185d…`, OG48K.RCD
`6feec29c…`, both 8/10/12-bit.
**10 / 12-bit on the camera (r9, 2026-11-04): they record.** OG4K, all 3856x2568: A001_144 (23.98, 10-bit,
66 frames), 145 (23.98, 12-bit, 52), 146 (17.98, 8-bit, 28), 147 (17.98, 10-bit, 23), 148 (17.98, 12-bit,
37). BitsPerSample 10 / 12 with WhiteLevel 1023 / 4095 and BlackLevel 64 / 256 (8-bit: 8 bits, its
4095 / 256 as stock), frame sizes 12,456,960 / 14,932,480 / 9,982,464 B; clean pictures, steady
exposure. So one virtual id in the 8-bit block serves every depth: the depth goes by the picker's table
and canvas +0x80/+0x84. 8-bit still records with +0x80 = 9.

## The frame-rate menu greys every stock rate (static, 2026-11-05)
The user (camera, 2026-11-04): with a RES-Custom format live, the frame-rate list greys every rate but the
virtual 17.98. Cause: `key_rate_row` (ogc.c) finds which stock rate row an entry serves by parsing the
end of its key in the fp's format ("23_98", "24" ... "120", nothing after); the fp L's keys end in
"FPS" (OG4K23_98FPS, OG4K29_97FPS ...), so no entry matched a stock row and `rate_row_ok` greyed all
nine. The virtual rates go by ENT_VRATE, not the key -- hence 17.98 alone. Fix (OGC_FPL): parse digits,
an optional "_" and two digits, then "FPS", and map 23.98 / 24 / 25 / 29.97 / 48 / 50 / 59.94 / 100 /
119.88 to rows 0..8. test_fpl_rescustom compiles the function from ogc.c on the host and checks every
token and near misses (mutation-checked). fp core unchanged (7b575c72). Card r10
(`cards/20261105-rescustom-ratemenu-r10`): core `87134ead…`, the .RCDs as r9. Assumes the fp L's
frame-rate list has the fp's nine rows in that order -- the camera says.
**On the camera (r10, 2026-11-05):** with OG4K live the frame-rate list offers 23.98, 24, 25, 29.97 and the
virtual 17.98 (the user); 48 and up stay greyed (mode 98 tops out at 38.4 fps). So the fp L's list has
the fp's nine rows in the same order.
Clips at 29.97 (r10): A001_152 and A001_153, OG4K 8-bit, 47 frames each, 3856x2568, FrameRate 29.97;
clean pictures. The first OG4K takes at a stock rate other than 23.98.

## 3:2 live view: photo mode's heights (camera + static, 2026-11-05)
The user: with OG4K live, live view (not recording) is the 16:9 picture stretched to 3:2. fnprobe on
FUN_c04398f0 (r1 = the profile id): video live view builds p51 continuously, photo mode p1. Both read
3184x1276 binned 3 / 5 / 5 -- the full sensor height -- and differ only in +0x10 / +0x28 / +0xE0:
p51 1081 / 1071 / 1081 (a 16:9 slice), p1 1276 / 1268 / 0 (every row). ogc_out already shows our rows'
live view in a 3:2 box, so p51's slice came out stretched. RAM test (p51's three column entries at
0xC0C6FCA0 / 0xC0C66C34 / 0xC0C5ABA4 := p1's): 3:2, no stretching (the user's idea: use photo mode's live
view) -- and, being the firmware's table, stock 16:9 distorted; restored. The fix is per format: a
standby group (applied only while the row is live) `LV32` = p51 <- p1's three heights, in OG4K and
OG48K. Test against the stock tables. Card r11 (`cards/20261105-rescustom-liveview-r11`): core as r10
(`87134ead…`), OG4K.RCD `03a921a6…`, OG48K.RCD `c7534e81…`. Only p51 (the uncropped step): the
magnifier / crop steps p52..60 keep theirs.

**Toolchain (2026-11-05).** The Fedora 45 upgrade replaced clang 22.1.8 with 23.1.4 (cores rebuilt
differently: fp L 87134ead -> 99c9d4af, fp 7b575c72 -> 1ca0f36f; the C text grew 102 bytes) and Python
3.14 with 3.15 (the venv broke). Restored without touching the system compiler: Fedora 44's clang
22.1.8 unpacked to ~/.local/opt/clang22 (wrapper `bin/clang`; put it first on PATH for builds), and
python3.14 installed by the user, the venv's python3 pointed at /usr/bin/python3.14. With both, the
cores are byte-identical again (fp 7b575c72, fp L 87134ead).

**Half-press focus stretched the 3:2 live view (camera, 2026-11-05).** pidring.py (a ring of profile
CHANGES at FUN_c04398f0, with S.FLAG / S.CUR): the half-press switches live view to a focus profile
and back -- p1551 one time, p1516 another (by setting) -- and builds p1031 (a 3856x2568 still) too.
Photo mode: live view p1, half-press p1271. Every uncropped video live-view profile (width 1928, no
raster) has a photo twin with the same read and rate, 280 ids lower (p51 <- p1): p1481/1201,
1516/1236, 1551/1271, 1586/1306, 1621..1726/1341..1446 (3184 x 424 / 910 / 2126 / 1276 reads, binned
to the full sensor height); the twin keeps every row, the video one crops to 16:9 (+0x28, and
+0x10/+0xE0/+0xD0/+0x1C/+0x88/+0x8C as the case is). A RAM patch of p1551 alone did nothing (that
half-press used p1516). Fix: fpl_formats LV32, one standby group per distinct set of the twin's
differing fields (6 groups, 9 profiles); MAX_SBY_GROUPS 8 on the fp L (4 on the fp: unchanged).
test_fpl_rescustom derives the table from the image and checks no such profile is left out. Card r12
(`cards/20261105-rescustom-afview-r12`): core `a6a5ddeb…`, OG4K.RCD `167bc794…`, OG48K.RCD
`eaf5c20b…`; fp core 7b575c72.

**The live-view label says UHD (camera, 2026-11-05).** callring.py on the label function's second word
(0xC0437D64; the core's `name` hook owns 0xC0437D60): the only calls that reach the stock code come
from 0xC043BA74 (the recording key builder) with 3840x2160 while stock UHD is live (FLAG 0); with
OG4K live none reach it -- the core answers them all with its label. So the on-screen resolution
label is not this function: the GUI draws it from the resolution setting, which for our rows holds
the stock value 3 (UHD). The brief "DCI 4K" when first switching to a new row: probably the row's own
value (OG4K 8) in the setting before the core's setter moves it to 3 -- to be confirmed. Open.
The user (2026-11-05): the fp L has no DCI 4K resolution setting of its own, so OG4K's 8 / OG48K's 10
collide with nothing. Label behaviour (the user): any resolution -> OG48K shows "DCI 4K"; OG48K ->
OG4K stays "DCI 4K"; UHD -> OG4K stays "UHD"; FHD -> OG4K "DCI 4K". Reading: the label refreshes only
when its 4K class changes, and our values read as "DCI 4K" when it does. Cosmetic; to find where the
live-view label is drawn.
**On the camera (r12, 2026-11-05):** half-press focus with OG4K stays 3:2 (the user); stock 16:9
live view and focus are normal.

## The live-view resolution label (static + emulated, 2026-11-05)
The user: OG48K's live-view label always says "DCI 4K", OG4K's keeps the previous one. Why (fnprobe on
the cine publisher FUN_c0598788 and the converter FUN_c06bb4d8; research of the resources): the label
is the `LV_Resolution` state = the resolution converter's answer, whose table the core rebuilds
(S.PAIRS {value, menu row}, the chosen row's pair first) -- so the state is the row's menu row k (OG48K
2, OG4K 3). Four live-view sets drive group "Resolution" with it (fp L, = fp + 0xFD40):
clips 0xC1E58194 / 0xC1EA8613 / 0xC1FC5D08 / 0xC20196F5 (image key at 0 / 33 / 66 = L_ or
M_resolution_1 / _2 / _dci4K, then two widths 93 / 138 L, 78 / 113 M), groups 0xC1E58232 /
0xC1EA86B1 / 0xC1FC5DA6 / 0xC2019793 ending at 66. k = 2 lands on the stock DCI 4K key; k = 3 is past
the end: nothing drawn. The STILLlike sets move the frame-rate text by the label's width
(FrameRatePos clips 0xC1FB3D93 / 0xC200796F, groups 0xC1FB3E18 / 0xC20079F4). And the firmware posts
LV_Resolution only when the value changes -- UHD, OG4K, OG48K all hold 3.

The fix, for any number of formats (the user):
- Images: each row's pack gets `<label>_LVL` 138x43 and `<label>_LVM` 113x35 -- the format's name in
  the stock label style (decoded: ARGB4444, white letters, opaque black 2 px ring, left-aligned),
  drawn at build time (fpl_formats.lv_tile; Nimbus Sans Narrow at a medium weight, letters 37 / 30
  px); their string ids land in ROW.LVID (fp L rows +0x74, ROW size 0x7C) through two more STRBASE.
- Records: 12 fp L rows in the core's QS table (build_v3_rescustom.lv_rows): the six clips under a
  new rule QS_LVCLONE = 6 (ogc.c lv_clone / lv_keys: every property gets, per row k, a copy of its
  LAST key -- the wide one -- at t_k = 100k/3, the image property the row's id), the six groups
  QS_END (end = t_(n-1)).
- Refresh: hook `lvpub` on the cine publisher 0xC0598788 records its object and value (S.LVPUB_OBJ
  0x780 / VAL 0x784); ogc_cmt posts again through it when the chosen row changes (S.LVPUB_REPOSTS
  0x788 counts).
- The fp L core's shim area is now 0x1800 (was 0x1400, full); recdiag.find_s tries both.
Tests: lv_keys compiled on the host against a Python reference on the real records (mutation:
copying the first key fails it); the 12 rows sorted into the table with the stock length / hash;
each format's pack carries both tiles; the lvpub shim in unicorn. fp core unchanged (7b575c72).
Card r13 (`cards/20261105-rescustom-lvlabel-r13`): core `6e390ac1…`, OG4K.RCD `2f49789b…`,
OG48K.RCD `34699486…`. Unknown until the camera: whether the live-view sets are parsed through the
record hook after it is armed (on the fp the frame-rate label needed a Quick Set round trip), and
whether calling the publisher from the commit is safe.
**On the camera (r13, 2026-11-05):** the live-view label shows OG4K and OG48K by name after every
switch (FHD -> OG4K -> OG48K -> UHD -> OG4K), no Quick Set round trip needed; FHD and UHD as stock
(the user).

## W48K: the full-width band (static, 2026-11-05)
The user's choice: IMX455 mode 188's 4784x1700 2x2-binned read (the stock FHD high rates' band,
3400 of 6380 rows, 2.81:1), recorded 1:1 at 4784x1696 / active 4768x1680, named W48K (enum 12).
Modes 188..195 differ only in frame length (hmax 580), so one donor (188) and one virtual mode serve
23.98 / 24 / 25 / 29.97 / 48 / 50 / 59.94 and the virtual 17.98 -- one menu row. The solver gave
the stock frame periods but its own split at 23.98 / 25 / 50 / 59.94 (more lines, tails down to 340);
`capture_modes` takes each stock rate's words from SIGMA's own mode instead (fpl_formats.stock_timing
-> the capture-timing section). A video mode: no clamp. Base p2061, 8-bit pool, 8/10/12-bit, the
live-view label "W48K" (generated). Live view: aspect 3 (16:9) for now -- the core has no letterboxed
live view, so it shows more height than is recorded. 8.1 MB a frame at 8-bit (59.94: ~490 MB/s).
The core did not change (6e390ac1): a format is a data file. Card r14
(`cards/20261105-rescustom-w48k-r14`) = r13 + W48K.RCD (`2281124b…`).
**W48K on the camera (r14, 2026-11-05):** LOAD.LOG `OCD03030300` (3 files, 3 accepted, 3 rows).
A001_155 (23.98, 105 frames) and A001_156 (59.94, 102 frames): 4784x1696 8-bit (8,194,048 B a frame),
DefaultCrop 4768x1680 at (8,8), FrameRate 23.976 / 59.94; clean 2.81:1 pictures edge to edge,
steady exposure. Clips end by themselves on the slow SD card (~490 MB/s needed at 59.94).

**Letterboxed live view: RAM tests (2026-11-05, OG4K live).** The 3:2 display template (S.TPL0
{1620, 1080, 0, 0, 1620, 1080, 0, 4, 4177920 = 1632x1280x2, 1, 1}, TPL2 {320, 213, ...}) and OG4K's
p51 standby rows. (1) template 1620x571 / 320x113 and p51 680 / 672 rows (the 2.81:1 band's share of
1276): a flickering mosaic in the upper right of live view. (2) p51 680 / 672 alone, template
unchanged: a similar mosaic. So a row count that is not a stock live-view profile's breaks the LV
pipeline; the 3:2 view worked because it copies photo mode's complete profile, and no stock profile
shows a 2.81:1 band. Restored. Next idea: frame guides over the normal 16:9 view.
**Parked (the user, 2026-11-05): live-view framing for non-16:9, non-3:2 formats (W48K).** No
letterbox: the LV pipeline breaks with row counts that are not a stock profile's (above). The stock
Frame Guide (custom aspect W:H, lines only on the fp L) is selectable but draws nothing with any of
our formats (OG4K, W48K), cause not traced (LV_FrameGuid / the big LV notifier at 0xC059xxxx). A
possible route left: a stock live-view profile whose picture already is a wide full-width band.

## U48K: full width at 16:9 (static, 2026-11-05)
The user's choice: mode 155's 4784x2700 2x2-binned read (5400 of 6380 rows; stock UHD 29.97 / 12-bit
scale it to 3856) recorded 1:1 at 4784x2688 / active 4768x2672, enum 13. Modes 155..158 differ only
in frame length: donor 155, 23.98 / 24 / 25 / 29.97 at SIGMA's own words (capture_modes), plus 17.98;
48 and up do not fit the band. Live view: the stock 16:9 view shows this area. 12.9 MB a frame at
8-bit. Core unchanged (6e390ac1). Card r15 (`cards/20261105-rescustom-u48k-r15`) = r14 + U48K.RCD
(`85307f8a…`).
**U48K on the camera (r15, 2026-11-05):** LOAD.LOG `OCD04040400`. A001_159/160 (29.97, 27/29 frames)
and 161 (23.98, 36): 4784x2688 8-bit (12,939,776 B), clean 16:9 frames, steady exposure; also OG48K at
29.97 (A001_157/158) and 23.98 (162) record. But during every U48K recording, at both rates, all the
way through, the screen alternates between live view and a pinkish frame of random patterns (the
user); OG4K, OG48K and W48K do not. Not bandwidth (OG48K is larger), not the 1:1 downscale words
(OG48K / W48K share them). Hypothesis: U48K is the only one through the stock 16:9 display path with a
frame larger than stock UHD's (12.9 MP vs 8.4; W48K 8.1 fits; the 3:2 rows use the core's template
path) -- a recording-preview buffer sized for UHD. Test planned: U48K's ROW_ASPECT := 2 in RAM.
RAM test (U48K live): ROW_ASPECT := 2 (the 3:2 display path) -- recording live view stretched AND
still flashing: not the 16:9 path's buffer. Then: the recording preview (canvas +0x0C/+0x10 buffer,
+0x20/+0x28 active) against the recorded raster -- stock UHD 2.99x / 3.00x, OG4K 2.98x, OG48K 2.96x /
2.99x, W48K 3.71x / 2.34x, U48K 3.71x / 3.71x (both inherit p2061's 1288x724): U48K is the only one
beyond 3x down. Card r16 (`cards/20261105-rescustom-preview-r16`): U48K preview 1616x908 / 1608x904
(2.96x both), W48K 1616x572 / 1608x568 (2.96x / 2.97x, even -- its recording preview was squeezed);
fpl_formats.PREVIEW_MAX_DOWN = 3 and a test over every format. U48K.RCD `f5c71b44…`, W48K.RCD
`67803be7…`; core and the 3:2 formats as r15. Also seen: the frame guide shows in U48K's live view.
**On the camera (r16, 2026-11-05):** U48K records without the flashing (A001_163/164 at 23.98,
A001_165 at 29.97: 4784x2688, clean, steady). The preview's 3x limit was the cause. The frame guide
shows (the user).
**Frame guides (camera, r16, 2026-11-06):** the stock frame guide now shows in all four formats (OG4K,
OG48K, W48K, U48K), where before r16 it showed in none we tried. Not traced why (r16 changed only the
U48K / W48K previews). For W48K a custom 2.81:1 guide marks the recorded band: the parked letterbox is
covered for practical framing.

## UHDC: stock UHD cut 1:1 from the 1.52x band (static, 2026-11-06)
The user's choice: mode 196's 6288x2174 unbinned read, stock UHD's frame (3856x2170 / 3840x2160) cut
1:1 from its middle (3840 of 9568 columns, ~2.5x crop), enum 14. Modes 196..203 share hmax 534: donor
196, 23.98 / 24 / 25 / 29.97 / 48 / 50 / 59.94 at SIGMA's own words, plus 17.98 -- UHD at up to
59.94 (stock UHD: 29.97). Canvas: p2061's but the read (+0xF4/+0xF8) and the 1:1 resize (1023), as
stock's largest UHD crop step does from 8208x4320. No playback pairs (its clips are stock UHD size).
Its active size IS stock UHD's, so ogc_name (fp L) now leaves rows without playback pairs out of
the size match -- else every UHD-sized key would get its label (the UHDX lesson). Host-compiled test
of ogc_name (mutation: without the guard UHDC takes OG4K's key). Live view: the stock 16:9 view of
the whole sensor, not the crop. Card r17 (`cards/20261106-rescustom-uhdc-r17`): core `dd0ed74d…`,
UHDC.RCD `2ba5a75f…`, the other four as r16. 5 of 6 slots in use.

**UHDC on the camera (r17, 2026-11-06):** OCD05050500. A001_168 (23.98, 126 frames) and 169 (59.94, 24):
3856x2170, clean ~2.5x-crop pictures; W48K 29.97 / 59.94 (166 / 167) and OG4K 29.97 (170) still right.
But UHDC's live view flashed pink while recording -- although its preview is 2.99x / 3.00x (stock
UHD's). Stock's crop steps (p2062 .. p2079 / p2019, 1:1 from 8208x4320) differ from the base p2061 in
+0x0C/+0x10 1296x730, +0xA4 42, +0xD8/+0xE0 1296/2190; UHDC inherited p2061's (0 there). Card r18
gives UHDC those (fpl_formats.UHD_CROP_STEP): `cards/20261106-rescustom-uhdccrop-r18`, UHDC.RCD `19bba794…`. Correction (the user): the frame guides show in the
16:9 formats (U48K, W48K, UHDC), NOT in the 3:2 OG formats (whose display box the core changes).
**r18 on the camera (2026-11-06):** with the crop step's fields UHDC's recording live view froze on
a pink-yellow-white frame of lines and shapes (A001_171 / 172 record fine). Those values are the
8208x4320 read's, not 6288x2174's. Card r19: dropped; U48K's larger preview 1616x908 / 1608x904
instead (2.39x below the frame; the user suspected the preview again).

## OG4K in MOV, milestone 1: 29.97 (2026-12-11, static + emulated; card r33, not on the camera yet)
The camera-proven RAM recipe (MOV_CUSTOM_RES.md "Camera check (2026-12-11)", A001_300) moved into the
core, fp L only (`#ifdef OGC_FPL` / `if FPL`; the fp core is unchanged, 7b575c72). OG4K.RCD gets
RFLAG_MOV (FLAGS bit 3) and a required SEC_MOV (type 15, MINCORE 5: an older core refuses the file);
CinemaDNG OG4K is unchanged (FLAG 1, the same entries, canvas and views).
- **Going live in MOV:** with the format MOV (FMT_MOV = 1 -- the fp's camera-read value; on the fp L
  inferred: the same setter / getter code, and all 25 GET_FMT callers only compare with 0; S.RLOG+8 shows
  the boot value) and a row with SEC_MOV chosen, `transact` goes live with FLAG 2. FLAG consumers: the
  CinemaDNG ones are `== 1` now (bit-depth menu / class, virtual rates, the virtual profile's canvas,
  gs, m12, fps); aspect, LV32, ogc_out, the name label and Crop Mode greying stay on at 2. `ogc_restore`
  accepts MOV for such a row; the format setter hook runs through (phase 1 recomputes the frame-rate class
  when FLAG moved).
- **Picker:** `movpick` (bl 0xC043BC98, the MOV table, request in r4) and `movpick_eis` (bl 0xC043BC2C, the
  EIS table): the live key `OG4K29_97FPS` at crop 1.00 gets `{3, p101, mode 3, key}` (r33; r34: the stock
  entry instead, below); any other key of ours
  (another rate, EIS, a crop step) is rewritten to the stock key it stands for (`UHD25FPS`...) and goes to
  the stock lookup with the MOV words taken out -- a stock UHD take, never a stock entry on 2560 tables.
  In MOV the frame-rate list allows the MOV entries' rates only (29.97). pick8/10/12 stay the last veneers.
- **p101:** a standby group on p101 with condition 3 (only at FLAG 2): mov32.py's seven fields.
- **Live words** (SEC_MOV, claimed EXCL at the entry after checking each is its stock value, written at
  FLAG 2 / on a pick, put back on leaving, interrupts off): MenuItemMovieRecSize UHD 0xC073F994, the four
  GOP UHD bit-rate rows (as movsize.py) **and the four ALL-I UHD rows** (added: the same lookup walks them
  in ALL-I and would assert), with the live settings' {3840, 2160} pairs ([0xC30751F0]) moved to 2560 in the
  same section. **Not** live: the playback (0xC2F0495C) and output-list (0xC0BF60C4) UHD entries the RAM
  recipe also set -- the recording's source is 0xC073F990 alone (MOV_CUSTOM_RES.md "The source, narrowed
  down"), and their own 2560 entries go in at boot instead (below), so stock UHD clips keep playing.
- **Boot words** (claimed, written at the entry while a MOV row is on, back at release / power-off): the
  playback table's 640x480 entry -> {3840, 2560, 4, 1, 0}, the output list's 4096x2160 -> 3840x2560.
- **Hooks** (gated FLAG 2 and the MOV words in; the probes' rules): the five `bl 0xC0436750` + the stm at
  0xC0437264 (4K fmt-1 x6 bank-1 copy -> 2560 rows, 3840 x 2560 bytes, 5 frames; framepatch's LV rule
  1620x911 -> 1080 / 320x180 -> 213 kept -- not proven that ogc_out covers those copies, and it is a no-op
  where it does), `level` (Thumb blx memcpy 0xC071D890: level_idc 51 -> 60 above 36,864 macroblocks),
  `shade` (blx 0xC011C498 at 0xC02BE0C0: centre y outside 0..h -> h / 2). Hooks 68 of 96 (S.NEXT grew into
  0x500..0x57F; the MOV state at 0x580..), shims 0x1758 of 0x1800, cave +80 B (556 B for the core).
- **Fixed on the way:** `stock_mode` scanned 70 of the IMX455's 85 timing rows (mode 3 is row 83).
- **Tests** (test_fpl_rescustom, FPSUP_CAMERA=fpl): FplMovStaticTests (the section vs the recipe and the
  image, refusals, the hook sites), FplMovShimTests (each new shim with the real ogc_movh / ogc_pick under
  unicorn, the stock and gated-off cases), FplMovBootTests (the real Loader v4 and core booted in MOV and
  CinemaDNG: FLAG 2 / 1 / 0 across format and resolution changes, restore in MOV, the pick, p101 / virtual
  profile canvases, the rate list, the claims' stock bytes and power-off, a non-stock word keeping the row
  out of MOV). 18 source mutations, each caught (/tmp mutation script, not kept).
- **Card r33** (`cards/20261211-rescustom-og4kmov-r1`) = card r32 + core `9fcaa1d5…` (sha256
  9fcaa1d51479d5cc263874c81174e60d31adae44d124ad006a6b0e799bfa5390) and OG4K.RCD `eb2fc83d…`
  (eb2fc83da0f900b16fe5c057e36fdf0fcc49510a2ca9a9f90b6129def5254db6); the other four .RCDs, AutoRun,
  LOADER and the other sups as r32 (`rescustom_build.json` is the build's record).
- **To check on the camera:** (1) MOV, OG4K, **29.97** GOP: a take is 3840x2560 High@6.0, clean, no band;
  live view, half-press and recording views 3:2; **tap to focus during the take** keeps 3:2 (ogc_out is live
  now, it was not in the RAM test); (2) stock UHD and FHD MOV (and OG4K's 23.98 / 24 / 25 / EIS, which
  should fall back to stock UHD) record and play as stock; (3) CinemaDNG OG4K unchanged; (4) playback of a
  3840x2560 clip (expected: plays, with the known sticking) and of a stock UHD clip; (5) if OG4K MOV stays
  16:9 / 2160: read S.RLOG+8 (the format value; 1 is assumed) and S.MOV_WHY. Not covered: ALL-I, HDMI out,
  choosing OG4K while the rate is not 29.97 (greyed, but the take is then stock UHD until 29.97 is chosen).

**r33 on the camera (2026-12-11), MOV / OG4K / 29.97 / GOP:** before recording the core state was right
(FLAG 2, CUR OG4K, ASPECT 2, PICKOK 1, **FMTLATCH 1: MOV = 1 confirmed**; the settings and 0xC073F990 at
2560, the boot playback words in). Pressing record: artifacts, then a freeze (USB shell dead too).
movwatch: the planner 0xC375E208 took the picked entry (+0x08 / +0x10: the core's own type-3 entry,
0xC53E4B00-ish, where stock has 0xC0CBE804) but its slot sizes never followed (still live view's 1620x911,
4 x 4177920), where stock UHD and the RAM recipe also set +0x1C / +0x20 3840 x 2160 / 2560, +0x38 count,
+0x3C bytes. Reading: the firmware derives the pool entry from where the picked entry sits in its own MOV
table; mov32.py had edited the stock entry in place. Not found statically: no index / pointer-difference
computation from the table base (0xC043DB7C stores {0xC0CBE804, 17} at the descriptor's +0x30; a scan for
a `[.., #0x30]` load followed by a subtract and a shift found nothing) -- the consumer is untraced.
**r34** (`cards/20261211-rescustom-og4kmov-r2` = r33 with the new core / OG4K.RCD): the live key also goes to
the **stock** lookup as `UHD29_97FPS` (the hit still puts the MOV words in, PICKOK 1, aspect), and the stock
entry's mode word **0xC0CBE80C 155 -> 3** is a MOV live word (claimed, in while live, back on leaving) --
mov32.py exactly; p101 stays the standby group. The firmware so gets 0xC0CBE804 itself (tested: the real
0xC043CF88 returns it for the rewritten key). Other rates / EIS / crop steps as before (words out, mode 155).
Core sha256 971729095c466892e11b40b88d674868d276ef758c6a80dd62e63375171e918c, OG4K.RCD
ddcc80c4e23d558edba2d087bf71fb567f64aef6f14d422b5442bf99a6639256; fp core 7b575c72 unchanged; test_fpl_rescustom
39/39, the new mutations (the core's entry returned, the mode word dropped) caught. Note: while OG4K is live
in MOV the stock entry is shared -- a stock UHD 29.97 pick then (another row cannot be live at the same
time) would also get mode 3; leaving puts 155 back.

**r34 on the camera (2026-12-11 / 12-16), MOV / OG4K / 29.97 / GOP:** the record start is right (the planner
took 0xC0CBE804, the job 5 x 9,830,400 B, the display path 3840x2560; no artifacts, 3:2), but every take
**hung ~30 s at stop** with a **slow counter**; the clip is complete all the same (A001_302: 540 frames,
18.0 s, audio in step, 15 MB/s like the recipe's A001_303). Bisected with RAM writes: not the three
recording hooks (the probes in their place: same hang), not the playback / output list entries (the
recipe's in-place 2560 on top: same), not the settings' +0x3C class word (2 with OG4K, 3 with UHD; set to 3:
same) nor the second size pair; the `invalid path` (-5, 0xC0368124) at each record start is in good takes
too. The core's counters during a take: MOV_HITS ~21/s (the key builder, once per frame, also in live
view: harmless), MOV_SHD 30/s, and **OUT_HITS ~2.2/s -- ogc_out, 0 in live view**. With the out hook back to
stock in RAM (fp L site **0xC04380B0**, not the fp's 0xC0437E98; stock `push {r4, r5, lr}`) the take
stopped at once, the counter ran normally and the view stayed 3:2 (the frame-pool rule and the LV cells
suffice in MOV). Reading: the record path re-reads the main output descriptor ~2x/s and our template in
place of its own made it reconfigure each time.
**r35** (`cards/20261216-rescustom-og4kmov-r3` = r34 with a new core): ogc_out arms on the live row only
in CinemaDNG (FLAG 1), and as before for a 3:2 playback row. Core sha256
774e710a2246c6a04f40a8b7ea5d6ff59c1964b3854e164c10bfda5f1d79220e; the .RCDs as r34 (OG4K ddcc80c4);
fp core 7b575c72 unchanged; test_fpl_rescustom 40/40 (new: test_out_template_only_in_cinemadng, which the
old condition fails).
**r35 on the camera (2026-12-16):** takes stop at once, counter normal, view 3:2. Tap-to-focus during a take
still showed the squashed 16:9 view (MOV_CUSTOM_RES.md: the take's preview copy holds the whole 3:2 frame
squeezed into 1920x1080). **r36** (`cards/20261216-rescustom-og4kmov-r4` = r35 with a new core): ogc_movh's
MH_FRAME rule also gives that copy (1920x1080, fmt 0, x4, bank 0; a 3:2 row live in MOV) 1620 columns --
the RAM test of it kept 3:2 through the tap. Core sha256
83068beb87847d406d47791cd8e2216fe54bd4f46502870ee11a28fed5653578; .RCDs as r34; fp core 7b575c72 unchanged;
test_fpl_rescustom 40/40 (the frame test extended; the rule disabled fails it).
**Tap-to-focus in CinemaDNG (2026-12-16).** W48K and UHDC takes: the tap view showed the picture stretched to
3:2 (back to normal when the focus-area selection ends). Every row records on OG4K's 3:2 base profile
(p2061), whose take preview copies are 1620x1080 (fmt 0, x4, bank 0) and 320x213 -- stock CinemaDNG UHD's
take has 1920x1080 / 320x180; W48K's live view 1620x911 / 320x180. framepatch.py LV 2 (RAM): 911 / 180 gave
a 16:9 tap view (better, not W48K's); 571 / 113 (the active 4768x1680) was wider than the recording view;
694 / 137 -- the recording view's frame, aspect 5 = 21:9 in the firmware's aspect table 0xC0B846E0 -- kept
the recording view's shape through the tap. **r37** (`cards/20261216-rescustom-og4kmov-r5` = r36 with a new
core): ogc_movh's frame rule, CinemaDNG (FLAG 1) and a row that is not 3:2: those two copies get the rows of
the row's aspect (3 16:9 911 / 180, 5 21:9 694 / 137, 9 2:1 810 / 160; precomputed, the core has no divide).
Core sha256 7e9fecb61ca7659ca22f5e33e4a8bbbb3eae4b90670197d922e9da57ca9cd752; .RCDs as r34; fp core
7b575c72 unchanged; test_fpl_rescustom 40/40 (the frame test: 21:9 and 16:9 rows, a 3:2 row untouched; the
branch disabled fails it). Note: aspect 5 is 21:9 (2.33:1) while W48K records 2.81:1 -- the recording view
frames it narrower than it records.
**W48K's own aspect (2026-12-16).** The user: W48K's views looked warped -- aspect 5 is 21:9 (2.33:1), W48K
records 4768x1680 (2.84:1). RAM test: W48K's row aspect 9, the ratio shim's 2:1 pair -> {4768, 1680}, the
take preview 1620x571 / 320x113: live view right, recording and tap views the same shape. **r38**
(`cards/20261216-rescustom-og4kmov-r6` = r37 with a new core and W48K.RCD): fp L only, the ratio shim answers
aspect 9 with the live (or playback) row's own {AW, AH} (no other fp L format uses 9; the fp keeps 2:1);
W48K aspect 9; the CinemaDNG preview rule takes aspect 9's rows from AW/AH (rounded, v3's udiv): W48K
571 / 113. The live-view windows (W48K_LV) are unchanged. Core sha256
f5f663b2e013016ae51672d6765b387bfe5ffa98fc23e197ac0a8e3bfb805237, W48K.RCD
2711a32e3b81a9b75d0982561e39cd8ac19e26fdaa95b80dc4a6946ff773d245, the other .RCDs as r37; fp core 7b575c72
and the fp .RCDs unchanged; test_fpl_rescustom 41/41 (new: the ratio shim; the preview rule at aspect 9;
both mutation-checked).

## UHDC in MOV (2026-12-16, static + emulated; card r39, not on the camera yet)
UHDC (3840x2160 cut 1:1 from the 1.52x band) records MOV H.264 at every rate it has in CinemaDNG --
23.98 / 24 / 25 / 29.97 / 48 / 50 / 59.94 -- at the stock UHD encode size. UHDC.RCD gets RFLAG_MOV and a
SEC_MOV; CinemaDNG UHDC is unchanged (its entries, timing, canvas, crop 248, LV windows, r37 / r38 preview
rule).
- **Entries (r33's rule: the firmware always gets an entry of its own MOV table):** each rate names the stock
  entry of the same rate by its pid (the core finds it in crop step 1.00's table 0xC0CBE804 x 17 at boot and
  hands the stock lookup **that entry's key** -- a general form of OG4K's `UHD29_97FPS` rewrite, which it now
  uses too). 23.98..29.97: the UHD entries (p161 / p141 / p121 / p101); 48 / 50 / 59.94 have no UHD MOV key:
  the FHD ones (p251 / p216 / p181). Each entry's mode word is a live word: UHDC's own stock modes
  (capture_modes: 203 / 202 / 201 / 200 and 198 / 197 / 196, the 6288x2174 1x1 band, SIGMA's timing) --
  no virtual mode in MOV.
- **Profiles:** standby groups (condition 3, MOV only) make each pid the stock MOV UHD **2.48x crop step**
  (p119 / p139 / p159 / p179: 1:1, +0xA4 0, scale 1.0, the 3856x2170 / 3840x2160 frame) with UHDC's read,
  keeping its own +0x30 cadence; the FHD pids also get that frame (and +0x44 2, UHD's). Tested against the
  image. (So at 23.98..29.97 UHDC MOV is stock MOV Crop Mode at 2.48x on the 1.52x band's read instead of
  8208x4320.)
- **48 / 50 / 59.94 at the UHD size** (A001_262's route): the resolution setting stays UHD, so the record
  start sizes the take 3840x2160 from 0xC073F990 itself; the FHD bit-rate rows of rate codes 8 / 7 / 6 (GOP
  0xC0BC1F00 / F24 / F48 and ALL-I 0xC0BC1D2C / D50 / D74) answer for 3840x2160 while UHDC is live (no
  3840-wide row of another height: no assert), and the FHD recording pool copy (1920x1080 fmt 1 x6 bank 1)
  gets the UHD frame (3840x2160, 8,294,400 B, x6 -- the UHD entry's shape) after an FHD-key pick (S.MOV_FHD).
- **Not used for UHDC:** OG4K's 2560 words / settings / 2560 pool rule (now skipped when the size does not
  change), level 6.0 (self-gating: 32,400 macroblocks), playback boot words, the 3:2 preview / LV rules
  (aspect 2 only); ogc_out stays off in MOV. The shading-centre repair stays armed (self-gating).
- **Limits raised (fp L):** MOV_MAX_ENT 8, MOV_MAX_LIVE 24 (UHDC: 7 entries, 19 words); S.MOV_FHD 0x5B0;
  MOVE gets the stock entry / key. OG4K.RCD, the other .RCDs and the fp core / fp .RCDs are unchanged.
- **Tests:** test_fpl_rescustom 47/47 (new: FplUhdcMovStaticTests 2, FplUhdcMovBootTests 4 -- picks at every
  rate through S.FN with the real stock lookup finding its own entry with UHDC's mode, EIS / stock keys,
  CinemaDNG / FHD / power-off restore, the pool rules, the canvases, OG4K <-> UHDC hand-over on one card);
  9 source mutations, each caught.
- **Card r39** (`cards/20261216-rescustom-uhdcmov-r1` = r38 with the new core and UHDC.RCD): core sha256
  b1b7692900c48c6256fe0df07eb57e68ce73e9913f5bf90603916213d5dad473, UHDC.RCD
  a25e2786c2ff2a901d12029c508e87ca485c6f4efec73d8772d24fa3f34fc509; fp core 7b575c72.
- **Camera plan:** (1) **UHDC 29.97 GOP first** (UHD key, stock-sized pool, nearest to stock Crop Mode):
  3840x2160 High@5.1, the 2.5x crop centred, not stretched; live / recording / tap views; S.MOV_WHY 0,
  MOV_HITS rising, MOV_FRM 0. (2) 25, 24, 23.98. (3) Whether the MOV frame-rate list offers 48 / 50 / 59.94
  with UHD's resolution (our gates allow it; the firmware's own MOV class is untested); then **59.94** with
  movwatch on the planner 0xC375E208 at record start (slot 3840x2160 x6 / 8294400 expected, MOV_FRM 1) --
  watch for a freeze, stripes or a repeated picture (the pool), a slow counter / long stop (r34's symptom),
  and the clip's frame count (~500 Mpx/s through the ISP, not only the encoder). (4) Stock UHD 23.98..29.97
  and FHD 48..59.94 MOV with UHDC not chosen; OG4K MOV 29.97; CinemaDNG UHDC 29.97 / 59.94. Open: the
  H.264 level at 48..59.94 UHD (5.1 like A001_262, 5.2 by the spec), ALL-I, EIS at 48..59.94 (no stock
  UHD..EIS key: the firmware's own fallback), playback of a 59.94 UHD clip.

**UHDC in MOV on the camera (r39, 2026-12-16):** A001_346..349 UHDC 29.97 / 25 / 24 / 23.98 and **A001_350..352
48 / 50 / 59.94**: all 3840x2160 at their rates, no gaps / decode errors, real pictures (59.94 and 48 too).
**Wrong for 48-59.94 (found 2026-12-22):** GOP lost frames in these clips too (A001_350-352); see "The MOV encoder's
speed" below. Only decode errors and distinct frames had been checked, not the clip's length against the clock.
At 48 / 50 / 59.94 the live view froze with patterns during the take (the camera and the recording did
not). Regressions A001_353 stock UHD 29.97, A001_354 stock FHD 29.97, A001_355 OG4K MOV 29.97 (3840x2560):
normal.

**UHDC 48-59.94 live view (2026-12-16/18).** At those rates the live view froze with patterns during
every take (the recording right). Not the display record's box (0xC01BA608 builds 0xC302439C: box =
(read / binning - 1) * 1024 / scale + 1 - margin, 6272 wide from the 6288 read): stock's FHD 59.94 4.96x
crop step (p213, mode 196) runs the same box. Not the take preview's shrink either: **r40**
(`cards/20261218-rescustom-uhdcmov-r2`, core 34035c2d…: the 640x360 fmt 0 x4 preview copy -> 1280x720
while S.MOV_FHD) had the 1280x720 slot and still froze -- the rule is withdrawn (not in the source; the r40
card stays as a record only). What does distinguish a running live view (camera 2026-12-16/18): with the
core's FHD-key pool rule (the FHD recording copy 0xC2F31298 + 0x18C 1920x1080 fmt 1 x6 bank 1 -> 3840x2160
x6) the display's source (disp0 +0x18/+0x1C) is 3840x2160 and the view freezes; with that copy left
1920x1080 (framepatch.py, whose 1920-wide dispatch then skipped the MWxMH rule -- fixed 2026-12-18, the
MWxMH rule is tried first now) the view ran and the encoder still wrote real 3840x2160 frames (A001_364;
A001_361 the same setup broken: the 8,294,400 B frames overrun the 6 x 2,088,960 B buffers). Static: disp0
+0x18/+0x1C = 0xC01D2A68(path) = the display object 0xC31DF1E8 + 0x6EC * path +0x588/+0x58C (while the
path's +0xA8 flag is set; else +0x324/+0x328, the screen), written by 0xC01CFAEE from the image path slot
0xC31DD978 + 0x1B0 * path +0xB8/+0xBC, which 0xC01CE318 copies from a struct filled at 0xC01CC922 from
0xC01D0700 = the settings block 0xC31DDCD8 + 0xA88 * path +0xA64/+0xA68 (its writer untraced). The
encoder job's size comes from the movie settings (0xC0389EC0), its frame bytes / count from the pool copy
(0xC038A178). Next (RAM, framepatch.py `install 2160 6 0 3840 1920x1080 keep`): the FHD copy keeps
1920x1080 and gets only 8,294,400 B (6 frames) -- buffers big enough, the display's source left small.
**Where the take's live view comes from (static, 2026-12-18).** MovSigProcess's display set-up 0xC0429B28
(from 0xC0428CD0; live-view start, record start / stop) turns the frame planner's slots (0xC0437118:
planner + 0x18 + 0x34 i) into display planes (0xC04288A8: w / h, count, buffers base + k * bytes, format
from the slot id) and gives slot 0 to layer 0 of path 0 (0xC01D3250 cmd 0 -> display object 0xC31DF1E8
+0x320.., the +0x324 / +0x328 size disp0 +0x18 reports), slot 1 to layer 1 (+0x394..), slot 2 to layer 2.
During a take slot 0 is the encoder's frames, slot 1 the take preview: the live view shows the encoder
frames -- 3840x2160 at 48-59.94 freezes it. disp0 +0x10 / +0x14 are float scales, not buffer addresses.
RAM test: tools/probe/planeswap.py (the slot-0 lookup at 0xC0429C74 hands out slot 1 when slot 0 is a
3840x2160 x6 take and slot 1 the FHD key's 640 / 1280-wide preview).

**UHDC 48-59.94 live view: conclusion (2026-12-18/21, camera + static).** Every test agrees: a take has one
picture, the encoder's; at 48-59.94 it must be 3840x2160, and the screen (display layer 0 = the encoder slot)
cannot follow it at more than ~30/s.
- planeswap.py (hook of the slot-0 lookup bl 0xC0429C74 in MovSigProcess 0xC0429B28): layer 0 on the take's
  preview slot (r40's 1280x720, native 640x360, or with the encoder's format flags) -> static garbage / mostly
  grey; layer 0 on the encoder buffers told 1920x1080 (mode 3) -> static grey. The preview slot is not a
  displayable live picture on the FHD route; clips stay clean (A001_369).
- dispcount.py (call counters along the live-view task chain): stock FHD 59.94 take: frame job 0xC01C3968 and
  task C's handler (bl 0xC01C1920 at 0xC01C18D8) 60/s, display task 0xC01C3708.. 0 (display mode 0: the LCD is
  fed by hardware from the write channel); UHDC 59.94 take: the same chain at 30/s with a few task C aborts,
  layer 0 3840x2160 x6. dispframe.py (per-frame ring in that handler): the write channel's index (hw
  0x30192024 bits 24-28) cycles 0..5 normally; layer 0's buffers are spaced 0x1FA400 in 4-byte words
  (= 8,294,400 B: correct; 0xC03C8058 stores (phys - 0x40000000) >> 2).
- `framepatch.py ... keep` (pool copy stays 1920x1080 with 8,294,400 B frames): view runs but the scaler then
  writes 1920x1080 pictures (A001_365: picture only in the top quarter) -- the pool copy's w/h is both what
  the scaler writes and what the display reads. The earlier "working" r40-probe runs had the FHD pool
  unconverted by accident (rule order in framepatch.py, now fixed): A001_361 / 366 tiled FHD frames.
- Stock FHD 119.88 (the user's lead): during its take the live-view tasks run 0/s and layer 0 is the live-view
  buffers (1620x911 x4) -- the whole take stays on the video live-view profile p51 (all slot-0 values = p51;
  its entry p566 / mode 154 / kind 15 is never switched to), and the recording is made from that FHD-sized
  pipeline. One picture again, just a small one; not transferable to a 3840x2160 recording.
Outcome: 48 / 50 / 59.94 record correctly with a frozen live view during the take; a running live view would
need a second, smaller picture the pipeline does not produce on any stock route. Probes: dispcount.py,
dispframe.py, disppaths.py, planeswap.py, uhdcdisp.py; framepatch.py (`keep`, MWxMH, LV 2/3, width).
- Display mode 2 (the firmware's every-other-frame display path, 2026-12-21): writing *0xC31DD8F0 = 2 mid-take
  froze the whole camera at once. dispmode.py (hook of the bl 0xC01D4568 at 0xC01CE894, the image-path set-up:
  at the UHDC take -- slot kind 0, not 0x2A, since UHDC's MOV profile has +0xA4 0 -- the firmware's own
  function called with (0x18, 1) -> mode 2): the screen alternated about once a second between the last
  live-view frame and pink noise, then the camera froze completely (USB gone). Static reading (dispmode.py's
  notes): in any mode other than 0 the pipeline job 0xC01C8238 points the ISP write channel at the display ring
  (display object +0x6A8..), which the allocator 0xC01CEBA8 builds only for kinds 0x18 / 0x29 (6 x w*h*2 B
  plus a w*h*4 work buffer); the display task then converts ring frames into layer 0 -- the encoder's input.
  For this take the ring was never built and the encoder lost its frames; building it at 3840x2160 would need
  ~133 MB and would still feed the encoder converted frames. Mode 2 is not a display-only switch.
- Stock FHD 119.88 vs UHDC 59.94 (2026-12-21, dispcount.py / upcount.py): during a 119.88 take the whole
  live-view chain rests (task R2V dormant; the builder task MANAGER 0xC01BF068 waits on the job-done semaphore
  *0xC2F233DC, signalled at the end of the per-frame pipeline job 0xC01C6B70 / 0xC01C6D7A; S2R / tasks B, C idle)
  while the sync interrupt 0x79 (0xC0121D18) runs at 120/s and signals sem *0xC2F23478 unconditionally; display
  layer 0 = the encoder's 1920x1080 x6 and the screen moves (display hardware alone). Neither the image-path
  kind (p566's 15; tried on UHDC: no change) nor *0xC31DDCE8 (0 at 119.88) is the 119.88 switch. Parking the
  chain in a UHDC 59.94 take (*0xC31DDCE8 = 2 -> the builder waits on sem *0xC2F2348C): every chain stage
  60/s -> 0/s, the screen still frozen; the stop was clean. So with the software chain out of the way the
  display hardware shows 1920x1080 at 120 fps and 3840x2160 at 30 fps, but not 3840x2160 at 60 fps.
  Probes: upcount.py (10 sites: sync IRQ, builder, master, send), dispmode.py.
- Last combination (2026-12-21): planeswap.py mode 3 (layer 0 = the encoder's buffers as a 1920x1080 plane) and
  the chain parked (*0xC31DDCE8 = 2) in a UHDC 59.94 take: screen still frozen. No firmware-level lever left
  for a running live view at 3840x2160 above 30 fps.
- With the chain parked the display does refresh a 1-2 px column at the left edge (the user, plane-swap mode 3
  + parked); the rest stays frozen. The display record (box 6272x2164, window 3840x2160 @1216) is not rebuilt
  while the chain is parked. readcrop.py (UHDC's FHD-route group read +0xF4 6288 -> 3856, applied before the
  take): the image path read became 3856x2174 but the display box stayed 6272 (it comes from another read
  source), live view unchanged; with the chain parked the screen stayed frozen.
- Display controller, measured (2026-12-21, vddcount.py: display VD IRQ 0x7A 0xC012CB78 sampler, VDD task
  0xC012CC88 only paces the live-view tasks): the LCD during a take is fed by the display controller
  (0x30190000) linked in hardware to the ISP writer (unit 4 kind nibble C -> E in 0x301902C0). FHD 119.88:
  VD ~260/s, scan-out index 0x30192000[4:0] 0..5 one step per VD, link 0x30220074 / 0x30220210 = 0x056821A0.
  UHDC 59.94: VD ~14/s, index every second VD and sometimes backwards, link registers 0x5 / 0x3, all other
  display registers identical. 1920x1080x120 and 3840x2160x30 are both 249 Mpx/s (both work); UHDC 59.94 is
  498 Mpx/s: the writer -> display link stalls. The box-geometry fields (slot +0x44/+0x48, override settings
  +0x33C/+0x340) are not rebuilt during a take. Probe: vddcount.py.
- The LCD is display unit 3 (0x30190140..; +A0 (out_w-1)|x<<16, +A4 out_h|y<<16, +A8/+AC h/v step
  src*1024/out, +80 source pitch in words; sole writer 0xC00E4950 from the layer set-up 0xC00DBCD8, called via
  0xC00E64D0). unitlock.py: during a UHDC take all unit-3 writes happen around record start (live view's 1620
  config, then the take's 3840); mid-take the unit holds the take's config steady and its scan-out index
  advances -- still frozen (1-2 px live column at the left). In kind E (line-synced to the ISP writer, 0x30190068
  0x00320032) the unit evidently can't fetch 3840-px lines at the writer's 59.94 line rate. Switching unit 3 to
  kind C mid-take (linktest.py kindc: 0x301902C0 bits 19:16 E -> C, 0x30190068 -> 0x00100001) made the screen
  update ("active garbage"): in kind C the unit reads its own buffer table (0x30190190.. = live view's 1620x911
  buffers) with live view's config. Next: kind C fed with the encoder's six buffers and the 3840 config.
- Kind experiments on unit 3 mid-take (2026-12-21, kindcfeed.py and plain writes; a kind change makes the
  firmware re-apply live view's set-up -- slots 0x02600400.., +A8 0x654, +80 0x32A, 0x30190038 0x8700CF --
  so slots / geometry are re-written after it; then they hold):
  kind C + encoder slots + every-second-line geometry (pitch 0xF00, +AC 0x10000780, +A8 0x10000F00): mosaic
  with occasional flashes of the real image (the user: likely timing -- kind C follows another writer's
  index); kind C + full geometry (pitch 0x780, A8/AC 0xF00), also with 0x30190038 = 0x8700F3: static
  green/pink vertical lines; kind D + encoder slots + take geometry: static turquoise vertical lines; kind E
  + every-second-line geometry: frozen static lines. The kind-E take state vs live view's kind-C state differ
  only in kind, linesync, slots, pitch, A8/AC and 0x30190038. Next: kind C + half geometry + mode 3 fixed slot
  (timing test), then the encoder writer's index for kind C. Probes: linktest.py, unitlock.py, kindcfeed.py,
  readcrop.py, dispmode.py, upcount.py, vddcount.py.

**UHDC 48-59.94 live view: a running picture (camera 2026-12-22).** This replaces the "no firmware-level lever
left" conclusion above.
- Kind E is the encoder frames' own format (their bytes look compressed: high entropy, 1 B/px); no other kind
  decodes them. The frozen screen is one line repeated downwards (the user), as from a unit that stalls on its
  first line. kindfmt.py: kind E with the line sync off and a fixed slot, full or every second line, also with
  the unit switched off and on again: no change. There is no commit register for unit writes; reading a unit
  register back only returns what was written.
- **The take's preview is live and plain**: ISP output dev3's ring (0x30220240.., planner slot 1) holds 4:2:2
  frames that change throughout the take -- 1280x720 with r40's preview rule, 640x360 without.
- **previewfeed.py**: unit 3 in kind C on those four buffers with *their* size (pitch 0x280, +A8 / +AC
  0x10000500, lsync 0x100001) showed the full moving picture; with the take's 3840 geometry still in place the
  screen showed 12 small pictures (3 across x 4 buffers), which identified it. A001_406 (85 s, 5,100 frames,
  the test inside it) decodes without errors, pictures right. The earlier planeswap tests swapped the plane;
  why they gave garbage is not settled (likely the kind stayed E: not measured).
- **In the core (r41, `cards/20261222-rescustom-uhdcmov-r3`, core 3687273f…; superseded by r45, below):**
  ogc_movh MH_FRAME makes the FHD-key take's preview copy 640x360 -> 1280x720 (r40's rule); the new hook `lcd`
  (Thumb entry of the unit set-up 0xC00DBCD8, all three callers) hands MH_LCD the description: unit 3, kind E,
  3840x2160, first buffer = planner slot 0's -> the preview's buffers, size and kind C. Unit 0 (HDMI) is left
  stock. Emulated with the firmware's own set-up code: without the rule it arrives at the frozen take's
  registers, with it at the working test's. 50 tests; fp core unchanged 7b575c72; .RCDs unchanged.

**UHDC 48-59.94 live view, finished (camera 2026-12-22): r42-r45, cards `uhdcmov-r4` .. `-r6`.**
- A blocky, tearing picture in some takes: the LCD read a preview buffer that was being written. The writers' ring
  positions are at 0x301832E8 (encoder, 0..5) and 0x301835E8 (preview, 0..2); 0x301821E8 / 0x301833E8 (r44) belong
  to other units. The LCD's index is the encoder's - 1; (encoder - preview) mod 3 is normally 1, in a blocky take 2.
- r45 (core d3cbd729...): a hook on the display's VD interrupt (0xC012CB78) measures that distance and, once it has
  been the same for 6 VDs, rewrites the LCD's buffer slots. The frame held at the stop comes from the preview too.
  The user: the vertical lines at the stop are gone; blockiness still appears at times but clears after a few frames.

**The MOV encoder's speed (camera 2026-12-22).** The H.264 encoder, not the sensor or the image processing (both ran
at the full rate), limits the fast custom rates. Over its limit the camera drops frames, and the file is shorter than
the take. The audio is cut equally, so equal picture / sound length proves nothing: compare with the clock.
- GOP: ~280-290 Mpx/s (~35 UHD frames/s). ALL-I: ~440 Mpx/s (~53).

| Format | Rate | Mpx/s | GOP | ALL-I |
|---|---|---|---|---|
| UHDC | 59.94 | 497 | ~35 fps | ~53 fps |
| UHDC | 50 | 415 | ~34 fps | 50.0 fps |
| UHDC | 48 | 398 | ~35 fps | ~48 fps (file length known to half a second) |
| OG4K | 29.97 | 295 | loses ~4-6%, repeated frames | 29.8 fps by the slope of two takes; only 5 frames checked for repeats |
| UHDC | 23.98-29.97 | <= 249 | no loss seen; no long take yet | - |
| OG4K | 25 / 24 | 246 / 236 | 25.0 / 24.1 fps, no repeats | 25.0 / 24.0 fps, no repeats |

- Stock FHD 119.88 GOP (249 Mpx/s): 119 fps. CinemaDNG UHDC 59.94 and 48: no repeated frames.
- Data rates (from the files): OG4K ALL-I ~437 Mbit/s = 55 MB/s, the UHD ALL-I row's; UHDC 48 / 50 with r46 ~245 Mbit/s =
  31 MB/s, the FHD ALL-I row's, for a UHD picture.

**r46: OG4K 24 / 25 in MOV, the fast rates always ALL-I (card `uhdcmov-r7`, core d00b4d9d...). Camera-tested the same day.** 52 tests; fp core unchanged 7b575c72.
- **OG4K 24 / 25**: the stock UHD entries p141 / p121 (modes 160 / 159) go to mode 3, OG4K's full-height read, with
  p101's binned canvas. SIGMA has that read at 29.97 only, so at the pick the core gives mode 3 the frame timing and
  nominal fps of mode 157 / 156 (24 / 25, same hmax 580); a MOV entry's mode word names that mode in its high half.
  The words are claimed and go back to stock when OG4K leaves MOV.
- **OG4K 29.97, UHDC 48 / 50**: while the format is live, the rate's GOP bit-rate row carries the ALL-I row's structure
  (+0x14 = 5) and bit rate (+0x20). The job set-up 0xC0389EC0 takes both from that row, so either quality should
  record ALL-I; the menu may still say GOP.
- **UHDC 59.94**: no longer offered in MOV; CinemaDNG keeps it.
- **Camera (A001_481-491):** the rates in the table above are slopes between a short and a long take (40 s GOP, 24 s ALL-I
  at most). All 4,217 frames of the 11 clips decode, none repeated. OG4K 29.97 and UHDC 50 / 48 taken with GOP selected are
  ALL-I throughout. The user: the 24 / 25 live view looks smooth.
- Menu quirk: after a change of resolution the rate list keeps the old format's rates until Record Settings is reopened.
- **23.98 (card `uhdcmov-r8`; same core, OG4K.RCD only)**: p161 / mode 161 -> 3 with mode 158's timing. 52 tests.
  Camera (A001_495-498): 24.0 fps by the slope in GOP (10 s and 75 s takes) and ALL-I (8 and 24 s), files tagged 24000/1001,
  pictures right; no repeats in the first 22 / 4 frames. Open: longer ALL-I takes.
