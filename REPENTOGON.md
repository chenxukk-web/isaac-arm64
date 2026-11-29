# REPENTOGON: what a port would take, and what is already done

> **Status: analysis and one measured result. No hook is implemented.**
> Nothing in this document changes the game's behaviour. It records that the
> hardest *unknown* in a REPENTOGON port is in fact known: the function
> signatures resolve against this build at 99.2%.

`PITFALLS.md` §8.3 establishes that REPENTOGON cannot be re-used as shipped —
LibZHL hooks by writing a `jmp` into x86 code, and that code is never executed
here. This document answers the next question: if someone rebuilt the hook
backend, would the inputs it needs exist?

**Largely yes, and this is measured, not assumed.**

---

## 1. The result

REPENTOGON ships its hook signatures as a set of `.zhl` files under
`libzhl/functions/` — 209 of them. Each entry is an x86 byte pattern, wildcards
permitted, plus the C++ declaration it belongs to:

```
"558bec6aff68????????64a1????????5083ec085657a1????????33c5508d45??64a3????????8bf9897d??c707????????c747??00000000c747??00000000":
__thiscall void Entity::constructor();
```

Those patterns are scanned against the live x86 process by LibZHL at load time.
Our guest image **is** the same x86 PE, mapped whole (§8.3), so the same scan runs
offline against `isaac-ng.exe.unpacked`.

`tools/zhl_scan.py` does it. Against REPENTOGON **1.0.12e** and this project's
`isaac-ng.exe` v1.7.9b (J835):

```
signatures (all 209 files)
  valid      766
  unique     760  (99.22%)
  ambiguous    4
  missing      2
  malformed    1  (skipped)

translations
  759 of 760 resolved RVAs name a real sub_ function (99.9%)
```

The chain that matters is signature → RVA → translated function:

```
signature          558bec6aff68????????64a1...
  unique hit       file offset 0x280240
  RVA              0x00280e40
  runtime VA       0x3c280e40
  translated       sub_00280e40   ← exists in gen/guest_0045.c
```

15,082 translated functions exist; 760 signatures resolve to a unique RVA and 759
of those land on one.

### What the four ambiguous and two missing entries are

Not a scanner defect, and worth knowing before someone spends a day on them:

- **`ANM2.zhl` ×2** — `IsPlaying` and `Play` each hit two addresses whose code
  differs only in one displacement (`...8b4134...` vs `...8b4154...`). Two
  near-identical member functions; the shipped signature does not discriminate
  them. Resolve by inspecting both, or by narrowing the pattern.
- **`EntityPlayer.zhl` ×1** — same shape, two candidates.
- **`ReferenceCounter.zhl` ×1** — four candidates, including one far outside the
  expected region (`0x2d93f0`); that signature is probably too short.
- **`Game.zhl` ×2** — `GetCurrentRoomDesc` and `GetChallengeParams` do not appear
  at all. Their patterns begin mid-function (`ffb1...`, `83b9...`) rather than at
  the `558bec` prologue, so a relocation or an inlining difference would
  invalidate them. Cause not established; treat as "these two need manual
  location".
- **`EntityPlayer.zhl` ×1 malformed** — `AnimatePickup`'s pattern
  (`558BEC83E4??81EC???????535657FF`) is **31 hex characters, an odd count**, so
  the final nibble dangles and the original intent cannot be recovered. This is a
  typo in the upstream file, not a scan failure. LibZHL may tolerate it; this
  scanner skips it rather than guessing which byte was meant.

None of these block anything. They are the entries to hand-check.

That the set is this clean is itself informative: 209 files written against a
different build, and only six entries need attention.

---

## 2. Which REPENTOGON version, and why no installer is needed

The version boundary is sharp:

```
1.0.12e                   2024-11-03   last release targeting Repentance 1.7.9b
1.1.0-testing-launcher-*  2024-11-03   first targeting Repentance+
1.1.3a                    2026-11-20   current; README names v1.9.7.12.J273
```

Use **1.0.12e**. Newer releases target a different binary and their signatures
will not match — this is why the 99.22% figure is version-specific and does not
carry forward.

**No REPENTOGON.zip is required.** The release archive contains
`dsound.dll`, `freetype.dll`, `libzhl.dll`, `Lua5.4.dll`, `zhlREPENTOGON.dll` —
all 32-bit x86 Windows binaries that cannot execute in an arm64 process. The
useful artefact is the `.zhl` set, which lives in the repository and fetches
without any installer:

```bash
git clone --depth 1 --branch 1.0.12e \
    https://github.com/TeamREPENTOGON/REPENTOGON.git
# signatures are REPENTOGON/libzhl/functions/*.zhl
```

Licensing: REPENTOGON is GPL-2.0, LibZHL is MIT with the `libzhl/functions`
directory carved out as REPENTOGON's own. Read `libzhl/LICENSE` and the
"License" section of REPENTOGON's README before redistributing anything derived
from the `.zhl` files.

---

## 3. What a port would actually consist of

Three stages, in the order they should be attempted. **Stage 1 is worth doing on
its own and needs none of the rest.**

### Stage 1 — make plain Lua mods load (not REPENTOGON-related)

This is a separate, smaller piece of work and it is the current largest gap: no
mod has ever been loaded on a device (`LIMITATIONS.md` §4). Nothing has to be
hooked for it.

A patch exists (written, unit-tested off-device, never applied) but its copy
lives outside this archive, so the three fixes are described here instead. All
three are in `source/host_android.c`.

**1. Only 8 directory handles** — `source/host_android.c:842`

```c
#define FIND_MAX 8          /* -> 32 */
static DIR *g_find_dir[FIND_MAX];
```

A mod recursing through subdirectories while the engine is already enumerating
exhausts these and gets a spurious failure.

**2. Non-ASCII names become `?`** — `u16_to_u8` / `u8_to_u16`, around line 848

The current converter is byte-wise and gives up on anything above 0x7F:

```c
dst[k++] = (w < 0x80) ? (char)w : '?';     /* any CJK name -> "???" */
```

Any mod whose directory name contains CJK, accents or an emoji is unmatchable.
The fix is a real UTF-8 ⇄ UTF-16 conversion, including surrogate pairs, mapping
lone surrogates to U+FFFD so a damaged name stays distinguishable from one that
genuinely contains `?`. The reference patch passed 24 off-device assertions
covering ASCII, CJK, Latin-1, an emoji surrogate pair, lone surrogates and
`maxchars` truncation.

**3. Wildcards limited to `*` and `*.ext`** — `name_matches`, around line 890

Measured: `*abc*`, `a?c` and `[ab]c` never match. The engine itself only uses the
two simple forms, so the game runs fine — but a mod calling `FindFirstFileW` with
a richer pattern silently gets nothing. The fix implements Win32 semantics (`*`
matches any run including empty, `?` matches exactly one character, ASCII
case-insensitive).

**How to verify:** put one mod in `game/mods/`, start the game, and look for a
mod-loading sequence in the log. No recorded run has ever produced one, so this
is the first question that is genuinely unknown rather than merely untested —
and it answers whether the loading path works at all.

### Stage 2 — resolve every signature to a translated function

Pure offline analysis; changes nothing.

```bash
python3 tools/zhl_scan.py \
    --pe isaac-ng.exe.unpacked \
    --zhl REPENTOGON/libzhl/functions \
    --gen gen \
    --tsv signatures.tsv --json signatures.json
```

Output is one line per signature: RVA, runtime VA, `sub_XXXXXXXX`, whether that
function exists, and the declaration. This is the table the hook backend would
consult, and producing it costs minutes.

Hand-check the six problem entries from §1 at this point.

### Stage 3 — build the hook mechanism

This is the actual work, and §8.3 already lists why LibZHL's mechanism does not
transfer. The short version:

- `guest_call()` is central but most calls bypass it. Measured across five
  generated units, direct `sub_XXXXX(c)` calls are **68.2% to 99.7%** of all
  calls. Hooking only `guest_call` misses most of the program.
- The hook point therefore belongs at each translated function's entry — either
  `gen_all.py` emits a check (a fork of upstream), or the 192 units are
  post-processed.
- ZHL hook bodies are x86 assembly and must be rewritten in C against the `CPU`
  struct.

Suggested first target: one pure getter with no side effects, verified against
the untranslated behaviour. Prove the mechanism before porting a single feature.

---

## 4. Materials checklist

| Item | Status |
|---|---|
| `isaac-ng.exe` v1.7.9b (J835), 8,650,240 bytes | **required**; user supplies, sha256 in `BUILD_SPEC_FOR_AGENTS.md` S1 |
| Game resources (`resources/packed/*.a`) | **required**; user supplies |
| REPENTOGON `libzhl/functions/*.zhl` at tag `1.0.12e` | fetched from GitHub, no installer |
| `tools/zhl_scan.py` | in this archive |
| Translated `gen/` units | regenerable (§ S2), not distributed |
| REPENTOGON.zip / Windows / Visual Studio | **not needed** |

---

## 5. What this document does not claim

- **No hook has been implemented or tested.** The 99.22% figure proves the
  addresses are findable; it says nothing about whether a rewritten hook body
  behaves identically.
- **REPENTOGON's own added Lua API is not covered.** The `.zhl` files describe
  hooks into *game* functions. The extra API surface REPENTOGON exposes to mods
  (`Isaac.*` additions) is registered elsewhere — likely
  `libzhl/IsaacRepentance_static.cpp` and the Lua core — and has not been
  examined. A mod that calls those functions would need that surface too.
- **The 99.22% is for one version pair only** (REPENTOGON 1.0.12e against
  v1.7.9b J835). It is not a property of "REPENTOGON" in general.
- **Lua version differs.** REPENTOGON ships `Lua5.4.dll`; this project links
  Lua **5.3.3** (`BUILD_SPEC_FOR_AGENTS.md` S4). Any hook that expects 5.4
  semantics or C API differences will need checking.

---

## 6. How long, and on what evidence

Before the stages, one caution about the only data point available.

**The maintainer reports the Android host layer was built in roughly 40 hours of
actual work**, spread over weeks at 1-2 hours a day, on a phone. That is a
self-report: no log records it, nothing in this archive verifies it, and it should
be read as an order-of-magnitude anchor rather than a measurement. It is
consistent with what can be checked — `source/host_*.c` plus `jni_bridge.c` is
18,379 lines, so 40 hours implies ~460 lines per hour, which is plausible only
because the upstream had already produced the recompiler and the runtime. None of
the x86→ARM translation was re-derived here.

**Where the clock starts.** The 100-190 hours below are counted from *this
archive as it stands* -- an APK that boots the game and runs at a 57.1 fps median
in the surviving logs (`LIMITATIONS.md` §3), with the recompiler, the runtime, the
host layer, the embedded resources and the APK packaging all working. What is
missing is the mod and hook surface, and that is all the three stages add. Nobody
picking this up has to translate x86 again. Note that "working" excludes the
ending: `PROJECT.md` fact 3 is that no recorded run reaches one, and 20 stubs
remain.

The alternative -- starting with no recompiler at all -- is a different project.
`gen_all.py` and `recomp/runtime` are upstream's, not this archive's
(`PROJECT.md` §1, `ANNOUNCEMENT.md` "NOT a standalone buildable tree"), and they
carry the 15,071 functions and the 4,669,714 generated lines. **No estimate is
offered for that path**, because this document has no evidence for it; the 40-hour
anchor covers only the host layer on top. If that is the starting point you have
in mind, treat the numbers below as one phase of it, not the whole.

With that caveat, the stages divide roughly as follows.

**These hours assume an x86-64 desktop, and that is the single largest assumption
here.** "Desktop" is specific: `LIMITATIONS.md` §8.0 sizes it as "any x86-64
machine with 8 GB of RAM", where clang must be told `--target=aarch64-linux-android24`
explicitly (`BUILD_SPEC_FOR_AGENTS.md` §1). An arm64 desktop compiles natively
instead, without the flag; the objects come out equivalent either way, so the
cross-vs-native distinction does not change these hours.

The speedup is not from the flag either. `LIMITATIONS.md` §8.0 measured the phone
-- 15 GB of RAM and 8 cores -- and found that compiling 8 units concurrently is
**memory-bound, not CPU-bound**. Same core count as many desktops, different
headroom.

This project itself was built entirely on a phone -- `LIMITATIONS.md` §8.0: "The
whole port was developed on one Android phone running Termux. No PC, no
workstation, no CI." Measured there, one iteration was 20-30 minutes of mostly
waiting, because every change meant recompiling all 192 units and hand-installing
the APK. On an x86-64 desktop the same rebuild is, in that document's words, "a
couple of minutes", and the device can be driven over ADB instead of by hand.

**So the estimates below are x86-64 desktop figures.** The table measures work,
not waiting, so it does not simply scale with a slower machine -- but every hour
in it assumes iterations of a couple of minutes. On a phone the same work means
fewer iterations per hour, and the 40-hour anchor above is what that looks like:
18,379 lines bought with 20-30 minute cycles, one after another.

| Stage | What | Rough effort |
|---|---|---|
| 1 | Plain Lua mods load: the three host file-API fixes | 1-2 hours, up to 2 days if the loading path has further breaks |
| 2 | Resolve all signatures to RVAs | an afternoon; `zhl_scan.py` already does it |
| 3a | Hook mechanism: generator change, entry check, one proof-hook | 20-40 hours; this is the only part that needs design |
| 3b | Port the Lua interface layer, ~19,000 lines | 60-100 hours implementation, plus comparable verification |
| 3c | Rewrite the ASMPatch hooks in C — at least 50 of them | 20-40 hours |

**Where 19,000 and 50 come from.** `repentogon/LuaInterfaces/` is 587 KB over 71
files; three sampled files total 2,337 lines against 73,975 bytes, so 587 KB at
31.6 bytes per line is ~19,000 lines — an extrapolation, and the largest single
uncertainty in the 3b row. For 3c, `ASMPatches/` holds 24 files totalling 139 KB,
and the four largest were counted: `ASMPlayer` 10, `ASMRoom` 7, `ASMGridEntity`
12, `ASMCallbacks` 21 — 50 hooks in 2,300 lines. **The other 20 files were never
counted**, so treat 50 as a floor and 3c's hours as scaling with whatever the real
number turns out to be.

That totals **100-190 hours** (the row lower bounds sum to 103, the upper bounds
to 188). At 1-2 hours a day that is **3-4 months**, not the 6-8 months a
five-person team estimate would suggest — because a team pays
coordination cost this project never had, and because the translation (§ above)
is already done.

### What does not scale with AI assistance

Three things, and they are where an estimate like this usually goes wrong:

- **Exploratory work.** Six of the 767 signatures need manual location
  (`tools/zhl_scan.py` reports them). This project's two worst defects — the empty
  font atlas and the frame-rate drop — each took dozens of iterations because each
  one only eliminated a single hypothesis. Budget for that separately; it does not
  compress by asking a model to try harder.
- **Behaviour verification.** A ported hook that compiles proves nothing. Each one
  needs a before/after comparison against the untranslated behaviour, and that is
  the same 1:1 cost as writing it.
- **Lua version drift.** REPENTOGON ships Lua 5.4; this project links 5.3.3
  (`BUILD_SPEC_FOR_AGENTS.md` S4). If enough of the interface layer depends on 5.4
  C API details, either the Lua version changes or each site needs adapting — and
  nobody has measured how many sites that is.

Treat the table as a shape, not a schedule. The 40-hour anchor is one person's
report of one project.

## 7. For whoever picks this up

Start with Stage 1. It is small, it needs no REPENTOGON material, and it answers
whether mods load at all — which everything else assumes. If Stage 1 fails,
nothing downstream matters.

Then Stage 2, which costs an afternoon and produces a checked table.

Then choose one function and attempt Stage 3 on it alone. If a single rewritten
hook cannot be made to behave, the whole approach should be reconsidered before
scaling — and that is a cheap experiment compared to discovering it after porting
fifty hooks.

Record every measurement with the command that produced it. The signature figures
come from `tools/zhl_scan.py`; the line counts from `wc -l source/host_*.c
source/jni_bridge.c`; the frame rate from the retained logs (`LIMITATIONS.md` §3).
The 40-hour figure is the one number here that no command can reproduce -- it is
the maintainer's report of his own time, and is labelled as such in the first
paragraph of §6.
