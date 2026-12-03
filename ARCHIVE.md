# No longer maintained — and what supersedes it

**Status: no longer maintained, as of 2026-12-03.** The repository stays public and
buildable. Nothing here is withdrawn, and no claim made elsewhere in this tree
is retracted by this file. What changes is that nobody is working on it.

---

## Why it stopped

Not because the port broke, and not because Android turned out to be
impossible. It stopped because **two other projects now cover the same ground
with less effort required from the reader**, and one of them targets a newer
game version.

The two known defects were never fixed — the HUD font atlas and the frame drops
in dense rooms. They are still documented in `README.md` and `LIMITATIONS.md`,
and they are still real.

---

## What else exists

| Project | Game version | Platforms | Licence | State |
|---|---|---|---|---|
| **this one** | Repentance **1.7.9b** | Android arm64 | GPL-2.0 | published, 2 known defects |
| [`erofey88/isaac-repentance-plus-native-aarch64`](https://github.com/erofey88/isaac-repentance-plus-native-aarch64) | Repentance**+** 1.9.7.20 | aarch64 Linux (KMSDRM handhelds) | GPL-3.0 | published, actively updated |
| Wicked / "Wicked Projects" | Repentance+ | Linux **and** Android | closed | unreleased; author describes it as a side project |

`erofey88` is the one to look at first if you want to build something. Its
repository is not just a port — it is a **structure** for porting: ~37 host
files, 12 patches against the generated C, per-version definitions, and a
build pipeline that reproduces the whole thing from a game folder. Moving it to
a new platform means replacing the platform layer (GL, audio, window, entry
point), not re-deriving the translation. Someone in a chat group reports doing
the Android move in about a day on that base.

**One thing that base does not do**, stated in its own `COMPATIBILITY.md`: a
plain Android device is listed under "Will not work", because the shipped
binary needs KMS/DRM, ALSA and glibc. Building it *for* Android from source is
a different task from running the Linux binary there, and that distinction is
the whole reason the one-day figure is plausible.

## Why not just point at Wicked's port

It is not published, it has no source, and its author said on 2026-12-02 that
he is "just messing around for myself" («я так развлекаюсь»). That is not a
criticism — it is a fact about what you can rely on. A user in the same channel
also reported that mod support there is thin. **Nothing can be built on it, and
nothing here was derived from it.**

---

## What this tree still has that the others do not

Not much, and it should be stated plainly rather than inflated:

1. **A worked example of the Vita-based route.** This port starts from
   [`repentogxm`](https://github.com/0xl0cal/repentogxm) (PS Vita), not from a
   handheld-port framework. If someone ever wants to bring the Vita host layer
   to Android, the 20 `host_*.c` files, `jni_bridge.c` and the gl4es bridge here are
   a complete, compiling reference.
2. **The Android-specific problems, written down.** The `0x30000000` → `0x3C000000`
   image shift forced by ART's low-4GiB occupancy, the ELF-must-be-relative
   path rule, the 2640 MB heap, the `.so` push channel that avoids reinstalling
   the APK — all measured, all in `BUILD_SPEC_FOR_AGENTS.md` and `PITFALLS.md`.
3. **A record of two unresolved defects with evidence.** `frames/tex_83.ppm` is
   all zero; the HUD is drawn from that texture; the upload took the
   `solid fill` path (`caller=005b606e`) instead of `ImagePng`
   (`caller=005a153b`). A working port renders the same HUD correctly, so this
   is fixable — it was not fixed here.

If none of those three is useful to you, this archive has no reason to be read
further. That is a fair outcome for a project that was one person's
investigation, not a product.

---

## If you want to continue

Start with `BUILD_SPEC_FOR_AGENTS.md` §0 and §1.5 — nine steps, each with a
checkable artifact. Then read `LIMITATIONS.md` §8 for what was left undone and
what each item costs.

Or start from `erofey88`'s tree instead, which is the shorter path and targets a
newer game version. Nothing in this repository prevents that; the two are
independent.

## A note on the numbers in this tree

Everything measured here was measured on **one device** — a Snapdragon 8 Elite
phone, on Termux. `LIMITATIONS.md` labels each figure measured or unverified,
and §0 explains why the frame-rate numbers are not a general claim. Treat them
as one machine's reading, not as a specification.
