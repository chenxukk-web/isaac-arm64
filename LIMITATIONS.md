# Known limits and unverified risks

> **Provenance: every document in this archive is AI-written**, across many
> sessions, working from device logs, the source, and commands run against it.
> That includes this file, `PITFALLS.md`, `BUILD_SPEC_FOR_AGENTS.md`,
> `DISTRIBUTION.md` and `ANNOUNCEMENT.md` — none of them is the human's prose.
>
> What is real: the logs, the build outputs, the measurements quoted below. Each
> figure is either lifted verbatim from a log or re-derived by a command you can
> re-run. What is **not** real: first-hand observation. No AI installed this on a
> device or played it (§8e explains why it could not). A human ran every test and
> directed the work; an AI wrote the record.
>
> If you would rather not rely on AI-written analysis, upstream repentogxm has
> the real toolchain and its own README/STATUS. This project is a host layer on
> top of it, and that repo is the better starting point for verification.

Every claim below is marked **measured** (there is device evidence in this
archive's incident records) or **unverified** (a real risk, but nothing here
proves or disproves it). Do not read the unverified section as "probably fine",
and do not read it as "known broken" either. It is a list of what has not been
tested, written down so nobody mistakes silence for a guarantee.

`PITFALLS.md` records traps that were **hit and solved**. This file records what
was **not** settled before the project stopped.

**On log excerpts below:** where a quote comes from a device run, the original
build logged in Chinese and the excerpt has been translated for this English
tree. The bracketed tags (`[heap]`, `[cxx]`, `[SEGV]`, `[perf]`, `[stall]`,
`[texstat]`) and every number are unchanged — only the prose between them is
English.

---

## 0. Read this before quoting numbers

A lot of numbers circulate about this port and about the Vita port it descends
from. They are not interchangeable. The two targets have different budgets:

| | Vita port (upstream) | This port (Android arm64) |
|---|---|---|
| Memory model | fixed, tight | dynamic, low-4GB address space |
| Guest heap cap | ~81 MiB class | **2640 MB** (since 2026-11-10) |
| Frame budget | heavily constrained | ~16.7 ms at 60 Hz |

"81 MiB heap", "OOM after 27 minutes" and "33-34 fps in dense rooms" are Vita
figures. They do not describe this build. If someone quotes them at you, check
which target they came from — `host_crt.c` keeps the real cap in one place:

```
grep -n 'define HEAP_END' source/host_crt.c
```

Here is how the numbers in the rest of this file were obtained, so you can
re-derive them rather than trust them.

**The logs are not in this archive.** They lived on one device and were replaced
by later runs; only `device-logs/2026-11-29/app.log` survived, which predates the
build the frame figures describe. So these commands re-derive the numbers from
*your own* run, not from a copy shipped here. A measurement whose log is gone is
still a measurement — but it is not reproducible, and should be read with that in
mind.

```bash
G=/storage/emulated/0/Android/media/com.isaacport.launcher/files/game

# frame rate samples (the [perf] line prints every 60 frames)
# Both log formats are matched: the 2026-11-12 pass translated log strings to
# English, so logs before that date read "60 帧: 平均 X ms (Y fps)" and logs after
# read "60 frames: avg X ms (Y fps)". Matching only the English form silently
# returns n=0 on every earlier log -- measured.
grep -hoE '(frames: avg [0-9.]+ ms|帧: 平均 [0-9.]+ ms) \([0-9.]+ fps\)' $G/*.log \
  | sed 's/.*(\(.*\) fps)/\1/' \
  | sort -n | awk '{a[NR]=$1} END{printf "n=%d min=%.1f p10=%.1f median=%.1f max=%.1f\n",
    NR,a[1],a[int(NR*0.1)+1],a[int(NR/2)+1],a[NR]}'

# did any untranslated instruction ever fire?
grep -ciE 'guest_fault|untranslated' $G/*.log

# memory exhaustion -- matched on the "[heap] ✗" marker, which is the same in
# either language, because the library you build may log in the language of the
# source tree it came from
grep -hE '\[heap\] ✗' $G/*.log
```

---

## 1. Untranslated instructions can abort a run that started fine

**Status: unverified risk. No occurrence in this project's logs.**

The translator emits a loud stub for anything it does not implement
(`guest_fault()` in `runtime_patched/guest.h`). A loud stub is deliberate —
see `PITFALLS.md` 5.11: an empty stub returns 0 and crashes somewhere unrelated,
a loud one names the instruction.

**Why "it boots" proves little.** Starting the game exercises the startup path:
CRT init, image load, GL context, a few menus. Isaac's item interactions, special
rooms, characters and endings reach into far more of the 15,071 translated
functions. A run that is stable for an hour of ordinary rooms says nothing about
the ending cinematic.

**The instruction space is known to be incomplete — 20 stub functions, covering
12 distinct MMX/SSE instructions.** This is not an open question.
`BUILD_SPEC_FOR_AGENTS.md` §7 lists them: `movd`, `movq`, `pabsd`, `pcmpeqb`,
`pcmpeqd`, `pcmpeqw`, `pmaddubsw`, **`popfd`**, `pshufb`, `pxor`, `stmxcsr`,
`vpcmpeqb`. They sit on referenced code paths (some referenced 1-3 times) but
normal gameplay does not reach them.

So the real question is not "is anything missing" — 20 things are — but "does any
particular path execute one of them". An ending, a specific item combination or a
mod can; ordinary rooms do not.

**What the evidence actually says:** across every log retained on the test
device, `guest_fault` / `untranslated` has **fired zero times**. That is consistent
with "referenced but unreached", not proof that every path stays clear.

**How to check it yourself** — this needs no code change, just a full playthrough
including an ending:

```bash
G=/storage/emulated/0/Android/media/com.isaacport.launcher/files/game
grep -nE 'guest_fault|untranslated' $G/inproc.log $G/native.log
```

Zero lines means the run stayed inside the translated set. Anything printed is
the exact instruction name and address — that is a bug report with a location
attached, not a mystery.

**If it fires:** the fix is to translate that instruction in the generator and
regenerate `gen/`; it is not a host-layer patch. Until then, treat any crash in
new content as "possibly untranslated" rather than "probably a memory bug".

---

## 2. Guest heap: raised from 1664 MB to 2640 MB, not re-validated

**Status: measured cause, fixed by arithmetic, unverified under long runs.**

This one has real device evidence. `std::bad_alloc` aborted the game twice:

```
[heap] ✗ low 4GB heap exhausted: bump used 1664.0 MB / cap 1664.0 MB, request 24 bytes
[cxx]   type[0] = ".?AVbad_alloc@std@@"
[SEGV] sig=6
```

The root cause is **address space**, not a leak, and the same cause produced the
empty textures:

```
[heap]   bump used 1664.0 MB / cap 1664.0 MB
[texstat] 940 textures, 320 of them all zero
```

When `malloc` returns NULL the PNG decoder abandons its write, the texture stays
all-zero, and the game eventually throws `bad_alloc`. A PC has 4-8 GB and never
takes this path.

**The fix already applied (2026-11-10)** — `host_crt.c`:

| | before | after |
|---|---|---|
| `HEAP_END` | `0xB0000000` | `0xF0000000` |
| span | 1664 MB | 2688 MB (minus 48 MB reserved for token space) |
| nominal | 1664 MB | 2640 MB |
| after ART's 384 MB reservation | ~1.28 GB usable | ~2.2 GB usable |

**What this does not prove.** No long run after the change has been recorded, so
"it no longer runs out" is arithmetic, not a measurement.

**The allocator converts external fragmentation into internal waste.** It is not
a plain bump pointer — since 2026-11-02 it rounds every request up to a power of
two and recycles freed blocks on 31 size-class free lists. That removes the
original failure (a pure bump allocator returned nothing, filling the cap in half
a minute) but costs up to **2x per allocation**: a 5 MB request takes an 8 MB
block, and a 100-byte request takes a 4 KB block. The 2640 MB cap is therefore
not 2640 MB of payload. Improving the size-class ladder (1.25x or 1.5x steps
instead of pure powers of two) would cut that waste substantially; it has not
been done, and would need re-validation against MSVC's aligned-free convention,
which reads the block header at `[ptr-4]` and the size at `p+0` — those two
layout facts must not change (`host_crt.c`).

**Also note the coupling:** 320 of 940 textures were all-zero, and all-zero
textures still occupy heap. At 512×512×4 that is roughly 320 MB held by images
that draw nothing. The font-atlas defect (see `README.md`) is therefore not only
a visual bug — **fixing it would relieve the exact pressure that caused the
`bad_alloc`**. That connection was not acted on before the project stopped.

**How to check:** play for a long session, then:

```bash
grep -hE '\[heap\] ✗|bad_alloc|host_fprintf.*exhaust' $G/*.log
grep -h 'live=' $G/inproc.log | tail -20     # if heap tracing is enabled
```

---

## 3. Frame rate: measured, and lower than the headline number

**Status: measured.**

`README.md` quotes 58-60 fps. That is the best-case figure from the earlier
build. Measured across 142 `[perf]` samples of the current build:

```
n=142   min 2.5   p10 43.6   median 56.9   max 60.4
```

That run's log was replaced by later ones and is not in this archive (§0). What
survives on the device, run through the same command, is n=1040 across all
retained logs with median **57.1** — the same picture from a larger sample set,
not a contradiction. Quote 56.9 as "measured once, n=142, log not retained", and
57.1 as what the surviving logs actually give.

Reading that honestly:

- **median 56.9 fps** — ordinary rooms sit just under the 60 Hz cap
- **p10 43.6 fps** — one frame window in ten is a third slower
- **min 2.5 fps** — room loads. `[stall] single frame 1016.5 ms` is recorded; a
  room transition costs about a second of wall clock
- the second-worst stall in the current log is a `free()` before the frame,
  meaning allocator work, not rendering

Earlier builds measured 58.4-59.5 fps median. The current build is **slower than
that**, and the reason is diagnostic instrumentation added on 2026-11-12 while
investigating the empty font atlas:

```
new log tags in the current build:
[alpha] [alphachk] [depthst] [drawstat] [fb] [fbatt] [fbset] [frame]
[keepres] [repair] [settexel] [stubhits] [texppm] [uidraw] [viewport] [zerotex]
```

Several sit on draw and state-query paths. `PITFALLS.md` 6.1 records this exact
failure mode: 2 `snprintf` per import × hundreds of millions = +9 s startup.
**These probes were never measured in isolation, so the 3 fps difference is
attributed, not proven.**

**If you want the faster build:** rebuild `gen/` with the profiling probes
compiled out (`kage_vita_png_profile_row_begin/end`, `host_settexel_probe`) and
re-measure. Do not decide from static instruction counts — `PITFALLS.md` 6.3: a
9.1% instruction reduction produced 0.2% wall-clock difference.

**What cannot be fixed by tuning:** the translated program still maintains x86
registers, flags and a dispatch path, then crosses a graphics compatibility
layer. Going meaningfully faster means rewriting hot paths as native code, and
each rewrite needs its own equivalence check.

**A separate defect, not a probe cost:** *dense rooms* drop frames on top of the
numbers above. `README.md` lists it as one of the two known defects and
`PITFALLS.md` §10 traces it to gl4es's `ToBuffer()` being gated behind
`vao->locked == 1` — "the fix is clear" but was never applied. Do not confuse
this with the instrumentation cost: removing the probes recovers ~3 fps; the
dense-room drop is its own thing and needs that code change.

### 3a. The one-second room transition is **not fixed**

A commit in this release is titled "Import dispatch was O(n) string compares --
the one-second room stalls". That title claims more than was delivered, and the
correction belongs here rather than in a message nobody rereads.

What was actually fixed: the dispatch tables were linear `strcmp` scans, and
`fopen`/`fread`/`fclose` sat tenth in a chain of twelve. Benchmarked at 7.4x on
the lookup alone. That is real, and it took a measured bite out of the stall.

What was not fixed: the stall is still about a second, confirmed on a device
after the change. So dispatch was **one component, not the whole cost**. The
honest accounting of what the remaining second could be:

| Candidate | Evidence | Status |
|---|---|---|
| Import dispatch | 463137 imports × 2.3 µs = 1060 ms in the log | reduced ~7x, no longer dominant |
| `res_table_contains()` on every `free()` | see below | a defect was found and fixed; **not measured after the fix** |
| Translated guest code | `[stall] imports during it=1042122` at 9.7 µs each — imports alone cannot explain that rate | unknown, needs CPU sampling |
| Texture upload and inflate | rooms pull new atlases on entry | unmeasured |

The second row is worth spelling out, because it was a genuine bug rather than an
inherent cost. The keepres guard (UAF suppression) decided whether to scan the
resource table with:

```c
int want_keep = kp && (g_keepres_n < 512u) && ...;   /* old */
```

`g_keepres_n` counts objects **retained**, and it only grows when a scan *finds*
one. The device log shows 50 retained, so the condition stayed true forever and
**every** free scanned the whole table. A room change frees thousands of objects,
and each scan walks up to `SCAN_BUDGET` (262144) entries. That is the cost landing
exactly on the frame the player notices.

The guard now has its own scan counter and stops after 512 scans, with one log
line when the budget is spent:

```
[keepres] scan budget spent: 512 table scans done; frees no longer probe the table
```

**This is a code change, not a measurement.** It has not been run. If a room
transition is still slow after the next device run, that line tells you the scan
budget was reached early and the cost was upfront, or it never appears and the
cost is elsewhere.

**What to measure next:** run with `PROF=1` (§8g describes the sampler) across a
room change and read `prof_pc.txt`. Without that, every row in the table above
stays a hypothesis. Tuning anything else first is guessing.

---

## 4. Version and mod compatibility is narrow

**Status: measured constraint, by construction.**

The build is locked to **Repentance 1.7.9b (J835)**. `BUILD_SPEC_FOR_AGENTS.md`
checks size and SHA-256 of the executable before translating; a mismatch stops
the build, because all 15,071 function boundaries were derived from that exact
binary.

Consequences:

- **Repentance+ or any newer patch** requires re-running the analysis and
  re-deriving addresses. Translating a different build produces `gen/` that does
  not line up.
- **Lua mods** depend on function addresses and instruction layout, and the
  engine's Lua API surface is reachable only through the translated code.
  **No mod has been loaded on the test device at all** — `mods/` was empty in
  every recorded run, and no log contains a mod-loading sequence. Any claim of
  the form "mod X works" or "mod X crashes" therefore has no evidence behind it
  in this archive. Treat the entire mod surface as **untested**.
  *Update 2026-11-27:* the three host-layer defects that blocked every mod on
  their own (§4a) are now fixed and unit-tested off-device, so a mod can at least
  be *found* and *opened*. Nothing is claimed about what happens after that — the
  loading path itself still has never run on a device.
- **Mods requiring REPENTOGON or other native PC extensions** need those
  extensions ported as well. They are not part of this project. What such a port
  would involve is analysed in `PITFALLS.md` §8.3: LibZHL's hook mechanism cannot
  be reused unchanged, but the x86 image is mapped in full and every translated
  function is named after its RVA, so the problem is a rebuildable backend rather
  than a dead end.

### 4a. Host-layer limits that hit every mod at once — **fix written, not applied**

Three defects in the Windows file APIs applied to *all* mods, not just some.
A fix for all three was written and unit-tested off-device (24 assertions), then
**reverted before it ever reached the repository**: `host_android.c` is unchanged
since the initial import and still reads `#define FIND_MAX 8`. The section is kept
because the diagnostics below are how the defects were found, and because the
patch itself is worth reapplying.

**Status correction (2026-11-27):** an earlier revision of this file said "fixed
2026-11-27". That was wrong. The code change was rolled back while isolating an
unrelated startup crash, and the document was not updated to match. Verify against
the source before trusting any "fixed" label here:

```
grep -n 'define FIND_MAX' source/host_android.c     # reads 8, not 32
grep -c '0xFFFD'          source/host_android.c     # reads 0
```

**1. Non-ASCII names were corrupted in both directions.** The two conversion
helpers had been byte-wise, not UTF-8 aware:

```c
/* before */
u8_to_u16:  st16(dst + i*2, (uint16_t)(unsigned char)src[i]);   /* byte -> code point */
u16_to_u8:  dst[k++] = (w < 0x80) ? (char)w : '?';              /* non-ASCII -> '?' */
```

Measured: a UTF-8 name of two CJK characters (6 bytes) became **six separate
Latin-1 code points**, not two characters:

```
UTF-8 (6 bytes) -> 6 UTF-16 code points: U+00E6 U+0088 U+0091 U+00E7 U+009A U+0084
```

Any mod whose directory name contained non-ASCII characters could not be found
or opened. The patch converts both directions completely: the BMP, surrogate
pairs, and lone surrogates mapped to U+FFFD so a damaged name stays
distinguishable from one that genuinely contains `?`.

**2. Only 8 directory handles could be open at once.** `#define FIND_MAX 8` with
static `DIR *g_find_dir[8]`. A mod recursing through subdirectories while the
engine was already enumerating could exhaust this and get a spurious failure.
The patch raises it to 32.

**3. Wildcards were limited to `*` and `*.ext`.** Measured: `*abc*`, `a?c` and
`[ab]c` never matched. The engine only ever used the two simple forms, but a mod
calling `FindFirstFileW` with a richer pattern got nothing back. The patch
implements full Win32 semantics: `*` matches any run including an empty one, `?`
matches exactly one character, ASCII case-insensitive. Character classes (`[ab]`)
are still not implemented — Win32 does not support them either, so this is
parity, not a gap.

**None of the three is in the repository.** All three are a patch: written,
unit-tested, and then reverted. The source still carries the original
`#define FIND_MAX 8`, the byte-wise converters, and the two-form matcher.

**Verification (of the patch, not of the repository).** `test_modfix.c` exercises
both converters and the matcher against 24 assertions: ASCII, CJK, Latin-1 (`café`), an emoji surrogate pair,
lone surrogates, malformed bytes with recovery, `maxchars` truncation and buffer
bounds, plus `*`, `*.*`, `*.xml`, `?`, multiple stars, case folding, exact match
and CJK names. All pass. Both the English and the Chinese tree compile to a
**byte-identical 55496-byte object**, and the linked `libisaac.so` still meets
its contract (9 exported symbols, 3 NEEDED, no undefined `host_*`).

**What is still unverified.** No mod has been loaded on a device with these
fixes. The converters and the matcher are proven in isolation; whether the game
itself is happy with a real mod tree is not. That is a device test, and it needs
the fixes pushed to `game/libisaac.so` first.

### 4b. What actually needs per-mod testing

After the host limits above are fixed, the remaining question is whether a given
mod touches a game function that was not translated.

**Two different counts, and they answer different questions.**
`BUILD_SPEC_FOR_AGENTS.md` records both:

- **15,071 functions total → 14,920 ok / 109 unsupported / 42 failed.** Those 151
  are *functions* that could not be translated completely. (Three different
  counts appear in these documents and none is wrong: **15,071** is what
  `gen_all.py` reports it discovered; **15,082** is the number of distinct
  `void sub_XXXXXXXX(CPU …)` definitions actually present in `gen/`, measured by
  grep; **15,116** is `guest_table_len`. The 15,082 figure counts generated
  definitions whether or not the translation was complete, which is why it sits
  above the 14,920 that succeeded.)
- **20 stub *functions* over 12 distinct instructions**, all MMX/SSE: `movd`,
  `movq`, `pabsd`, `pcmpeqb`, `pcmpeqd`, `pcmpeqw`, `pmaddubsw`, **`popfd`**,
  `pshufb`, `pxor`, `stmxcsr`, `vpcmpeqb` — the exact list is in
  `BUILD_SPEC_FOR_AGENTS.md` §7.

The 151 functions fail *because* they contain one of those 12 instructions, so
20 stub sites is the real currency, not 151. `BUILD_SPEC` also states those stubs **do sit on
referenced code paths** (some referenced 1-3 times) but that normal gameplay
never reaches them — which matches the zero `guest_fault` hits in every retained
log here.

So a mod is at risk only if it drives the game into code that executes one of
those 20 stubs. That is why a mod that plays normally can be fine while a
specific ending or item interaction is not: it is a *path* question, not a
*mod* question.

There is no offline shortcut. The engine's Lua API names are **not present** in
the `.so` or in `gen/` (measured — `strings` finds no `Isaac.*` or `MC_*` names),
so an API allowlist cannot be extracted from the binary. One instrumented run per
mod answers both questions at once, and it is reading a log rather than guessing:

```bash
G=/storage/emulated/0/Android/media/com.isaacport.launcher/files/game
grep -c 'guest_fault' $G/inproc.log      # untranslated instruction (names itself)
grep -c 'illegal address' $G/inproc.log  # address outside the translated image
```

A hit prints the instruction and address, so it is a located bug rather than a
mystery. Zero on both lines, plus the mod visibly working, is the only evidence
that counts.

---

## 5. Behaviour differences: the part that cannot be verified here

**Status: unverified. This is the honest gap.**

`README.md` says comments never enter the artifact and the two trees compile to
byte-identical objects. That proves the *translation of the notes* was clean. It
says nothing about whether the translated program behaves like the original.
Those are different claims and only the first one is proven.

The specific areas where this port may differ from PC, worst-first:

**x87 precision — real gap, and a verified fix exists.** The FPU stack is
currently modelled as `double`:

```c
double  st[8];          /* runtime_patched/guest.h -- 64-bit, x87 is 80-bit */
```

Real x87 registers carry 64 significant bits. Measured occurrence in the
generated code:

```
fst(    631 sites    store/address ST(0) -- MSVC's float/double return convention
st(     121 sites    same
*fst(c,n) op=       331 sites   actual x87 arithmetic (fdiv/fmul/fadd/fsub)
```

About 750 FPU-stack sites plus 331 arithmetic sites across 15,071 functions.

**The fix is small and was checked, not assumed.** `long double` on arm64
Android is **binary128 — 16 bytes, 113-bit significand**, which *exceeds* x87's
64 bits. Measured, not inferred:

```
sizeof(long double) = 16
1/3 stored as long double = 0.33333333333333333333   (20 digits)
same value as double      = 0.33333333333333331483   (17 digits)
```

All 331 arithmetic sites already read `*fst(c,n) op= (double)ldf(...)`, with an
explicit `(double)` on the operand. Because `*fst(c,n)` becomes `long double*`
and the operand is widened implicitly, **`gen/` needs no edit at all** — only
`st[8]` plus the four helpers in `guest.h` (`fpush`, `fpop`, `fcmp_set`, `fst`)
change type, then the tree is rebuilt. That was verified with a stand-alone
compilation of the exact generated-code form.

**Cost, measured:** `long double` arithmetic runs **29x slower** than `double`
(19 ns/op vs 1 ns/op on this device). But only 331 sites do arithmetic, and the
FPU-stack accesses are stores/copies rather than maths. Projected onto the 16.7 ms
frame budget:

```
1000 x87 ops/frame   -> +0.02 ms  ( 0.1%)
10000 x87 ops/frame  -> +0.18 ms  ( 1.1%)
```

So this is affordable *if* FPU arithmetic is not on a per-pixel or per-particle
path — which the call census suggests it is not, but which has **not been profiled
on device**. Do not apply it blind: measure first, then decide.

**Why the current `double` is still a risk:** precision error compounds in
*accumulation*, not in *transfer*. Most of the 750 sites only pass a return value,
where the 64-vs-80-bit difference is fixed at conversion and does not snowball.
The dangerous case is a collision or physics loop accumulating in x87, and that
pattern is not visible in the census. **Nothing here proves the current build is
wrong** — only that it is not exact, and that making it exact is a five-line
change plus a rebuild.

**Threading and timing.** The guest runs single-threaded on a serial dispatcher;
real Windows workers are not running. `PITFALLS.md` 6.2 documents one instance of
this (an unconditional `usleep` pinning frames at 30 fps). Anything that depends
on genuine parallelism — a race the original tolerated, an ordering the original
relied on — may behave differently or not at all.

**File and graphics state.** `access()` lies on FUSE, `dup2` is forbidden
in-process, symlinks do not survive into an APK (`PITFALLS.md` 2.x). These are
worked around, but the workarounds are behaviour-compatible only as far as they
were tested.

**How to verify — and what it costs.** The only sound method is **same-seed
parity**: run the same seed on PC and on device and compare state per frame.
That requires instrumenting the PC build to emit a state hash, which this project
does not include. **It was not done, and cannot be done from this archive
alone.** Anyone picking this up who wants a behavioural guarantee has to build
that harness first.

Anything short of that — "it felt the same", "it didn't crash" — is not evidence
of behavioural equivalence. Say so plainly when reporting bugs.

---

## 6. Summary table

| Risk | Status | Evidence | Action |
|---|---|---|---|
| Untranslated instruction aborts a late-game path | unverified | 0 occurrences in retained logs | static instruction census, or full playthrough + `grep guest_fault` |
| Guest heap exhaustion | cause measured, cap raised | 2 device aborts at 1664 MB | long run after the 2640 MB change |
| Internal waste from power-of-two blocks | measured design cost | up to 2x per allocation | raise the size-class ladder (1.25x/1.5x steps) |
| Frame rate below the headline | measured | 142 samples, median 56.9 | rebuild without probes, re-measure |
| Room-load stall ~1 s | **partly reduced, still ~1 s on device** | `[stall] 1016.5 ms`; import dispatch hashed (7.4x on lookup) and the keepres scan defect fixed, but the stall persisted after the first of those — see §3a | sample with `PROF=1` across a room change |
| **Archive decoding is verifiable, and mostly verified** | measured 2026-11-27 | `tools/archives/verify_archives.c` recomputes the archive's own fold checksum per entry: mode `0x00` 2701/2701 pass, mode `0x01` 46/48, mode `0x02` 4791/19773 — `repentance.a` alone is 1531/4180, and the whole gap is the `0x400` chunks | decrypt the `0x400` chunks; see `STARTUP_AND_ARCHIVES.md` §3.0 |
| **A `0x400` chunk in mode `0x02` is encrypted, not stored** | measured, and it invalidates the repack | pure-DEFLATE entries pass the fold checksum 1531/1531, entries containing a `0x400` chunk pass 0/29; the fast path calls `sub_005b06f0`, a PRNG-keyed XOR loop | the repack converts plaintext into `0x400` chunks, so the game decrypts it into noise — do not ship it until the PRNG seeding is recovered |
| **The archive fold checksum is reproducible** | measured, 200/200 and then 2701/2701 | `rotr32(s,1)+word` from `0xababeb98`; the `0x200` staging area is cleared once, so a short final chunk keeps the previous chunk's bytes (zero-padding scores 55/200) | — |
| **Startup is 17.5 s, all of it inflated as translated x86** | measured; the fix is blocked twice | `STARTUP_AND_ARCHIVES.md` §1: native zlib does the same 1.2 GB in 2.5 s, so the translation layer costs 7x; 187,035 deflate chunks, no cache between starts | two blockers, not one: the out-of-bounds write in §3.3, and the `0x400` decryption in §3.0 which makes the repack data-incorrect |
| **No cache: every start re-inflates the same 1.2 GB** | measured | `packed/` holds no cache, `host_crt_file.c` disables its `FILE*` cache | repacking the archives is the only fix that survives process restart |
| **Archive repack crashes at input setup** | measured, blocking | `STARTUP_AND_ARCHIVES.md` §3.3: `fault_addr=0x87e7fff0` is 16 bytes below the boundary the allocator reports as occupied | locate the writing instruction; also explains the 10x `[heap] released an object still in the resource table` per run |
| Dense rooms drop frames | known, root cause located | `PITFALLS.md` §10 (gl4es `ToBuffer` gated on `vao->locked==1`), `README.md` | not addressed; the fix was described but never applied |
| Version lock to 1.7.9b (J835) | by construction | `BUILD_SPEC` gate | re-derive for a new patch |
| Mod compatibility | **host layer fixed, never device-tested** | 4a items repaired, 24 unit assertions pass | push to `game/libisaac.so`, then one instrumented run per mod |
| Non-ASCII mod names | **patch written, NOT in the repo** | complete UTF-8 ⇄ UTF-16, surrogate pairs, U+FFFD; 24 assertions pass off-device | reapply, then device check |
| 8 concurrent dir handles | **patch written, NOT in the repo** | source still has `FIND_MAX 8` | reapply, then device check |
| Wildcards beyond `*` / `*.ext` | **patch written, NOT in the repo** | full Win32 semantics (`*`, `?`, case folding) | reapply, then device check; character classes are out of scope on Win32 too |
| 151 functions not fully translated | measured census | 14,920 / 109 / 42 of 15,071 | `grep guest_fault` per run |
| 20 stub functions over 12 MMX/SSE instructions (incl. `popfd`) | measured census | `BUILD_SPEC` §7 | on referenced paths, not reached in normal play |
| x87 modelled as `double` | gap known, fix verified | 331 arith sites; `long double` = binary128 | change `st[8]` + 4 helpers, rebuild, then profile |
| Thread/timing differences | unverified | single-threaded dispatcher | not verifiable from here |
| Empty font atlas | known, unfixed | `[alphachk]` logs | see `README.md` |
| Empty textures hold heap | measured coupling | 320/940 all-zero | fixing the atlas relieves memory |

**Read the "unverified" rows as work items, not as reassurance.**

Section 8 turns the actionable rows into a work list: exact file and line, what
the change costs to build, and the order that makes each step independently
verifiable. It opens with **§8.0, why development stopped** — the short
version is iteration cost on phone-only hardware, not the difficulty of the work,
and that matters if you are deciding whether to pick it up.

---

## 7. Refused claims

Three things this project does **not** claim, because they were never checked:

1. **"It can be completed."** No recorded run reaches an ending.
2. **"It behaves like the PC version."** No parity test exists.
3. **"It works on other devices."** A second device was tried on 2026-11-29 and
   did **not** finish starting: the guest window at `0x3C000000` was occupied by
   ART, the launcher correctly fell back to the child process, the image loaded,
   and the process died with SIGSEGV after 7 s. `DEVICE_NOTES.md` has the
   measurements and `device-logs/2026-11-29/` the raw log.

If you need any of those, the work is described above. It has not been done.

### 7b. The two source trees were reconciled on 2026-11-29

`source/` and `zh/source/` now carry identical host-layer logic. All 36 compilable
files produce a **byte-identical `.o`** from both trees -- each pair compiled with
the same flags and compared with `cmp`.

This section previously recorded one exception: `host_gl4es.c`, where the two
trees had grown different `SetTexelData` diagnostic probes and the difference was
left unreconciled, on the grounds that merging them "would add risk without adding
information". That judgement was right about the risk and wrong about the
information, because the two probes were not equally safe:

| | `source/host_gl4es.c` | `zh/source/host_gl4es.c` (before) |
|---|---|---|
| `host_settexel_probe` | records the call site, names it later from a 6-entry table | matched the site inline and read width/height from `img+0x80/+0x84` |
| that read | none | **past the end of the struct** -- `KAGE_Graphics_ImageBase` closes at `: 0x80` |
| `[zerotex]` line | `from=` and `caller=` | `ret=` only |

The Chinese tree was carrying an old bug, not a variant design: `+0x80/+0x84` reads
out of bounds, which is the entire reason the English tree replaced that probe on
2026-11-27. Merging was therefore not a matter of taste.

Both trees now use the caller-attribution design. The change is confined to
diagnostic code -- the probe, the site-name table and the `[zerotex]` line; guest
ABI and rendering are unaffected, and the byte-identical `.o` is the proof that
nothing outside those probes moved. `README.md`'s
"byte-identical" claim now holds for this file, which it did not before.

### 7a. Reconcile with `PITFALLS.md` §10 before quoting it

`PITFALLS.md` ends with "this project reached ... 58 fps with no crashes on
device — it is a **complete, playable** thing, not a demo." That sentence was
written by the original author at a high point and is **more confident than the
evidence supports**. Read it as "the port is functional and plays", not as "every
path to an ending was verified":

- **"58 fps"** was true of a build from before 2026-11-12. The current build
  measures a median of 56.9 fps over 142 samples (§3). Neither number is wrong;
  they are different builds.
- **"no crashes"** is true of the runs recorded here, all of which are ordinary
  rooms. Two `std::bad_alloc` aborts did occur before the 2026-11-10 heap change
  (§2), and no run reaches an ending, so "no crashes" is a statement about the
  recorded paths, not about all paths.
- **"complete, playable"** means the port is a working game rather than a tech
  demo. It does **not** mean completable: 20 stub functions are still untranslated
  (§1), and nothing proves an ending avoids them.

`PITFALLS.md` is left byte-for-byte as the author wrote it — it is an incident
record, and rewriting someone's conclusion after the fact would damage its value
as evidence. This section is the correction, not an edit.

---

## 8. What was left undone, and what it would cost

This section exists because the project stopped. The items above are not
"somebody is working on it" — **nobody is.** What follows is the work as it was
scoped at the point of stopping: where the change goes, how long it measured, and
why it was not done.

The maintainer will not validate any of this. Treat every number here as a
starting estimate from one device, not a promise.

### 8.0 Why development stopped

**Not for lack of interest, and not because the remaining work looked hard. It
stopped because the edit-build-test loop cost too much wall-clock time on the
hardware available.**

The whole port was developed on **one Android phone running Termux**. No PC, no
workstation, no CI. That single fact explains most of the decisions in this
document, including several that otherwise look like laziness:

**Every build was a full rebuild.** There was no practical way to do a partial
link, so a one-line change to `guest.h` meant recompiling all 192 translation
units — 208 MB of generated C, largest single file 4.9 MB. Measured on this
device: **7.9 s for the largest single unit**; 16 mid-sized units in **16.4 s**
and the 4 largest in **8.7 s** with 8-way parallelism. Extrapolating by volume
gives ~3.5 minutes, `BUILD_SPEC_FOR_AGENTS.md` §7 records **6-8 minutes**, and a
fully cold run under memory pressure measured closer to **15-20 minutes**. The
spread is real: this phone has 15 GB of RAM and 8 cores, and compiling 8 units
concurrently is memory-bound, not CPU-bound. **For planning, assume 10-20
minutes** — that is what a real iteration felt like, and the rest of this
document quotes that figure.

**Every test needed a human hand.** The APK has to be installed by tapping it —
`pm install` is refused by SELinux (§8e) — and logs have to be read back off the
device. So the loop was not `edit → build → observe` but:

```
edit  →  full rebuild (10-20 min)  →  repack APK  →  hand-install by tapping
      →  play until the bug appears (minutes to tens of minutes)
      →  pull the log  →  read it  →  repeat
```

**One iteration was 20-30 minutes of mostly waiting**, and the hard bugs — the
empty font atlas, the frame-rate drop — needed many iterations because each one
only narrowed the space by one hypothesis. That is the entire reason two defects
shipped unfixed and why 51 fps was accepted instead of investigated: not that the
work was unknown, but that each experiment cost half an hour on a phone.

**Note what this does not excuse.** The measurements in this file are still
measurements, and the defects are still defects. The constraint explains the
schedule; it does not make the build verified. Everything in §8e about runtime
behaviour being unobserved still applies.

**If you have a PC, this project is very different.** The same full rebuild is a
couple of minutes on a desktop, and you can drive the device over ADB instead of
by hand. That single change would make the work items in 8b-8d routine rather
than expensive.

**What "a desktop" means concretely.** Measured on this tree: compiling 8 units
in parallel peaks at **1.48 GB of RSS** across all clang processes. So any
x86-64 machine with **8 GB of RAM** is comfortable, and 16 GB lets you run 16
compiles at once. **No GPU is involved** — nothing is rendered during a build;
gl4es is linked, not run. A 2015-era laptop is enough. The build also does not
touch the device, so the phone is only needed for the final test.

For scale: `REPENTOGON.md` §6 estimates a further port at 100-190 hours, and that
figure assumes an x86-64 desktop for exactly this reason. Its first paragraph
works out the same arithmetic from the other direction.

### 8a. Measured cost of the build steps

These were timed on the development device (8 cores, Android/Termux, clang 21).
They matter because they show the bottleneck is **not** the toolchain:

```
compile one host_*.c            0.24 s
link the 70.5 MB .so           0.43 s   (227 objects, reusing built .o files)
repack + zipalign + sign APK   1.78 s
```

The real cost is editing and validating, not building. A one-file host change
costs seconds to build; a change to `guest.h` costs a **full rebuild of all 192
`gen/` units** (~15-20 min).

### 8b. Work item 1 — the three mod/file-API defects (cheapest, least risk)

All of it lives in `source/host_android.c`. Line numbers are from the version in
this archive:

| What | Where | Status |
|---|---|---|
| Non-ASCII file/mod names corrupted | `u16_to_u8()`, `u8_to_u16()` | **patch exists, not applied** — the repo still has the byte-wise version |
| Only 8 concurrent directory handles | `#define FIND_MAX` | **patch exists, not applied** — source still reads 8 |
| Wildcards limited to `*` / `*.ext` | `name_matches()` | **patch exists, not applied** — source still supports only the two simple forms |

Actual cost: about 40 minutes including the test, then a compile (0.06 s) and a
link (3.1 s on a hot device). Both trees produce a **byte-identical 55496-byte
object**. **The device check is what remains, and it has not been done.**

**Why this one is the best value:** it requires no `gen/` rebuild, so it cannot
change the behaviour of any translated function. The blast radius is one file.

### 8c. Work item 2 — x87 as `long double`

Change `st[8]` plus four helpers (`fpush`, `fpop`, `fcmp_set`, `fst`) in
`runtime_patched/guest.h`. `gen/` needs no edit — verified in section 5.

Estimated: **5 minutes** of editing plus a **full rebuild of all 192 `gen/`
units** (~15-20 min) and a device measurement.

**Why it was not done:** it rebuilds the entire `.so`, so every translated
function changes at once. The measured cost of `long double` arithmetic is 29x,
and no device profile exists to tell whether FPU math sits on a hot path. Making
this change without a frame-rate measurement afterwards would be gambling with
the one number this project actually has (median 56.9 fps).

### 8d. Work item 3 — remove the diagnostic probes

The 16 log tags listed in section 3 were added on 2026-11-12 while investigating
the empty font atlas. Removing them means rebuilding `gen/` with the profiling
hooks compiled out (`kage_vita_png_profile_row_begin/end`,
`host_settexel_probe`).

Estimated: **20 minutes** plus the same full rebuild.

**Why it was not done:** the 3 fps difference is attributed, not proven. Removing
the probes and measuring would settle it; nobody did that measurement.

### 8e. Why none of it was validated

Two independent reasons, and neither is fixable by trying harder:

1. **The maintainer stopped** — see §8.0 for why (iteration cost on phone-only
   hardware, not lack of interest). The project is released in this state on
   purpose.
2. **The agent that did the last pass could not test on device.** It built an
   APK locally (a throwaway, never published — see `DISTRIBUTION.md`) and could
   not install it: `pm install` is refused by SELinux from a Termux shell:

   ```
   avc: could not determine enforcing mode: Permission denied
   Unknown class fileSystem server has no access to read file context
     u:object_r:fuse:s0 (from path /storage/emulated/0/Download/...apk)
   Error: Unable to open file
   ```

   `/data/local/tmp` is also unwritable from here. So the loop was
   *edit → build → hand the file over*, never *edit → build → observe*. Code was
   verified by compilation and object comparison; **runtime behaviour was not
   verified at all.**

   This is worth stating plainly because it limits what the archive can claim.
   **The AI that wrote this file never ran the game.** Every *device* measurement
   in it came from logs the **maintainer** produced on a phone. What the AI
   measured itself was **build** cost (compile 0.24 s, link 0.43 s, repack 1.78 s
   in 8a) and what it verified was that the code compiles and that objects match.
   **No runtime behaviour was observed by the author of this file** — not frame
   rate, not crashes, not whether a mod loads.

### 8f. If you pick this up

A workable order, chosen so each step is independently verifiable. **Every step
below needs a device build first** — this archive ships neither the `.so` nor an
APK, so start by producing both yourself (S7/S8); 8g covers the installation
details.

1. **Mod/file APIs (8b).** One file, no `gen/` rebuild. Verify by loading a mod
   whose directory name is non-ASCII — before the fix it cannot be enumerated at
   all, so the result is unambiguous.
2. **Frame rate (8d).** Rebuild without probes, measure, compare against the 142
   samples recorded here. This is the cheapest way to recover known performance.
3. **x87 (8c).** Only after 2, and only with a frame-rate measurement before and
   after. If it costs more than ~1 ms/frame, revert it.
4. **Parity harness.** The only path to a behavioural guarantee (section 5). No
   shortcut exists.

Do not start with 4. It is the largest piece and it blocks on PC-side
instrumentation this archive does not contain.

### 8g. What a device check actually requires

**Nothing in this archive runs.** There is no APK and no `.so` inside it — that
is deliberate (`DISTRIBUTION.md`). Before any device check is possible you must
build one yourself: `BUILD_SPEC_FOR_AGENTS.md` S7 links the `.so` and S8 packages
the APK (with `apk/build_apk.sh`). So the chain is: build locally → install →
iterate.

**Installation has one non-obvious constraint:** the APK must be installed **by
tapping it** (file manager or package installer), not from a terminal. This was
measured — `pm install` is refused by SELinux, and `/data/local/tmp` is
unwritable from Termux. This is why 8e lists "could not install" as a real
blocker rather than laziness.

Once it *is* installed, later host-layer changes need no reinstall at all. The
external `.so` channel takes over:

```
/storage/emulated/0/Android/media/com.isaacport.launcher/files/game/libisaac.so
```

That directory is writable from Termux (measured), and `resolveSoPath` in
`MainActivity` fingerprints the file (length + mtime + head/tail hash) and copies
it into the private dir on change. So after the first install, the loop for a
host-layer change is: replace that file, relaunch the app, read the log. **No APK
rebuild, no install step.**

Logs land next to it as `app.log`, `inproc.log` and `native.log`.
