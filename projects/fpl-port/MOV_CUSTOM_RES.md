# Custom resolutions in MOV on the fp L: first look (2026-11-11)

Static reading of `out_fpl/MAIN_c0000000.bin` only. Nothing tried on the camera.

## Where RES-Custom stands

The core only goes live when the recording format is CinemaDNG: `ogc_fmt` (the format setter hook,
`C005BE58` on the fp) latches the format in `S.FMTLATCH` and `transact` takes the row down unless it
is 0 ("the MOV guard", OG_MULTIFORMAT_CORE_DESIGN.md). In MOV every custom row is stock UHD. That
is by design, not a failure: every hook (picker entries, virtual profiles in the CinemaDNG class
p2001..2989, the raw raster) is for the CinemaDNG path.

## How stock MOV is built

- **Profiles p101..989 are MOV** (822; classifier flag as CinemaDNG's). They have **no raw raster**
  (+0x00 / +0x04 = 0). The buffer CinemaDNG profiles use as the *preview* (+0x0C / +0x10, active
  +0x20 / +0x28) is, in MOV, **the picture that is encoded**: 3856x2170 / 3840x2160 for UHD
  (p101: +0x44 2), 2864x1612 .. 3024x1702 for FHD (+0x44 1; scaled again to 1920x1080 later).
- **The sensor reads are the ones our formats use**: 4784x2700 (U48K's mode family; p101, UHD),
  4784x1700 (W48K's; FHD high rates), 6288x2174 (UHDC's; FHD), 8208x4320, 9568x5382, 3184x1796.
  Read -> picture by +0x60 / +0xD0 (1269 = 4784 -> 3856) as in CinemaDNG. So the sensor / scaler
  half of a custom MOV size is the canvas, which RES-Custom already drives.
- **The encoder half is table-driven with fixed sizes:**
  - `0xC0B88B3C`, rows {w, h, rate, code}: 4096x2160 @ rate 2 (24.00; code 56), 3840x2160 @ rates
    1..4 (23.98 .. 29.97), 1920x1080 @ rates 1..10 (.. 119.88). A **DCI 4K 24p row exists** that
    the menu does not offer.
  - `0xC0BC1C9C..`, rows with a bit rate (438500 / 138500 / 118500 / 98500 kbit/s: ALL-I UHD / FHD,
    GOP UHD / FHD), w, h, a size flag, the rate: only 3840x2160 and 1920x1080.
  - `0xC0741804`: a size list 4096x2160, 3840x2160, 1280x720, 1920x1080.
- **Throughput:** stock's fastest modes are UHD 29.97 and FHD 119.88 -- both 248.6 Mpx/s. That
  equality suggests the encoder's limit is about 250 Mpx/s (not proven).

## What that means per format

| Format | Picture | Mpx/s at 23.98 / 29.97 | Verdict |
|---|---|---|---|
| UHDC | 3840x2160 | 199 / 249 (59.94: 497) | Up to 29.97 it is what stock Crop Mode MOV already gives; the point of UHDC (48..59.94) is twice the encoder's apparent limit. |
| W48K | 4768x1680 (8.0 Mpx) | 192 / 240 | Fits the throughput up to 29.97 and H.264 level 5.1's frame size (31,694 macroblocks <= 36,864). Open: 4768 is wider than anything in the tables (4096). |
| OG4K | 3840x2552 (9.8 Mpx) | 235 / 294 | 23.98 / 25 fit the throughput. 38,400 macroblocks > 36,864 (level 5.1 / 5.2): needs level 6 or a slightly smaller 3:2 (3744x2496 = 36,504). Taller than anything in the tables (2160). |
| U48K | 4768x2672 (12.7 Mpx) | 305 / 382 | Over the limit at every rate. |
| OG48K | 4768x3176 (15.1 Mpx) | 363 / 454 | Over the limit at every rate. |
| (DCI 4K) | 4096x2160 | 212 / 265 | Already in the encoder table at 24.00: the cheapest new MOV size to try. |

## What a build would need

1. Core: let chosen rows stay live in MOV; MOV picker entries; virtual profiles in the MOV class
   (p101..989) whose canvas carries the picture size (+0x0C / +0x10 / +0x20 / +0x28), read and scale.
2. Encoder: where the frame size reaches the H.264 encoder (SPS) and the file writer (track
   header), and whether sizes outside the tables are refused, clamped or simply used; a bit-rate
   row for the new size.
3. In-camera playback of the clip, the live-view box (as UHDC / W48K), menu / label work.

## Cheapest first experiment (RAM only, no card change)

In stock MOV UHD: change the live MOV profile's picture to something *smaller* than UHD and inside
every limit (e.g. 3840x1608, 2.39:1: +0x10 / +0x28 and the matching table rows), record, and look
at the file: its SPS size, whether it plays, whether the picture is right. That says whether the
encoder takes its size from the canvas / tables at all. Only then are 4096x2160 and W48K worth
trying.

## Camera tests (2026-12-02, RAM only, stock MOV UHD 24p GOP)

- The profile a MOV UHD 24p GOP take builds is **p141** (tools/probe/pidring.py): read 9568x5382,
  scale 2539 (2.48x), buffer 3856x2170, active 3840x2160, +0xD8 / +0xE0 3856 / 2170, rate 24f.
- **Test 1, canvas only** (p141 +0x10 1618, +0x28 1608, +0xE0 1618): records without errors; the
  recording live view is stretched vertically; the file (A001_243) is still **3840x2160**, H.264
  High@5.1, its picture **stretched vertically ~1.34x** (2160 / 1608) against A001_242 (stock).
  So the canvas sets the area and rows of the picture, and a scaler after it fits the picture to
  the encoder's fixed 3840x2160.
- **Test 2, + the encoder table row** (0xC0B88B5C {3840, 2160, 2, 51} -> 1608, written in live view
  before the take): unchanged -- A001_244 3840x2160, stretched as in test 1. That table is not
  where the encoder's size comes from at record time (or it is read earlier: boot / mode change).
- Open: where the encoder (and the scaler before it) takes 3840x2160 from. Next: a record-start
  RAM dump in MOV (recdump.py early) diffed against stock, for the encoder's configuration; or the
  code that reads 0xC0B88B3C / the bit-rate table and when it runs.
- **Test 3, the same + re-selecting** (FHD -> UHD and MOV -> CinemaDNG -> MOV after the RAM
  writes): unchanged -- A001_245 3840x2160, stretched. The table at 0xC0B88B3C does not set the
  encoder's frame size even when the MOV set-up is rebuilt.
- **Record-start dumps, MOV UHD 24p GOP vs FHD 24p GOP (tools/probe/recdump.py, same boot):** the
  encoder's job settings (0xC38D5E30 / 0xC38D69C4: GOP bit rate 118500 / 58500, 3840x2160 /
  1920x1080, frame area 8294400 / 2088960), encoder sizes (0xC375E1A4..), a scaler in -> out
  (0xC3414754: 3840x2160 -> 3840x2160; the 1608 test's stretch), and a movie-settings block copied
  six times ({3840, 2160, 4, 1, 1, 2, 0, 3840, ...}).
- **Test 4, the movie-size list** (0xC0741804 {3840, 2160, 1280, 720, 1920, 1080}; UHD -> 1608,
  re-selected): unchanged -- A001_249 3840x2160, stretched.
- **Test 5, the bit-rate table** (0xC0BC1C74.., rows {.., bit rate, w, h, size flag, rate, rate};
  the three UHD GOP rows 118500 / 3840 / 2160 -> 1608, written in MOV UHD 24p live view): **the
  camera froze at once**, before any take. These rows are read continuously in MOV standby: the
  strongest candidate for the encoder's size. Next: write only the 24p row while in MOV FHD, then
  switch to UHD.
- **Test 6, only the UHD 24p GOP row** (0xC0BC1E6C -> 3840x1608) + p141's 1608 picture, written in
  MOV FHD standby (no freeze then): selecting UHD and going back to live view **froze the camera**.
  The bit-rate table does feed the MOV set-up; the rest of the pipeline keeps its own 3840x2160
  (buffers, scaler, the encoder's own settings) and the mismatch locks it up.

## Verdict (2026-12-02, first): parked -- reopened the same day (the user: "we're going to make it work")

The canvas sets the picture's area and rows (as in CinemaDNG); the encoder's frame size comes
from the bit-rate table plus copies and code elsewhere that must change together. A table edit
alone freezes the camera. Custom MOV sizes would need the whole MOV set-up traced and changed
consistently (likely code, not only tables) -- a project of its own, with a freeze risk at every
step. The CinemaDNG formats are unaffected.

## Reopened: 3840x1608 MOV works (2026-12-02, RAM only)

- **Why table edits froze.** 0xC0389EC0 fills the recording job from the movie settings (the object
  at [0xC3075194 + 0x5C], 0xC0021B20/B60: +0x00/+0x04 and +0x1C/+0x20 = w, h) and looks the bit-rate
  row up by them (0xC0388898; rows at 0xC0BC1C54, 9 words {w, h, flag, rate, rate, .., bit rate},
  13 ALL-I then 13 GOP): a row with the right width and another height **asserts** (0xC0011100,
  RecMgrBehavior_w71c1.cpp line 0x18B) -- the freeze. And at record start the camera **rewrites
  the settings' size from a source table**, so editing the settings alone is undone.
- Tools (tools/probe): `movsize.py` (the GOP UHD rows + the settings in one interrupts-off routine,
  optionally p141), `movsrc.py` (candidate source tables), `movwatch.py` (polls the settings, job,
  encoder, scaler and display blocks ~1 ms apart and logs every change until the link dies),
  `assertlog.py` (assert -> logged no-op; not needed in the end). A hardware watchpoint on the
  settings is not possible: writing DBGBCR/DBGWCR (ARMv7.1 debug, CP14) stalls the camera.
- **The source** is among 15 places holding 3840, 2160 (`movsrc.py` list: table A 0xC0B88B3C..6C,
  0xC2F0495C, 0xC0BF60C4, 0xC0737C68, 0xC073F990, 0xC073FFDC, 0xC07459A0/B8, 0xC0CBDFF0, 0xC0CBE004,
  0xC0D04CC4, 0xC2E4D96C): with their heights 1608 the record start sets the settings, encoder
  sizes and scalers to 1608 (watch log). Not narrowed down yet.
- **Recipe that records** (MOV UHD 24p GOP): the 15 sources + the four GOP UHD bit-rate rows + the
  live settings at 1608 together, **p141 left stock**. A001_253: H.264 High@5.1, 3840x1608, 24p,
  ~126 Mbit/s, decodes cleanly, the picture a clean trim of the UHD frame ("the image looks good").
- p141's picture must NOT be cut to 1608 too: the scaler before the encoder trims the 16:9 picture
  to the encoder's size itself, so a 1608 picture was trimmed twice and stretched ~1.34x
  (A001_250 / 251).
- Next: narrow the 15 sources to the real one; the live view while recording (3840x1608 drawn 16:9);
  then the RES-Custom side (a MOV row: the source, the bit-rate rows, the settings guard, the
  re-select at boot), and sizes wider than 3840 (buffers at 0xC2F31298.. are 3840x2160).

## The source, narrowed down (2026-12-02, camera, RAM)

Halving the 15 places (each test: the GOP UHD bit-rate rows + the live settings at 1608 and a
subset at 1608; a wrong subset freezes at record start -- the settings come back 2160):
- **Recording:** the source is **0xC073F990**, the UHD entry of the `MenuItemMovieRecSize`
  conversion table (right after its name string: {2, 1920, 1080}, {3, 3840, 2160}) -- the record
  start converts the resolution setting (3 = UHD) to the frame size through it.
- **Playback** froze with only that one changed; it also needs **0xC2F0495C**, the playback size
  table of XC_MoviePlay.c ({w, h, 6/3, 1, 0}: 3840x2160, 1920x1080, 1280x720, 640x480) -- alone it
  plays with heavy artifacts -- and **0xC0BF60C4**, the HDMI / output size list ("HdmiRec",
  "HdmiRaw", 4096x2160, 3840x2160, 1280x720; FHD / UHD / DCI4K) -- with both, clean.
- **Table A (0xC0B88B3C) is not needed.**

**Minimal recipe** (MOV UHD 24p GOP -> 3840x1608): 0xC073F990, 0xC2F0495C, 0xC0BF60C4 heights; the
four GOP UHD bit-rate rows and the live settings together (one interrupts-off routine); p141 stock.
Records and plays back cleanly on the camera.

Notes: the settings' second pair (+0x1C/+0x20) is 9520x6328 on some boots (not the movie size;
movsize.py leaves it then). 1608 is not a multiple of 16 (coded 1616, cropped); 1600 (2.40:1)
would be the safer height. HDMI output with the changed list: not checked.
Next: the live view while recording (3840x1608 drawn 16:9); RES-Custom: a MOV row that applies the
five at selection (and a guard so the camera never sees a half-changed set).

## Encoder speed (2026-12-02, camera, RAM, movretarget.py)

The 249 Mpx/s ceiling assumed earlier (UHD tops out at 29.97 in stock MOV) is wrong. MOV FHD
59.94 GOP retargeted to 3840x2160 (`movretarget.py set 3840 2160`: its bit-rate row 0xC0BC1F00
{rate 8, 68500}, the live settings, and the FHD conversion entry 0xC073F980) recorded
**A001_262**: 3840x2160 H.264 High@5.1, 60000/1001, 570 frames in 9.51 s, no timestamp gaps, no
decode errors, 570 distinct frames (no repeats), ~69.6 Mbit/s (the FHD row's bit rate). That is
~497 Mpx/s sustained. The picture is the FHD pipeline's frame scaled up (soft), as expected, and the
FHD mode's frame buffers took 4K frames without a freeze.
(What this measured: the encoder only. The sensor read was FHD 59.94's own (2x2-binned 4784x1700, a
59.94 mode); the 4K frames were its picture scaled up. The 3:2 full-height read -- modes 3 / 98,
4784x3190 -- tops out at 38.43 fps, so a real 3840x2560 from the whole sensor stays at <= ~38
fps whatever the encoder can do; 29.97 is fine.)
Left as limits for OG4K MOV: the frame buffers (descriptors at 0xC2F31298 are 3840x2160; larger is
untested) and H.264 level 5.1 (36,864 macroblocks per frame: 3840x2560 = 38,400 does not fit,
3744x2496 = 36,504 does).

## Shelved / requirements (2026-12-02)

- Level 6.0 / 3840x2560 test shelved (the user). Untested: whether the encoder takes frames above
  level 5.1's 36,864 macroblocks, and whether the 3840x2160 buffers hold a larger frame.
- Playback of custom-size clips needs the playback size table (0xC2F0495C) and the HDMI / output
  list (0xC0BF60C4) to know the size -- RAM-only, so after a reboot the 3840x1608 clips do not play.
  The build must ADD an entry for the custom size at boot (not overwrite the 3840x2160 one, which
  would break stock UHD playback), whenever a custom MOV size can exist on the card.

## 3840x2560 (level 6 sizes) test (2026-12-02, camera, RAM) -- un-shelved the same day

MOV UHD 24p GOP; movsrc.py set 2560 on 0xC073F990 / 0xC2F0495C / 0xC0BF60C4, then
`movsize.py set 3840 2560 --keep-canvas` (p141 stock 3840x2160). **A001_263**: recorded without a
freeze -- 3840x2560 coded, 24p, 264 frames / 11.0 s, ~119 Mbit/s (the row's 118500), every frame
distinct, even timestamps. The encoder takes 38,400 macroblocks a frame. But:
- **The header still says level 5.1** (level_idc 51) -- the stream is out of spec. OpenH264 (the only
  H.264 decoder in Fedora's ffmpeg / GStreamer here) refuses every frame ("total count of mb exceeds
  the level limits"); libavcodec's own decoder (PyAV 19) decodes all 264 with no error.
- **The camera does not play it back** (with the playback and HDMI tables at 2560).
- **The picture is 2160 good lines + 400 lines of the top of a picture again** (frame 100): the
  encoder read 2560 lines out of a 2160-line buffer -- past its end into the next one. The scaler
  did NOT stretch 2160 to 2560. So the frame buffers (0xC2F31298, 3840x2160) must grow before a
  taller picture can be written into them, or the next buffer is overwritten.

## Level 6.0 in the header (2026-12-02, camera, RAM, levelpatch.py)

The SPS reaches the file only in the moov's avcC box (none in the mdat). Its writer 0xC071D828
copies the encoder's SPS/PPS (stream info + 0x28) to its stack (0xC071D890: blx memcpy) and takes
the avcC's profile / compat / level and the SPS bytes from that copy -- one byte (+7) sets the level
everywhere. levelpatch.py sends that blx to a stub: memcpy, then level_idc 51 -> 60 when the live
settings' frame has more than 36,864 macroblocks. **A001_264** (3840x2560, 24p, 240 frames): avcC
`01 64 00 3c`, SPS `67 64 00 3c ...`; ffprobe: High, level 60; libavcodec decodes all 240, distinct,
no error. OpenH264 still refuses it -- now because it has no level 6.0 at all ("ParseSps():
level_idx (60)"; it stops at 5.2), not the frame size. Stock sizes keep 5.1 (the stub's check).

## Toward a real 3840x2560 picture (2026-12-02, camera, RAM)

Card note: from ~18:00 the host read a stale mount (the file manager held the old one), so A001_265..270
looked missing; they were on the card all along.
- **A001_265** (all four 4K pool entries at 0xC2F31298 -> 2560 + p141 at 2560): garbage, 72 frames.
  Growing the live-view pools at run time breaks them; the table is boot-wired (paths 0xC043A9xx).
- **A001_266** (p141 at 2560 on the 16:9 readout, mode 160): white. The 16:9 read has no lines to give.
- **A001_267/268/269/270** (MOV UHD 29.97, tools/probe/mov32.py: picker entry 0xC0CBE804 -> sensor
  mode 3, the 2x2-binned 4784x3190 full-height twin of mode 155 with the same timing; p101 read
  3190, buffer 3856x2570, picture 3840x2560): a REAL picture, 29.97, level 6.0, no decode errors --
  but squeezed into ~1990 lines, a pink band to 2160, then the top repeated to 2560.
- The settings' second pair (+0x1C/+0x20) is the scaler's input size; the record start resets it to
  2160 from one of 17 more {3840, 2160} places in the image (movsrc.py set 2560 on all 17 kept it at
  2560: scaler 2560 -> 2560) -- the picture did not change (A001_269).
- The encoder job (0xC38D5E20) still says 8,294,400 bytes a frame x 6 (= 3840x2160): not from pool
  entry +0x2C, not from settings copy3 (0xC39F7274, the one copy a rate change leaves at 2160).
  (Entry +0x134 was wrongly listed here as not the source: in its take the link died before the job
  filled in. It IS the source -- "The encoder's frame size, found" below.) The recording job's set-up
  (0xC0389EC0) does not compute it either. Next: a RAM search for stored 8294400 / 2160 around the
  encoder's set-up, at record start.
- Also not the source (the two takes after A001_270; clips not read back, the user saw the same squeeze and pink band): the pipeline object's own pool copy
  (0xC375F45C {3840, 2160, fmt 0, 4, 16588800} -> 2560 / 19660800), settings copy4 (0xC3A36258),
  and four small run-time records (0xC31F614C, 0xC31F6E5C, 0xC35AA128, 0xC3B0CB54). A RAM search
  (0xC2D00000..0xC4000000) after the set-up leaves 99 {3840, 2160} pairs: the two pool tables, a
  ring of ~28 allocator blocks at 0xC3828FA8.. (image descriptors, stride 0x140) and stack copies.
  The encoder's input-frame record (0xC375E220 {0x51501000, 3840, 2160}) is written at record start.
- USB: the shell dies ~4 s into every take with a picture taller than 2160 (the camera keeps
  running); after it the daemon needs a restart (LIBUSB_ERROR_NO_DEVICE).
- Next: a record-start RAM dump (0xC3000000..0xC4000000) with and without the set-up, diffed for
  words written as 2160 / 8294400 at record start, then the code writing them.

## The encoder's frame size, found (2026-12-04, static + the 2026-12-02 watch logs)

- The recording job is the object at **0xC358E954** (getter 0xC0389E28; my "recjob 0xC358E940" dumps
  are it from -0x14). 0xC0389EC0 fills +0x00/+0x04 (w, h) from the settings; **0xC038A178** fills
  +0x44/+0x48 (recording region, size), +0x4C/+0x50/+0x54 (0x50800480, 0x5B800B80, frame base
  0x51501000) and **+0x58 frame count / +0x5C frame bytes** (0xC358E9AC / 0xC358E9B0: 6 / 8294400).
- Those two come from **0xC04369D8** (via 0xC0436AF0): the buffer manager (0xC04398B0(3) -> vtables)
  returns a pointer to a **pool entry** {w, h, x, y, w, h, fmt, count, bytes, 1, bank}, which
  0xC0436750 copies into the frame planner **0xC375E208** (+0x18 base, +0x1C.. the entry: this is
  the "encoder input-frame record 0xC375E220"), and the job takes count / bytes from the copy.
- The entry is **0xC2F31298 + 0x134** (3840x2160, fmt 1, 6 frames, 8294400, bank 1) in UHD -- the
  only RAM match, byte-for-byte; FHD uses +0x18C (1920x1080, 2088960) the same way.
- The watch logs agree: in every take the planner's copy came up 3840x2160 except the +0x134 take
  (watch_fb134.log, 100.054 s: 3840x2560) -- whose link died 3.4 s later, before the job filled in,
  so "not the source" was never measured. That take's clip (the user saw the live view squeezed
  with the pink line, as always, plus artifact flashes) was not read back.
- Region 8 (0x51501000, 64 MB) holds 6 x 9830400. The artifact flashes: +0x134 is also the pool
  the live view's 4K -> FHD / 720 downscale paths were wired to at boot (0xC043A9xx), whose
  buffers were carved at 8294400.
- **A001_272** (that +0x134 take, read back 2026-12-04): 3840x2560, 29.97, 210 frames, all distinct,
  no decode errors. The repeated top is GONE and the picture runs to ~line 2360 (pink below, was
  ~1990 -> 2160); the top third is striped / interleaved garbage (the live view's buffers sharing
  the grown entry). Right lever, wrong place to pull it.
- **framepatch.py** (the copies patched, the table stock; H from the live settings): the job came
  up 6 x 9,830,400 and both encoder jobs 3840x2560 / 9830400 -- but ~1 ms later the planner's slot
  went back to 3840x2160 / 8294400, the recording stopped itself after ~2 s with no clip and no
  message, the live view flashed artifacts, then the camera froze (battery pull).
  Next: the stub now logs every call (caller, entry, height before / after) and takes H from its
  own word, not the settings; movwatch streams the log -- to find what rewrote the slot.
- **The second writer:** 0xC0437200 refreshes the planner's four slots from the manager with its
  own inline 11-word copy (0xC0437234..64, no call) -- at record start, after the patched copy.
  framepatch.py now also sends its last store (0xC0437264 `stm r2, {r0, r1}`) to the stub.
  **A001_275** (6 x 2560): the planner stays 2560; 40 s, 1200 frames, distinct, no gaps, level 6.0,
  the repeated top gone -- but the top ~880 lines striped and the live view flashing.
- **The 64 MB region overflowed:** the planner lays its slots out back to back from 0x51501000
  (0xC0436FB0): stock 6 x 8294400 then the 1920x1080 x4 pool, ending 0x55447000, inside region 8
  (to 0x555005C0); 6 x 9830400 pushes that pool 9.2 MB later, 8.4 MB past the region's end.
  `framepatch.py install 2560 5` (5 frames: 49,152,000 < stock 49,766,400; slot 1 at 0x543E1000,
  ends 0x553B1000): **A001_276 / 277** -- 240 and 840 frames, 3840x2560, all distinct, no gaps, no
  errors, **no stripes, no repeated top**: a clean picture to ~line 2360. Left: the pink band below
  ~2360 (and in the stock-buffer takes below ~1990 of 2160: the same 92 % -- a vertical scale, not
  a buffer); the live view squeezed with a pink line while recording (the user); the clip counter
  uneven.
- **Geometry is right** (A001_278 + still SDIM0693, same tripod position, a round disc): the disc's
  horizontal / vertical chord ratio is 1.024 in the clip, 1.019 in the still -- no squeeze (0.5 %,
  within the measurement). The clip is the full 3:2 picture. The resizer's register list in RAM
  (0xC53E0E80..: {reg, value}) programs 4784x3190 in -> 3856x2568 out, ratio 1269/1024 both ways.
- **The "pink band" is colour only:** below row ~2360 the luma carries the scene's normal detail;
  U / V jump by about +30 / +20 (A001_277 frame 100). A chroma stage, not the picture's height.
  A 4784x2700 -> 4784x2688 stage list (the 16:9 read) is still programmed next to it.
  Correction: those {reg, value} lists (0xC53E0000..0xC53F8000) are per-sensor-mode descriptions
  built at boot ("1:N" = mode N: 98, 155, 188...), not the live state -- the 3:2 set-up changes 5
  words in that 2 MB. The chroma shift starts at row 2360 / 2364 (A001_278 / 277), fading in over
  ~10 rows.
- **Buffer test** (p101 +0x10/+0xE0 2570 -> 2770, picture 2560, read 3190): **A001_279** solid
  white (Y 255, UV 128) to row ~2300, black below; white live view; no freeze. disp0 followed the
  buffer (2756 rows, offset -98). The buffer height must match the resize (3190 / 1.239 = 2574):
  this cannot move the band on its own -- inconclusive, reverted.
- **Not the sensor, not the encoder:** RES-Custom OG4K (CinemaDNG, the same 4784x3190 mode-98 read)
  was clean edge to edge, and the band is equally strong in I and P frames (A001_278 / 280, frames
  0..39) -- it is in the picture the encoder is handed. The non-recording live view (1620x911 YUYV at
  0x49801000, read over USB) has no band; the recording live view has it (the user).
- **Mode 3's sensor-table record** (0xC0B93B04: out 0x0, fields 8,7 / word 23 = 36) given mode 98's
  values (4768x3168, 8,10, 16) before the rate switch: **A001_280** unchanged (band from row ~2360).
  Mode 3's window record (0xC0BB37C0..: 4784x3190, 1,125,210,2,15) already equals mode 98's.
- **The band's colour** (A001_280, the same surfaces just above / below): grey (188,186,172) ->
  (246,161,251), beige (126,103,83) -> (191,101,187); clipped white stays white; green roughly kept,
  red and blue lifted to about the same level -- a magenta offset, not a vignette.
- **The raw frames are sized right:** the recording keeps 8 raw frames (descriptors 0xC358A440 +
  0x660 i: w/h at +0x30, buffer +0x78, bytes +0x7C): 3856x2570 x 1.25 B (10-bit) = 0xBD0480 each,
  back to back without overlap (0x59215400.., 0x80000400..; stock 3856x2170 = 0x9F9940). Both
  resizes happen before them.
- **Reading a smaller window moves the band** (p101 +0xF4/+0xF8 4416x2940, +0x60/+0xD0 1173 = 1.145
  on both axes; the disc stays round): **A001_281..283** band from row 2158 (84 %), every frame of all
  three takes. So it is not a fixed sensor row: read 3190 -> raster 2365 (and 1995 of 2170 with the
  1.47 squeeze), read 2940 -> raster 2163. The user: colours during the recording look a bit
  different from the preview, as a whole.
- rawgrab.py (dumps two of the raw frames while a take records; full 3190 read, the band showed in
  the live view): ring buffers 0 and 1 (0x59215400, 0x59DE5C00) read ~10 s into the take hold only
  fill (0x00 / 0xFF, 33 and 253 distinct byte values) -- no picture. The first two slots are not
  where the recording's frames go (or not at that moment); the USB link died before slots 2..7 could
  be sampled. Front end vs back end still open.
  Second take (rawgrab.py v2, windows opened beforehand over the known addresses): the descriptors
  are 0 in live view and filled at record start (the same 8 addresses); ~6 s in, **all eight slots
  are one fill value** (64 KiB from the middle of each). So this ring is allocated for the movie but
  the recording's frames do not pass through it -- correction to "the raw frames are sized right /
  both resizes happen before them" above: those are not the picture's raw frames. (Descriptor reads
  over USB take ~0.7 s each while a 3:2 take records.)
- **Lead: the image path's slot 0 never takes the recording profile in 3:2 takes** (static, the
  dumps). The path slots (0x1B0 B each from 0xC31DD978; ISSUES.md's "canvas copy" 0xC31DD8C8: +0xF4
  / +0xF8 = slot +0x44 / +0x48 read size, +0x1C ratio, +0x4C / +0x50 binning) are set up once by
  0xC01CDEB0 (one caller, the init 0xC012D6A6) and refreshed at record start. In **every** recording
  dump of 26 -- stock MOV UHD 24p (read 9568x5382, raster 3856x2170, ratio 2539, buffer sizes at
  0xC31DDAC0 = 0x9F9930 / 0x7F8008 / 0x5C02B0, and six image-buffer records 0xC375E9C0 + 0x178 i ->
  3840x2160 fmt 3 0x9F9930), MOV FHD, UHDC, U48K, W48K, the crop step -- slot 0 holds the recorded
  format's profile; in both 3:2 recordings (span_geo, span_rec, 0.5 s in) it still holds live
  view's (read 3184x1276, binning 3 / 5, 1928x1081, ratio 1692, sizes 0x27EAEC / 0x1B1808, the
  records 1620x911), word for word the idle dump. Missing reference: a stock UHD 29.97 (p101,
  binned) recording -- movwatch.py now watches slot 0, the sizes and one record.
  **Ruled out (camera, movwatch.py, same boot):** stock UHD 29.97 switches slot 0 0.15 s after the
  recording flag (read 4784x2700, binning 2 / 2, raster 3856x2170, ratio 1269 / 1269 -- the
  vertical one computed, the canvas holds 1023 -- sizes 0x9F9930 / 0x7F8008 / 0x5C02B0, the record
  3840x2160); the 3:2 take switches it **0.64 s** after the flag, consistently: read 4784x3190,
  raster 3856x2570, 1269 / 1269, sizes 12,387,440 / 9,891,848 / 7,102,000 (stock + exactly 400
  rows each), the record 3840x2560. The 0.5 s span dumps were simply taken before the later switch.
- **Not the sensor mode, not the read height** (camera, RAM): mode 3's register record +0x40 30 ->
  10 (mode 98's; the only word their 0x460-B records differ in): **A001_288** band from 2362. The
  picker entry on mode 98 itself: **A001_289** (570 frames, fine) band from 2362. p101 read 4784x2940
  (full width, picture visibly stretched): **A001_290** band from 2358-2364 -- the same picture row.
  (The timing table 0xC0B90FF8 +0xC / +0x10: first line 20 / end 3210 for modes 3, 98, 143; 264 /
  2964 for mode 155 -- a near-coincidence with the band's sensor line, ruled out by these takes.)
- **It is the lens colour shading** (2026-12-04): lens corrections off in the menu: **A001_291** band
  (U 116 -> 151, V 150 -> 188 at row 2364); **no lens: A001_292** no colour step anywhere (largest
  0.3, an even lit field). The colour shading cannot be switched off for L-mount lenses (the user).
  The band's colour is an offset strongest in the shadows (dark cork R x1.7 B x2.8, grey x1.3 / x1.4,
  clipped white unchanged).
- **The colour shading, traced (static, 2026-12-09):** the gains are 2 planes x 32 x 32 u16, 512 =
  1.0 (fp: ctx+0x190, HDR_PRODUCERS.md 2.3 / 2.5; in CinemaDNG they become a GainMap over the whole
  active area, which is why OG4K's DNGs were clean). Found in the RAM dumps by shape at 0xC489F800
  (twin 0xC48A1800): smooth, symmetric top / bottom, plane 0 512 -> ~580 at the corners, plane 1 512
  -> ~480 -- row 31 is normal, so the table is not the band; the hardware's placement of the grid is.
  ISP blocks (register map 0xC01993xx; dump 0xC0156AF0): SHADING1 0x30113500 x 53 (2-D), SHADING2
  0x30113700 x 3 + R / GR / GB / B 0x3011370C.. x 15 each, 24 u16 per plane packed in pairs by
  0xC0101716.. (a 1-D curve: radial peripheral illumination -- cannot make a horizontal band).
  Register shadows at 0x3021xxxx + instance offset (0xC07D1AA4: 0, 0x30000): SHADING1 +0x7B8,
  SHADING2 +0x88C. SHADING1: reset by 0xC0115358 (zeros, 0x08FC0000 at +0x10 / +0x50 / +0x90),
  enable +0 bit 0 and mode +4 bits 0-1 (0xC0196xxx); its geometry goes through the generic block
  path (not traced). Check: tools/probe/shadwatch.py reads the registers, both shadows and the
  table's first row through a take (stock UHD, 3:2 JPEG, 3:2 MOV) -- the grid's vertical extent is
  the field that differs.
- **Found and fixed: the colour shading's centre** (camera, 2026-12-09). shadwatch.py: the register
  shadows hold the values (the registers themselves read 0 outside the moment of the switch).
  SHADING2's shadow (0x3021088C): +8 = 32, and each colour plane's first word = the shading centre
  (x, y) in 2-pixel units, 13 bits each -- live view 0x010F01E1 (481, 271), stock UHD recording
  0x021F03C4 (964, 543), **the 3:2 recording 0x134503C4: y 0x1345 = -3259** (13-bit), the centre
  ~6500 rows above the picture; the band is where the distance from it overflows (an arc of a huge
  circle: lower in the middle, 2364 vs 2356 at the sides). Writing the shadow (shadfix.py) does not
  hold: the firmware rewrites it within 0.25 s. The word comes from 0xC011CC88 (y = ([obj+0x14] +
  ((optical y 3168 - sensor h 6338 / 2) << 8) / scale) / 2, the globals at 0xC31D5950 / 0xC2F1BBF0
  sane), via the wrapper 0xC011C498(obj) (+ 0xC011C4B0, 0xC011D0E0), whose only caller is `blx` at
  0xC02BE0C0 (ARM, in 0xC02BE0A8). tools/probe/shadobj.py hooks that `blx` (log ring, emulated in
  unicorn): live view obj 0xC3AB8058 {1928, 1082, 0, 96, 963, 542, ..} (+0 / +4 frame, +0x10 /
  +0x14 centre); the 3:2 recording obj {3856, 2570, 2, 2, 1928, **0xFF98A68A** ..}: width, height,
  centre x right, centre y garbage (-6,773,110), rewritten on every call. With the fix on (centre y
  outside 0..height -> height / 2 = 1285; stock / live view pass untouched; `shadobj.py install 1`):
  **A001_297** -- 210 frames, 3840x2560, **no band**: the largest chroma step in a frame 0.3 (15..35
  with the band), U / V equal above and below row 2360; no pink line in the recording live view (the
  user). Who computes the bad +0x14 is not traced; the hook repairs it at the one place it is used.
  For RES-Custom: the same repair at 0xC02BE0C0 (or in the code that fills obj+0x14).

Probes (RAM only): mov32.py (picker entry -> mode 3, p101 3:2), fbuf.py (pool entries, `set H [offs]`),
movsrc.py on the 3 size tables + the 17 other {3840, 2160} image pairs, movsize.py --keep-canvas,
levelpatch.py; set the frame rate away and back after them so the picker re-reads its entry.
framepatch.py `install 2560 5` (before the rate change) for the encoder's tall frames; copy3 / copy4
to 2560 after it; movwatch.py streams the planner, the job and the patch's call log; recdump.py
`span` / `spannow` dumps 0xC3000000..0xC4000000 at / before record start. shadobj.py `install 1`
repairs the colour-shading centre (the pink band); shadwatch.py logs the shading register shadows;
rawgrab.py samples the raw ring (unused by the recording). Settings copy 4 is heap: it
moved 0x40 down once after a rate switch -- check a copy starts with 3840 before writing its height.

## The live views (2026-12-09, static; camera test pending)
RES-Custom's 3:2 formats get 3:2 views from three things (open-gate/build/res-custom-v4): the two
aspect sites (fp 0xC0306EA0 / 0xC0306EEC -> fp L 0xC030AF38 / 0xC030AF84, stock `mov r0, #3`)
returning 2; video live view p51 and the half-press / focus profiles taking photo mode's heights
(fpl_formats.LV32, six groups); and ogc_out swapping live view's output descriptors 1620x911 ->
1620x1080 and 320x180 -> 320x213. RAM equivalents: tools/probe/lv32.py `set` (1 and 2; every mode
while set) and framepatch.py's new LV word (`install 2560 5 1` or `lv 1`: the same copies pass its
stub; unicorn: 4K / live view / thumbnail / other entries as intended). To check: live view, the
half-press focus view and the recording view all 3:2 and unstretched; the clip unchanged.
**On the camera (2026-12-09, same boot as the colour-shading fix):** the card's RES-Custom core had
hooked both aspect sites (`b aspect`, 0xEA108318 / 0xEA108307; it answers 2 only for its own rows):
lv32.py now keeps whatever is there for undo and puts `mov r0, #2`. With the 3:2 recipe +
`framepatch.py install 2560 5 1` + `lv32.py set` + `shadobj.py install 1`, after the rate switch:
the planner's live-view slot 1620x1080 (framepatch log: 911 -> 1080, 180 -> 213), disp0 1620x1080
with the whole 1919x1266 box. **Live view, the half-press focus view and the recording view are 3:2
and fine** (the user). **A001_298**: 3840x2560 High@6.0, 600 frames / 20 s, all distinct, no gaps,
no errors, no band (largest chroma step 0.74).

## In-camera playback (2026-12-09, camera + static)
- A 3840x2560 clip's thumbnail shows (single-frame decode sizes itself from the clip: 0xC0712532);
  pressing play hangs the UI every time (no message). `tkos tsklist`: every MP_* task (MP_main /
  dec / resiz / disp / read / index) dormant, PlyMgr waiting on a flag -- the player never starts and
  the UI waits for it forever (in one boot the PLAY log showed it: ePLAY_ERR from the start step).
- The playback size table (XC_MoviePlay, RAM 0xC2F0495C, 4 x {w, h, count, flag, flag2}: 3840x2160
  6/1/0, 1920x1080 6/1/0, 1280x720 3/1/0, 640x480 3/1/?) is read by three lookups (0xC0713E20 +0xC,
  0xC0713E68 +0x10, 0xC0713EB0 +8; defaults 0 / 1 / 3). Overwriting its 3840x2160 entry breaks stock
  UHD playback (A001_286 froze) -- the 640x480 entry (and the output list's 4096x2160,
  0xC0BF60BC) take 3840x2560 instead.
- The decoder setup 0xC070F678(cfg, mode): frame bytes 0xC071C888(w, h, flag) = ceil(w/16) ceil(h/16)
  x 512 (x 256 with the table's flag) must fit cfg+0x14; frames needed = 3 (the level table
  0xC2F04CC8, level 4) x 2 (flag) + the table's count must fit cfg+0x10. decprobe.py (log at the
  `blx 0xC070BDB8`, 0xC06B13E4): stock UHD cfg {.., frames from 0x50801000, next region 0x57501000,
  12, 0x7E9000, .., 3840, 2160}; for A001_298 the player itself gives 10 x 0x960000 (the same ~98 MB)
  -- 6 + 6 = 12 > 10: refused. Fix to test: the 3840x2560 entry's count 4 (6 + 4 = 10).
- **It plays** (camera, 2026-12-09): table entry {3840, 2560, **4**, 1, 0} in place of 640x480 and
  the output list's 4096x2160 -> 3840x2560 (stock 3840x2160 entries kept: A001_286 still plays).
  6 + 4 = 10 = the player's own allocation (10 x 0x960000; it sizes the frames from the table).
- **But parts of the picture stick for 0.5-1 s** (the user: all over the picture, brightness /
  colour / detail right, "as if the decoder didn't have enough time to move the mosaics in place";
  pausing shows a clean frame -- probably re-decoded by the single-frame path). The clip: P only,
  1 reference, an I frame every 30 (1 s). The file's audio is clean; in the camera it breaks up or
  stops at ~18 s.
  Tried: the decoder's per-row work buffers to 160 rows (decbuf.py: +0x74 / +0xDC / +0x6C) -- no
  change; 11 frames + count 5 (decprobe.py) -- "maybe slightly fewer", froze at the end; the
  reference reservation 3 x 2 -> 2 x 2 (`adds r2, #2` -> #1 at 0xC070F804) + count 6 -- still
  sticking; the non-compact mode (flag 0, count 3) -- the player gave up (froze); map 5 region 4 +4
  MB -- no effect (the player's frame area is fixed: 0x50801000..0x57501000); **a 23.976 fps copy**
  (A001_299: only the timescales and SIGMA's rate rational changed, ~236 Mpx/s, below stock UHD's
  249) -- still sticking. Reading memory over USB during playback (~20 MB/s) makes it visibly worse.
  Reading: decode that does not finish (a time budget / clock per frame, not the frame rate). Where
  the playback frames live is not settled (0x50801000 / 0x75F01000 stayed constant while playing).
  Next: the codec driver's decode-completion wait / clock (0xC0723508 -> 0xC0706BA8 -> 0xC0707FA8).

## OG4K in MOV: the RES-Custom design (2026-12-09, static study; the user: name "OG4K", 23.98 / 24 / 25 / 29.97)
From a study of open-gate/build/res-custom-v4 (cited lines there) against the RAM recipe:
- **Menu:** there is one resolution CSV (B2_5_4); every row is appended to it (rcd.py:398, ogc.c
  ui_rows) and maps back to stock value 3 -- the OG4K CinemaDNG row is already in the list the camera
  shows in MOV (recording stock UHD there). So OG4K becomes MOV-capable: no menu change, stock UHD
  untouched. (Shown / greyed in MOV today: to check on the camera.)
- **Going live in MOV:** today `refresh` goes live only with FMTLATCH 0 (ogc.c:656) and `ogc_restore`
  refuses MOV (ogc.c:1414). fp L only: a row flag RFLAG_MOV (header bit 3, already accepted by
  rcd_check / rcd.py) and FLAG = 2 in MOV, so the CinemaDNG-only consumers that test `== 1` (the gs
  raw-movie shim, m12_header_entry) stay off; audit the other truthy FLAG uses; ogc_fps probably on.
- **Picker:** MOV's key builder 0xC043BB78 (request in r4): EIS -> +0x38 (bl 0xC043BC2C), DCI -> +0x40
  (0xC043BC70), else `bl 0xC043CF88` (+0x30) at **0xC043BC98** -- a new pick hook (mov r3, r4; a MOV
  table code) handing out type-3 entries {3, vpid, vmode, key}; the name hook already puts "OG4K"
  into the key. Stock MOV UHD: 29.97 p101/155, 25 p121/159, 24 p141/160, 23.98 p161/161 (p121/141/161
  read unbinned) -- every rate's virtual profile based on p101 (binned 4784, resize 1269), canvas as
  mov32.py. Virtual profile ids from the MOV class (p101..989; 67 empty slots, untested) -- and
  ogc_canvas must not write the DNG bit-depth fields (+0x80/+0x84/+0x30) on them. Virtual modes:
  OG4K's (donor 98, retimed) -- gated by id range only; untested in MOV at 23.98 / 24 / 25.
- **Size / bit-rate tables:** all {3840, 2160} places are static data (0xC073F990, the GOP rows
  0xC0BC1E28.., the playback / output tables, ...) and must differ only while the row is live: a new
  live-write list (save stock, write on going live, restore on leaving -- vrate_follow, ogc.c:416, is
  the pattern), applied in `transact`. Settings copies on the heap: a run-time fix (or found
  unnecessary). Which of the 17 "other" pairs matter: to establish.
- **Hooks:** level 6.0 (Thumb `blx memcpy` 0xC071D890), encoder frame copies (5 bl + the stm at
  0xC0437264, or one hook on 0xC0436750's entry + 0xC0437264), the colour-shading centre (ARM blx at
  0xC02BE0C0, needs an explicit replay). fp L: 58 / 64 hook slots used -- the table grows (S
  0x500..0x5FF free); 26 / 32 functions; shims 0x1434 / 0x1800.
- **Playback:** boot claims + writes (as CLK0): the 640x480 entry -> {3840, 2560, 4, 1, 0}, the output
  list's 4096x2160 -> 3840x2560 (HDMI DCI output to check).
- **3:2 views:** the row's aspect 2, LV32 groups and ogc_out -- as CinemaDNG OG4K (to check in MOV).
- **Tests:** extend test_fpl_rescustom.py (FLAG 0/1/2, MOV restore, type-3 pick, live writes restored,
  boot claims, the stubs in unicorn with mutations); fp suites prove the fp core unchanged (7b575c72).
Order: camera checks that shape the code first (the 17 pairs, the heap copies, OG4K's menu state in
MOV), then core: MOV-live + picker + live writes (29.97, stock mode 3 or donor 98), then hooks, then
the other rates.
**Camera check (2026-12-11): the minimal live-write set is enough.** OG4K is already in the MOV
resolution list (the user). mov32 + movsrc on the three main pairs only (0xC073F990, 0xC2F0495C,
0xC0BF60C4) + movsize --keep-canvas + levelpatch + framepatch 2560 5 1 + lv32 + shadobj 1; the 17
other pairs stock and settings copies 3 / 4 NOT fixed (they stayed 3840x2160; the settings block and
copies 1 / 2 / 5 hold 3840x2560 in the first pair and 3840x2160 in the second): **A001_300** --
3840x2560 High@6.0, 540 frames, all distinct, no gaps / errors, no band (largest chroma step 0.82),
picture right, no pink line in the recording view. So the core's live writes are those three pairs
plus the GOP bit-rate rows and the live settings (movsize); the 17 pairs and the heap copies stay.
**Tap-to-focus while recording squashes the view** (the user, 2026-12-11, RAM recipe A001_300 set-up):
tapping the screen to choose a focus area mid-take turns the recording view into the whole 3:2
picture squeezed into 16:9 (not cropped). pidring: no profile change at the tap (p51 / p1551 / p1586
before, p101 for the take) -- so not a canvas profile. Likely the display rebuilding from the main
output descriptor, which only the core's ogc_out (fp L 0xC04380B0) makes 3:2 -- not live in the RAM
test. To check on the OG4K MOV card (tap during a take); if it still squashes, watch disp0 / the
planner at the tap.
On card r35 (2026-12-16; ogc_out now stays out in MOV, it made no difference on r34 either) the tap still
gives the squashed 16:9 view, which goes back to 3:2 by itself when the focus-area selection ends; the
core's state stays right throughout (FLAG 2, ASPECT 2, PICKOK 1, MOV_MISS 0). Ruled out: (1) the aspect ->
ratio converter 0xC02DF048 (probe on its second word 0xC02DF04C): all 362 calls around the tap asked for
2 (3:2), from the focus-frame code 0xC030AE3C / 0xC030AE4C; (2) disp0 / the scalers / the planner: only
rotating buffer pointers change at the tap; (3) the movie settings' second size pair (+0x1C/+0x20, still
3840x2160 in r35 -- the firmware writes it back at every stop): set to 2560 in RAM before the take -- but the
firmware writes it back to 2160 at record start too (pairwatch: 6.3 s, at the start); set again mid-take:
the tap still squashed; and a RAM stub at the record start's rectangle build (0xC06A2734 `add r1, r5,
#0x1c` -> bl stub: the pair 2160 -> 2560 just before the two `bl 0xC02DEDC8` that read it): the tap still
squashed (and the pair read 2160 again afterwards, so the firmware also writes it after that point). Seen: the display-rect functions 0xC02F8440 / 0xC02DEDC8 -- record start adds callers
0xC06A2740 / 0xC06A275C (r1 = settings + 0x1C), 0xC02FC7C8, 0xC030AF50; the tap path's caller is
0xC030AFCC (r1 0xC39FBD80, a ratio object built at 0xC02F8668). Lead, untested: during a take the live
view's buffer is the recording path's 1920x1080 slot (planner +0x48), holding the whole 3:2 picture
squeezed; the normal view stretches it back by the aspect, and the focus-area view seems to draw the same
buffer into a 16:9 rectangle.
**Solved (2026-12-16).** The lead checked out: the take's preview slot (planner +0x48, 1920x1080 fmt 0 x4,
4,177,920 B) read back by CPU reads mid-take matches the clip's *whole* 3:2 frame squeezed to 1920x1080
(correlation 0.98; a 16:9 centre crop 0.85). framepatch.py with one more rule -- that copy (fmt 0, count 4,
bank 0) gets 1620 columns, as live view's 1620x1080 -- on top of r35 (the core's frame hooks parked): the
normal view stays 3:2, the tap view stays 3:2, no artifacts. In the core as card r36 (RESCUSTOM_PORT.md).

## MOV wider than 3840 (2026-12-16, camera, RAM)

The pipeline is chosen by the movie size's token: the resolution-name function 0xC0437D60 compares the
sizes with the pairs at 0xC0BF60BC {4096x2160 "DCI4K", 3840x2160 "UHD", 1280x720 "HD"}, anything else
is "FHD" -> the FHD key / entry (0xC0CBE874 {3, p286, mode 170}) / profile / pool (RES-Custom's boot
write turns the DCI pair into 3840x2560, so 4096x2160 fell to FHD). With the UHD pair set to the new
size (fullwidth.py), movretarget.py for the encoder / settings / bit-rate row and framepatch.py's pool
rule with a width (`install H N 0 W`):
- **A001_344** 4096x2160 from p101's stock canvas: real picture, 29.97, no errors; the picture fills
  3840 columns (the canvas' raster / picture), the last 256 a repeated slice.
- **4784x3184** on mode 3, p101 at 1:1, 3 frames: froze at record start, no file.
- **A001_345** 4784x2160 on mode 155, p101 at 1:1, 4 frames: the file is **688x2160** -- the encoder
  keeps the width as macroblocks - 1 in 8 bits: 299 - 1 = 298 -> 42 -> 43 MB = 688. **4096 is the
  encoder's maximum width** (256 MB). Full-width 4784 MOV is impossible; OG48K / U48K / W48K in MOV
  could be at most 4096 wide (the user: not pursued).
