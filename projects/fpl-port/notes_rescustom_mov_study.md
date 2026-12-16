# RES-Custom: what an fp L OG4K MOV row would need (static study, 2026-12-09)

Read-only study. Paths are relative to `projects/open-gate/build/res-custom-v4/` unless they are
absolute or start with `projects/`. "fp L" means Ver.3.02 (image `out_fpl/MAIN_c0000000.bin`).
Anything marked **[unverified]** is my inference, not something the code or the notes prove.
Disassembly was done here with `cstool` on the fp L image.

---------------------------------------------------------------------------------------------------
## 1. The row model

### 1.1 What a row is
- **The data file (RCD v3)**, `rcd.py` + `ogc_layout.py:241-268`. It has a 64-byte header: `STOCK`
  (the stock resolution value it records under, 2 FHD or 3 UHD), `ASPECT`, `FLAGS` (bit 0 clamp, bit 1
  MAG8, bit 2 Crop Mode), `PROFILE` (the base profile), `MINCORE`, `LABEL[8]`, `ENUM` and `MAXRATE`.
  Sections, each `{type, off, len, flags}` (bit 0 = required): MODES(9), CANVAS(3), UI(4) and PACK(5)
  are required. Optional ones are VMODES(2) overrides, STANDBY(7), RATECANVAS(10), BINFILT(11),
  CAPTURE_TIMING(12), BITDEPTH(13) and CROP(14, fp L only).
- **fp L rows** are dicts in `fpl_formats.py:ROWS`. OG4K is at `fpl_formats.py:118-142`: `profile`
  2061, `stock_value` 3, `aspect` 2, `flags` RFLAG_CLAMP, `modes=[(98, 3843, 580, 0, 14)]`,
  `canvas_rec`, `canvas_pb`, `standby=LV32` and `bit_depths`. `row_data()` (`fpl_formats.py:368-392`)
  adds the menu pack with the live-view label tiles. `build_v3_rescustom.build_rcd` (`:287-307`) encodes
  the files and checks each one with `rcd.decode`.
- **In memory (S)**, `ogc_layout.py:140-160`: ROW holds ENUM, PID (the row's default virtual pid),
  ASPECT, ON, AW/AH (active size, used for playback matching), REC/PB (canvas pair lists), ENT0/NENT,
  BASE, LABEL, STOCK, MROW (the CSV row it was given), QSID, PACK, SBY/NSBY, RFLAGS, MAXRATE and BITMASK.
  On the fp L it also holds LVID and CROP100. Picker entries ENT (`:175-178`) are
  `{FIVE, PID, MODE, KEYPTR}`, the 16 bytes the firmware reads, plus core fields (ROW, KEY, W0/W1 timing,
  ENGFPS, NOMINAL, VM, VAR, VRATE). The core **generates** the entries from MODES: `gen_entry`
  (`ogc.c:1697-1738`) mirrors `ogc_layout.gen_entries` (`:436-458`). For each stock or virtual rate it
  takes the first mode fast enough and solves vmax/tail. `key_make` (`ogc.c:1635-1680`) builds keys such
  as `OG4K29_97FPS`.
- **Variants** (VAR, `ogc_layout.py:180`) give each entry a virtual profile id. A variant is either the
  row's default or a RATECANVAS selector with its own base profile and pairs. On the fp L the ids come
  from `VPID_POOL` = empty mapping slots inside the 8-bit CinemaDNG block 2001..2329
  (`ogc_layout.py:202-205`). `vpro` (`ogc_shims.S:257-280`) maps a virtual pid to its base mapping row.

### 1.2 How a row goes live
- The choice is stored in `S.SEL`. The menu commit hooks `cmt_set` and `cmt_qs` call `ogc_cmt`
  (`ogc.c:709-731`), which looks up the committed CSV row among `ROW_MROW` values and calls `sel_set`,
  which rebuilds the converter pairs (`pairs_build`, `ogc.c:219-240`).
- The resolution setter hook calls `ogc_sel` (`ogc.c:664-695`). `S.RESVAL` holds the value, then
  `refresh` runs (`ogc.c:649-660`):
  `transact(S, (r >= 0 && SW(S, S_FMTLATCH) == 0) ? r : -1);`
- `transact` (`ogc.c:264-286`) runs with interrupts off. Leaving clears FLAG first, then CUR. Entering
  sets CUR, then `FLAG = 1` last, then `publish_aspect`.
- `S.PICKOK` (`ogc_layout.py:45`) is set by a picker hit (`ogc.c:1018`) and cleared when a key carries
  one of our labels but has no entry (`ogc.c:1045`). `S.ASPECT` is published only when
  `FLAG && PICKOK` (`ogc.c:253-258`).
- After the setter, `ogc_sel` phase 1 handles two cases. When CUR changed but the camera's value did not,
  it reloads the live view (`lv_reload`: CamSch1 6, stop, start). It also recomputes the frame-rate and
  bit-depth exclusion classes (`EXCLOWED`).

### 1.3 Standby groups
- The format is `{cond<<16 | npids, npairs, pids..., {off,val}...}` (`ogc_layout.py:181-185`;
  built at `:559-566` and `:635-645`; C fill in `fill_s`). `MAX_SBY_GROUPS` is 8 on the fp L and 4 on the
  fp. `MAX_SBY_PIDS` is 16 and `MAX_SBY_PAIRS` is 32. `SBY_COND` (`ogc_layout.py:385`) has three values:
  0 always, 1 Crop off, 2 Crop on.
- `apply_standby` (`ogc.c:1171-1189`) is called from `ogc_canvas` (`ogc.c:1257`) only when
  `live = FLAG && CUR`. If the profile being gathered is in a group, that group's pairs are written **into
  the canvas copy the firmware is building** (the hook is a `bl` at the canvas builder, fp 0xC043A19C ->
  fp L 0xC0439934).
- There is no undo step. Nothing persistent is written: the next gather without a live row is stock, and
  `lv_reload` forces a regather.
- Standby groups only edit **canvas fields of named profile ids**. They cannot write arbitrary
  addresses.

### 1.4 How stock is restored
- The design rule (`ogc.c:21-24`): "Nothing here writes a firmware table". Run-time behaviour comes from
  hooks that read FLAG/CUR when they are called, so taking FLAG down is the whole undo.
- **Boot-time writes** all go through loader claims, which take the stock bytes and are put back on
  release or power-off. Claims are listed in `build_v3_rescustom.py:356-372` and claimed at
  `ogc.c:3040-3058`. They cover:
  - every hook site (CHAIN);
  - the uishare sites (SHARED_UI);
  - `PAIR_SITES`, the converters' movw/movt/`mov #n` (EXCL), written at `ogc.c:3109-3125` to point at
    tables in S;
  - CLK0 at 0xC0189440 (EXCL, written at `ogc.c:3128`);
  - the donor timing records (claimed, never written);
  - the LV text runs (`vr_claims`).
- **Live-time writes to firmware data with stock put back.** The one precedent is `vrate_follow`
  (`ogc.c:416-435`). It writes Enabled bytes in the frame-rate CSVs while a row is live and writes the
  saved stock bytes (`S.VR_EN_ON`) back otherwise. That is the pattern to copy for any table that must
  differ only while the MOV row is live.
- **The camera's setting** only ever holds the stock value (2/3). The row's identity lives in the core's
  BIN record (CFG). `ogc_restore` (`ogc.c:1393-1441`) brings it back at boot.

---------------------------------------------------------------------------------------------------
## 2. The MOV guard and a minimal fp L-only change

### 2.1 Where the guard is
- Hook `fmtset`, at fp 0xC005BE58 -> fp L 0xC0059490 (`ogc_shims.S:226-237`), calls
  `ogc_fmt` (`ogc.c:698-704`). It sets `S.FMTLATCH = fmt`, then `refresh`.
- `refresh` (`ogc.c:656`) passes `-1` to `transact` unless `FMTLATCH == 0` (CinemaDNG). So MOV
  takes FLAG and CUR down while SEL stays set.
- At boot, `ogc_restore` sets `code = R_FORMAT` and does not restore when `fmt != 0` (`ogc.c:1414`).
  The boot value of `FMTLATCH` is 0xFFFFFFFF, meaning unknown (`ogc_layout.py:137`).
- The format values are CINEMADNG = 0 and MOV = 1 **on the fp** (`test_v3_rescustom.py:63`). On the fp L
  this is **[unverified]**: `S.RLOG+8` records the value `GET_FMT` gave at boot, so one shell read in MOV
  would settle it.
- `ogc_virtual.c:40-41` (RES-Lab's Virtual RCD) also refuses fmt != 0. Leave it alone.

### 2.2 A minimal change, fp L only (everything under `#ifdef OGC_FPL` and `if FPL`)
1. **Row flag.** Use `RFLAG_MOV = 8`, header FLAGS bit 3. Both `rcd_check` (`ogc.c:1792`
   `W(f + RH_FLAGS) & ~15u`) and `rcd.decode` (`rcd.py:196` `& ~15`) **already accept bit 3**. An older
   fp L or fp core would load the file and ignore the bit, so it would fall back to today's guard. Any new
   MOV section should be marked required, or `MINCORE` raised to 5, so that an old core refuses what it
   cannot honour.
2. **Guard in refresh.** For a row with RFLAG_MOV and `FMTLATCH == MOV`, go live with **`FLAG = 2`**
   instead of 1. `transact` would take the value as a parameter.
   - The CinemaDNG-only consumers test `== 1`, so they stay off without edits:
     - the `gs` shim, "raw movie" gain dispatch (`ogc_shims.S:391-398`, `cmp ip, #1`);
     - `m12_header_entry` (`ogc.c:563`);
     - `ogc_fps` (`ogc.c:945`). This one needs a decision: a virtual-mode MOV entry probably wants its
       nominal fps too, so `FLAG == 0` may be the right test there.
   - Every other consumer tests "truthy" and would act in MOV: `bit_mask`, `publish_aspect`,
     `vr_offered`, `rate_row_ok`, `vrate_follow`, `ogc_rcmt`, `ogc_recrate`, `m12_high_entry`,
     `ogc_gate`, `ogc_canvas`, `ogc_name` and `ogc_out` (lines 181, 256, 352, 402, 424, 449, 468, 499,
     529, 1095, 1225, 1284, 1296). Each needs an audit. `ogc_gate G_BITCLASS` (`ogc.c:1097`) and the
     virtual-rate rows have no meaning in MOV. The aspect, LV32 standby and `ogc_out` paths are wanted.
3. Make `ogc_restore` (`ogc.c:1414`) accept `fmt == MOV` for an RFLAG_MOV row.
4. `ogc_fmt` gets the same treatment `ogc_sel` has for "CUR changed, camera value unchanged":
   `lv_reload` and the exclusion recompute. CinemaDNG <-> MOV with OG4K chosen flips FLAG 1 <-> 2.
   **[unverified]** whether the camera's own format change already rebuilds everything needed.

---------------------------------------------------------------------------------------------------
## 3. The picker

### 3.1 CinemaDNG (what exists)
- The fp L recording key builder is **0xC043BA20**. It copies a 16-zero template (0xC0CBE198), calls
  `[obj+8]+0xC` (the resolution token) and `+0x10` (the rate token), then branches on bit type
  `[r6+0x20]` (4 / 3 / else). It calls `bl 0xC043D0A8 / D108 / CE68` on
  `desc = [obj + 0x588 + 4*cropstep]` (table +0x48 / +0x50 / +0x58).
- The hooks are the three `bl` sites pick8 0xC043BAB0, pick10 0xC043BAE4 and pick12 0xC043BB10
  (`ogc_layout.py:358`). They use `PICKSHIM` (`ogc_shims.S:182-201`, `mov r3, r6`, which is the request,
  with `[req+0x48]` = crop x 100) and call `ogc_pick` (`ogc.c:981-1055`).
- `ogc_pick` matches `ENT_KEY` against the key and checks the row's bitmask. It sets BITLATCH, PICKOK,
  FPSLATCH, LAST_ENT and the VM timing (`VM_TW0/TW1/NOM`, then `vm_apply`), and writes CROP100 into
  `req+0x48`. It returns our 16-byte entry `{5, vpid, vmode, keyptr}`.
- Keys carry our label because the `name` hook (fp L 0xC0437D60; `ogc_name`, `ogc.c:1266-1290`)
  emits the live row's label for every caller except the playback key builder `KEYBLD` (0xC043BFB4).
- The pickers are patched last. pick12's veneer must stay the last one, because RES-Lab's `vrc_find`
  depends on it (`projects/fpl-port/RESCUSTOM_PORT.md` "The picker, done").

### 3.2 The MOV path (disassembled here; the core does not hook any of it)
- The dispatcher is **0xC043C0B8**. For video (`[req]==2`): when `[req+0x25]` or `[req+0x26]` is set,
  it calls **0xC043BB78** (the MOV builder). Otherwise, when `[req+0x24]` is set (CinemaDNG), it calls
  0xC043BA20. Otherwise it calls 0xC043BB78 again (call sites 0xC043C1BC and 0xC043C200).
- **0xC043BB78** uses the same template copy (0xC0CBE1B8, 16 zeros) and the same `[obj+8]+0xC/+0x10`
  token calls. In those calls r6 is obj and **r4 is the request**. Then:
  - `[r4+0x14]` (EIS) appends "EIS";
  - `[r4+0x45]` -> `bl 0xC043CEC8` (desc +0x38 table) at **0xC043BC2C**;
  - `[r4+0x26] && ![r4+0x47]` -> `bl 0xC043CF28` (+0x40, DCI4K) at **0xC043BC70**;
  - otherwise -> **`bl 0xC043CF88` (+0x30, the MOV table) at 0xC043BC98**.
  - On a miss it logs "mov None" (0xC0CBE1C8, `bl 0xC001A450`) and falls back to **0xC043D478**, which
    returns an entry of desc +0x30. It is not an assert.
- The static MOV entries at 0xC0CBE804.. are `{type 3, pid, mode, key*}`:

  | rate | pid | mode |
  |---|---|---|
  | UHD29_97FPS | p101 | 155 |
  | UHD25FPS | p121 | 159 |
  | UHD24FPS | p141 | 160 |
  | UHD23_98FPS | p161 | 161 |

  FHD follows from 0xC0CBE844. The DCI/+0x40 family is p3001.., and CinemaDNG entries are type 5,
  p2001.. (from 0xC0CBE9F4).
- **What a MOV picker hook needs:**
  - one new `bl` hook at 0xC043BC98 (fp L native site), with a `PICKSHIM` variant doing `mov r3, r4`
    (not r6) and a new table code, for example 4 = MOV;
  - `ogc_pick` to return only type-3 entries for code 4 and only type-5 entries for codes 1..3. `ENT_FIVE`
    is the firmware's type word, so no new field is needed;
  - no bit-depth mask in MOV.
  - Because `ogc_name` will also put the label into the MOV key while FLAG is set (the same vtable
    emitter; inference from the identical call sequence), the MOV key becomes `OG4K29_97FPS`.
    `key_make` already produces exactly that.
  - **EIS (+0x38) and DCI (+0x40) are not covered.** With the label in the key they miss, and the camera
    falls back to 0xC043D478, which returns a stock entry. EIS has to be greyed or excluded while the MOV
    row is live, or hooked at 0xC043BC2C too.
  - Ordering: insert the hook before pick12, so pick12 stays last.

---------------------------------------------------------------------------------------------------
## 4. Virtual modes and retiming

- A virtual mode is one VM per (row, donor) from MODES (`state_blob` `ogc_layout.py:584-594`;
  `fill_s` `ogc.c:2054-2066`). Ids are `VMID0 = 230 + v` (`ogc_layout.py:282-284`; ids above 217
  are free on the IMX455).
- The firmware's per-mode lookups (`lk_tim/meta/r28/r38/r14/r68/reg/r10`, plus the fp L `xlook`s) are
  hooked in `ogc_shims.S:405-480`. They are gated **only by the id range**, not by FLAG or format.
  `ogc_vlook` (`ogc.c:904-926`) clones the donor rows and hands back a fake index (`fake_index`).
  `ogc_donor` (`ogc.c:932`) answers the IMX455-only searches with the donor.
- The timing is set **by the picker hit**: `ogc_pick` stores the entry's W0/W1/NOMINAL in the VM and calls
  `vm_apply` (`ogc.c:1024-1030`). `vm_apply` also turns on the video clamp when the row has CLAMP
  (`ogc.c:812-826`).
- For OG4K, donor 98 with `MAXRATE` 3843 gives 23.98 / 24 / 25 / 29.97. Its 29.97 solves to mode 3's own
  timing (`fpl_formats.py:17-19`).
- **Can MOV use them?** Mechanically yes: a type-3 entry naming VM 230+v gets donor 98's cloned rows with
  the picked timing. The camera has run mode 98 in MOV at 29.97 (`MOV_CUSTOM_RES.md`, A001_289), and at
  29.97 a MOV entry could simply name stock mode 3 as the RAM recipe did.
  **[unverified]**: 23.98/24/25 through a virtual mode in MOV, and whether the clamp (RFLAG_CLAMP, set for
  OG4K) is right in MOV. The RAM tests had no clamp.
- **What ties the present code to CinemaDNG:**
  - only the three CinemaDNG pick sites run `ogc_pick`;
  - `ENT_FIVE` is always 5 (`ogc_layout.py:694`; fill in `ogc.c`);
  - the variant pool is the CinemaDNG class 2001..2329 (`ogc_layout.py:202-205`). MOV profiles are class
    101..989, classifier flag 4 (`RESCUSTOM_PORT.md` "The classifier");
  - `ogc_canvas` writes the DNG bit-depth fields `+0x80/+0x84` by BITLATCH and `+0x30` from FPSLATCH on
    every virtual profile (`ogc.c:1243-1249`);
  - `ogc_fps` and `gs` require `FLAG == 1`;
  - `recrate`, `hdrcopy`, `bulk` and `m12_*` are DNG-writer hooks. They would not run in MOV.
- **MOV profile choices:**
  - (a) MOV entries name the **stock** pids (101/121/141/161) and the 3:2 columns come from a standby
    group on those pids. This works as-is while live, but standby pairs are per pid, not per rate.
    Also, p121/p141/p161 read 9568x5382 unbinned, ratio 2539 (`MOV_CUSTOM_RES.md`), unlike p101's binned
    4784. So for 23.98/24/25 every field of p101 would have to be copied in, or every entry should name
    p101.
  - (b) A fp L **MOV vpid pool** taken from empty mapping slots in 101..989. Computed here from 0xC0BF6820:
    67 slots, starting 120, 140, 160, 180, 214, 215, 249, 250, ... The variant base row would be p101's
    mapping row 72, and the RATECANVAS-like pairs would be `mov32.py`'s.
    **[unverified]** whether MOV accepts a profile in an empty slot; the CinemaDNG lesson was that the
    class matters.
  - Either way, `ogc_canvas` must skip the `+0x80/+0x84` writes for type-3 entries.
    **[unverified]** whether `+0x30` (FPSLATCH) is wanted in MOV.

---------------------------------------------------------------------------------------------------
## 5. Menu and UI

- Each row's Settings entry is a uishare FPUI block from `rcd.ui_template` (`rcd.py:398-454`):
  - a CSV row `'{N},@R,Popup,,1,2'` appended to **B2_5_4** (`MV_Resolution`, fp L 0xC0F9E52C, stock
    rows UHD and FHD; `fpSup/uishare/ui/options.py:165`);
  - the List max +1, the summary text per slot, and STRBASE string ids into `ROW_QSID` / `ROW_LVID`.
  - `ui_make` fills the tokens and `ui_rows` (`ogc.c:2331-2360`) applies the block through
    `fpui_stock_apply` (v4). The slot it gets becomes `ROW_MROW`, and the row is ON.
- The Quick Set is the core's own ("scheme B"): the `qsrec/qslay/qsload` hooks, plus the fp L LV-label
  clones (`QS_LVCLONE`, `lvpub`).
- The converter pairs `{stock value, MROW}` (`pairs_build`) make a committed row read back as stock
  value 3. `stock_value` is the RCD `STOCK` field.
- Commit: `cmt_set` / `cmt_qs` -> `ogc_cmt` -> SEL. The fp L reposts LV_Resolution when the value
  stayed the same (`ogc.c:720-728`).
- `vr_ui.py` is only the **virtual frame-rate** UI (239.76/279.72/17.98/8.99 rows in B2_5 and the LV
  texts), not the resolution list.
- There is **only one resolution CSV** (the image has a single `B2_5_4.cvm`). The OG4K row that
  `OG4K.RCD` adds is therefore already in the list the camera shows in MOV. Today it is just taken down
  there and records stock UHD. **[unverified on camera]** whether it shows or greys in MOV; the CSV
  columns Enabled/Enabled2 = 1,2 are the stock UHD/FHD values.
- So "an OG4K entry in the MOV menu" most cheaply means making the **existing OG4K row MOV-capable**
  (RFLAG_MOV). The menu needs no change and stock UHD is untouched. A separate MOV-only row would need a
  different label: `row_by_label` and `DUPLICATE` refuse two rows called OG4K. It would also need an
  extra CSV slot (`MAX_ROWS` is 6, `RES_POPUP_F` is verified only for N = 3 and 8) and a way to grey it
  in CinemaDNG.

---------------------------------------------------------------------------------------------------
## 6. Reusable facilities vs new hooks (recipe item by item)

**Limits:**
- `S.NEXT` holds 64 hook slots (`ogc_layout.py:101`; build check `build_v3_rescustom.py:352`). The fp L
  already uses **58** (computed), so 6 are free. S 0x500..0x5FF is unused, so NEXT could grow on the fp L
  only.
- `FNS`: 26 of 32 slots used.
- Shims: **0x1434 of SHIMS_MAX 0x1800** (assembled here; fp 0x1358/0x1400), 972 B free. SPAN 0x8000
  leaves room to raise SHIMS_MAX on the fp L only.
- MAX_SBY_GROUPS: 8 (OG4K uses 6 for LV32). MAX_ROWS: 6. MAX_VMS: 16.

**Recipe items:**
1. **mov32 (picker entry -> mode 3/98; p101 canvas)** needs one new hook (0xC043BC98) and a MOV variant
   or standby pairs (see 3.2 and 4). The data could be an RCD section, for example `SEC_MOV`
   `{rank, pid/base, mode, pairs}`.
2. **movsrc/movsize.**
   - The 28 `{3840,2160}` pairs in the image (computed here) are all static data. They include
     0xC073F990 (`MenuItemMovieRecSize` UHD), the GOP UHD bit-rate rows 0xC0BC1E28/4C/70/94 and
     0xC0BF60C4.
   - They must hold 2560 **only while the MOV row is live**: stock UHD must keep 2160, and the bit-rate
     lookup 0xC0388898 **asserts** when the width matches and the height does not.
   - There is no facility for this today. The options are:
     - a new "live table write" list: claimed EXCL at boot, written and restored in `transact` with
       interrupts off, the `vrate_follow` pattern;
     - hooks on the readers instead: the record start's conversion through 0xC073F990, and the bit-rate
       lookup. This is safer against the assert. **[unverified]** which readers.
   - The heap settings copies (0xC3075194+0x5C and the copy 3/4 the notes mention) cannot be claimed. They
     need a run-time fix in a hook, or have to follow from the tables. **[unverified]** whether patching
     the readers makes the copies come out right by themselves.
   - The necessity of all 17 "other" pairs is **not** established (A001_269: no picture change).
3. **levelpatch** needs a new hook. The site 0xC071D890 is a Thumb `blx memcpy`. The `tw` kind
   (B.W to a Thumb veneer) works if the shim does the memcpy and returns to 0xC071D894|1. The hook gates
   itself (only frames above 36,864 macroblocks), so it can be permanent.
4. **framepatch** needs code: five ARM `bl 0xC0436750` sites (0xC0436AB4, 0xC0437038, 0xC0437060,
   0xC0437080, 0xC04370CC) plus the mid-function `stm r2,{r0,r1}` at 0xC0437264. That is 6 hooks, more
   than the 6 free slots once the others are counted. Alternative **[unverified]**: one through-hook at
   0xC0436750's entry (call, then fix the copy) plus 0xC0437264. Gate it on the MOV row being live and the
   4K fmt-1 x6 entry; it sets 2560, 3840*2560 bytes and **5 frames**.
5. **shadobj** needs a new hook at 0xC02BE0C0 = ARM **`blx #0xC011C498`** (to Thumb). The build's `bl`
   path refuses it ("no replay and the stock word is not a BL", `build_v3_rescustom.py:344`), so it
   needs an explicit replay that does the `blx`. The rule is self-gating (centre y outside 0..h becomes
   h/2).
6. **LV 3:2** is already there: the aspect hooks via `S.ASPECT`, the LV32 standby groups
   (`fpl_formats.LV32`) and `ogc_out` (1620x911->1080, 320x180->213, `ogc.c:1293-1315`). All of them
   work when FLAG is truthy and PICKOK is set.
   **[unverified]** In the camera test the core was **not** live, because of the MOV guard. The view
   came from `lv32.py` and **framepatch's LV word**, not from `ogc_out`. Whether `ogc_out`'s descriptor
   hook (fp L 0xC04380B0) covers what framepatch's LV word did is untested.
7. **Playback** needs no hook, only boot-time claim + write, like CLK0/PAIR_SITES:
   - the 640x480 entry of 0xC2F0495C (+0x3C..+0x4C) becomes `{3840,2560,4,1,0}`;
   - 0xC0BF60BC (4096x2160) becomes 3840x2560.

   It should be applied whenever a MOV-capable row is on. Open: playback still "sticks" (decode time);
   replacing the DCI4K entry in the HDMI/output list may affect HDMI DCI output **[unverified]**.
   `ogc_name`'s playback match uses OG4K's AW/AH 3840x2552, so a 3840x2560 MOV clip will not get the
   OG4K label in playback unless MOV sizes are matched too.

**In short.** Pure RCD data: the MOV entries (rates, mode, pid/pairs) and the LV parts already in OG4K.
New code (fp L only):
- the MOV guard (FLAG=2 and restore);
- the MOV pick hook;
- MOV variants (or pid-based pairs) with the `+0x80/+0x84` skip;
- a live-write or reader-hook mechanism for the size/bit-rate tables;
- the level, framepatch and shading hooks;
- the boot writes for playback.

---------------------------------------------------------------------------------------------------
## 7. Build and test

- **Build:** `FPSUP_CAMERA=fpl python3 -B build_v4_rescustom.py --out NEWDIR [--formats ...]`
  (`build_v4_rescustom.py:41-70`; it refuses a non-empty dir). This produces
  `RES-Custom_v0.1.5.BIN` and `RESCUS/*.RCD`, with a `build.json` of sha256 values.
  - The fp L `FORMATS` are og4k, og48k, w48k, u48k and uhdc (`build_v3_rescustom.py:71-78`).
  - C is preprocessed, then `fwtarget.translate_c` maps fp addresses. fp L-native addresses are written
    in decimal so they are not mapped.
  - `NATIVE_SITES` lists hooks whose site is already an fp L address (`ogc_layout.py:349-371`). A new
    0xC043BC98 hook belongs there.
- **Byte-identical cores** need clang 22.1.8 first on PATH (`$HOME/.local/opt/clang22/bin`) and the
  project venv (`projects/fpl-port/ISSUES.md:220-222`).
  - The fp reference is core sha **7b575c72…**: every port note says "fp core unchanged (7b575c72)",
    checked by building the fp core and comparing.
  - `test_v4_rescustom.V3UnchangedTests` compares the v3 build with the release SHA. It already fails
    on Fedora for compiler reasons (`RESCUSTOM_PORT.md` "Tests").
- **Cards:** `projects/fpl-port/cards/<date>-<name>-rNN/`. Each is the previous card (AutoRun.txt,
  `fpSup/LOADER.BIN`, the other sups) plus the new `RES-Custom_v0.1.5.BIN` and `RESCUS/*.RCD`, with the
  hashes recorded in `RESCUSTOM_PORT.md`.
- **Tests to extend:**
  - `test_fpl_rescustom.py` (fp L, 25 tests). It has build/static checks, the claims check (every site
    claimed once), picks-last and KEYBLD. It also has emulated tests under the real Loader v4 and
    unicorn: boot, the xlook donor search, lvpub, and a host-compiled `key_rate_row`.
  - `test_v4_rescustom.py`, `test_v3_rescustom.py` (the full fp emulated suite, including
    `test_the_setters_publish_and_take_down`, the MOV guard at `:1489-1505`), `test_rcd_bitdepth.py`
    and `test_lv_text_style.py`. These are fp only and skipped under fpl. They prove the fp
    behaviour is unchanged.
  - New fp L tests should cover:
    - the guard (FLAG 0/1/2 across fmt changes; restore in MOV);
    - the MOV pick (type-3 only, `r4` request, pick12 still last);
    - the live table write being restored on leave and at release;
    - the boot playback claims holding stock words;
    - the self-gating stubs in unicorn with a mutation check, as the probes did.
