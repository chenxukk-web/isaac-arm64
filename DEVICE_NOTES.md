# Device notes — 2026-11-29

Measurements from a second Android device, lower-end than the development one.
Recorded because the failures here are the ones a reader is most likely to hit,
and because two of them were misdiagnosed before the logs were read.

Nothing in this file is inferred. Each entry says what was read from which file.

## 1. What worked

The self-contained APK unpacks and starts on a device that has never seen this
project before.

```
>> extracted 23790 files / 2433 MB from 5 volumes in 10s
>> guest window 0x3C000000 is occupied by 12c00000-42c00000
>> mode: child process (the guest base is taken in this process)
>> extracting child-process binary (70 MB)
>> child-process binary ready: /data/user/0/com.isaacport.launcher/files/bin/isaac
```

Extraction of 2.4 GB took 10 s, faster than on the development device — the
resources are STORED and the write path is ordinary ext4, so this is not
surprising, but it rules out the embedded-resource path as a source of trouble.

Address detection did what it was added for. On this device ART already owns
`0x12c00000..0x42c00000` (768 MB), which covers the guest window at
`0x3C000000`. `guestBaseOccupied()` read `/proc/self/maps`, found the overlap, and
chose the child process on the **first** launch — no failed attempt, no `exec`
switch file, no restart.

The guest image then loaded at its compiled base in the separate process:

```
guest: image 00400000 -> 3c000000, 154959 relocations applied, 413 IAT slots tagged
[boot] image loaded base=0x3c000000
[boot] T+   144.4 ms  PE image loaded
```

gl4es initialised and reported a working backend:

```
[gl4es] EGL 1.4
Using GLES 2.0 backend
Hardware Full NPOT detected and used
```

Note `EGL 1.4` here against `EGL 1.5` on the development device. Nothing in the
current code depends on a 1.5-only entry point, but this is the first confirmed
difference in the graphics stack between the two devices.

## 2. What failed

The child process crashed after 7 s:

```
>> child exited rc=139 (★ SIGSEGV -- the game crashed) after 7s, 2675 lines
```

The last lines before the crash are ordinary GL work — `glGenTextures`,
`glBindTexture`, `glTexParameteri`, `glTexImage2D` for an 8x8 RGBA texture — with
no error reported by any of them. The crash handler's own report (signal, fault
address, stage) went to the child's private log at
`/data/user/0/com.isaacport.launcher/files/run-*.log`, which is not readable
without root or adb, so the faulting address is **not known**.

The low memory footprint that prompted this investigation is explained by the
crash, not by a stalled load: a process that has exited cannot hold its heap.

## 3. Texture data

Every texture dump before the crash is uniformly `0xff`:

```
[texdump] 000000 ffffffff...
[texstat] 非零纹理 #1 id=1 8x8 px=4dcdb010 ret=005b0a13 ff ff ff ff
[teximg]     首 16 字节: ff ff ff ff  ff ff ff ff  ff ff ff ff  ff ff ff ff
```

Not `0x00` — all-ones. That is the same class of defect as the long-standing
missing-texture problem (§3.4 of `LIMITATIONS.md`), but the fill value differs
from what was recorded there, so this is a new observation rather than a repeat.

It is not established whether this is the cause of the crash, a consequence of
it, or an unrelated third issue. The dump appears while textures are still being
created, before the crash.

## 4. What is still unknown

- The faulting address and call site of the SIGSEGV.
- Whether the crash is in the graphics path, in the audio path, or in translated
  guest code. The last successful operations were GL calls, but the crash is 7 s
  and 2675 log lines later than the point where meaningful ordering stops.
- Whether the same build crashes on the development device when forced into
  child-process mode. That comparison would separate "child-process mode is
  broken" from "this device hits a specific bug", and it has not been run.

## 5. Reproducing the missing information

The child's own log is the one that matters and it is unreadable from a file
manager. Two ways to get it:

```
adb pull /data/user/0/com.isaacport.launcher/files/run-20261129-065113.log
```

or, on a rooted device, copy it to `/sdcard/Download/`. Once available, the crash
handler's line names the signal, the fault address and the stage number, and
`probe_low4g` output in the same file shows what the address space looked like at
that moment.

## 5a. Performance: no data here

The process crashed after 7 s, and all of those 7 s were startup, so **nothing was
collected about room transitions**. The known "about a second per room" problem
cannot be judged improved or not from this record.

`LIMITATIONS.md` §3a records that it is still unsolved elsewhere and what the
remaining components are. Both devices need one run with `PROF=1` to turn that
from a hypothesis into a finding.

## 6. Status of the embedded-resource path

Unchanged and working. Nothing in this report argues against it.
