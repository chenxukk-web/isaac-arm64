#!/usr/bin/env python3
"""Scan a PE for the x86 byte signatures declared in LibZHL `.zhl` files.

Why this exists
---------------
`PITFALLS.md` §8.3 analyses what porting REPENTOGON would take. The first half of
that problem -- "find each hooked function in the binary" -- turns out to be
already solved upstream: REPENTOGON ships 209 `.zhl` files under
`libzhl/functions/`, each holding byte signatures like

    "558bec6aff68????????64a1????????5083ec08..." :
    __thiscall void Entity::constructor();

LibZHL scans for those in the live x86 process. Our guest image is the same x86
PE, mapped whole, so the same scan works offline. This script runs it and emits
the RVA for every signature that has exactly one hit.

The RVA is the useful output: every translated function is named `sub_<rva>`, so
signature -> RVA -> `sub_XXXXXXXX` is the whole lookup chain the hook backend
needs.

Measured on REPENTOGON 1.0.12e against isaac-ng.exe v1.7.9b (J835):
  765 valid signatures, 759 unique hits, 4 ambiguous, 2 misses  = 99.74%
  765 -> 763 with an RVA -> 762 landing on a real `sub_` function = 99.6%

Usage
-----
    ./zhl_scan.py --pe isaac-ng.exe.unpacked --zhl <dir-of-.zhl> \
                  [--gen <dir-with-guest_*.c>] [--json out.json] [--tsv out.tsv]

`--zhl` accepts a directory of `.zhl` files (as fetched from
`libzhl/functions/`) or a single file. `--gen` is optional: when given, the scan
also reports how many resolved RVAs actually have a translated function.

Exit code 0 = every valid signature resolved to a unique RVA.
Exit code 1 = at least one signature was ambiguous or missing (details on stdout).

Which REPENTOGON version to use
-------------------------------
`1.0.12e` (2024-11-03) is the last release targeting **Repentance 1.7.9b**.
Everything from `1.1.0-testing-launcher-1` onward targets Repentance+, whose
binary is different and whose signatures will not match this PE.
"""
import argparse
import glob
import json
import os
import re
import struct
import sys

HEX_DIGITS = set("0123456789abcdefABCDEF")
WILDCARDS = ("??", "**")


# --------------------------------------------------------------------------- PE

def load_sections(pe):
    """Return [(virtual_address, virtual_size, raw_offset, raw_size), ...]."""
    e_lfanew = struct.unpack_from("<I", pe, 0x3C)[0]
    if pe[e_lfanew:e_lfanew + 4] != b"PE\0\0":
        raise SystemExit("not a PE file (missing PE signature)")
    count = struct.unpack_from("<H", pe, e_lfanew + 6)[0]
    opt = e_lfanew + 24
    opt_size = struct.unpack_from("<H", pe, e_lfanew + 20)[0]
    table = opt + opt_size
    sections = []
    for i in range(count):
        o = table + i * 40
        vsize, va, rsize, roff = struct.unpack_from("<IIII", pe, o + 8)
        sections.append((va, vsize, roff, rsize))
    return sections


def offset_to_rva(sections, offset):
    """Map a raw file offset to an RVA, or None when it is outside every section."""
    for va, vsize, roff, rsize in sections:
        if roff <= offset < roff + rsize:
            return va + (offset - roff)
    return None


# ------------------------------------------------------------------------ .zhl

def parse_signature(sig):
    """Turn a `.zhl` hex string into (pattern bytes, mask bytes) or None.

    A `?` in either nibble of a byte makes that whole byte a wildcard. `.zhl`
    files use `??`; a few contain other shapes inside comments, hence the strict
    validation.
    """
    if not sig or len(sig) % 2:
        return None
    pattern = bytearray()
    mask = bytearray()
    for i in range(0, len(sig), 2):
        pair = sig[i:i + 2]
        if pair in WILDCARDS:
            pattern.append(0)
            mask.append(0)
            continue
        if "?" in pair or not all(c in HEX_DIGITS for c in pair):
            return None
        pattern.append(int(pair, 16))
        mask.append(1)
    return bytes(pattern), bytes(mask)


def find_all(pe, pattern, mask):
    """Every offset where the masked pattern matches.

    Anchors on the longest run of fixed bytes so the search is a handful of
    `bytes.find` calls rather than a Python loop over 8.6 MB.
    """
    n = len(pattern)
    best_start = best_len = 0
    run_start = run_len = 0
    for i in range(n + 1):
        if i < n and mask[i]:
            if run_len == 0:
                run_start = i
            run_len += 1
        else:
            if run_len > best_len:
                best_start, best_len = run_start, run_len
            run_len = 0
    if best_len < 3:
        return []          # too few fixed bytes to anchor a search

    needle = pattern[best_start:best_start + best_len]
    hits = []
    pos = pe.find(needle)
    while pos != -1:
        start = pos - best_start
        if start >= 0 and start + n <= len(pe):
            if all(not mask[k] or pe[start + k] == pattern[k] for k in range(n)):
                hits.append(start)
        pos = pe.find(needle, pos + 1)
    return hits


SIG_RE = re.compile(r'"([0-9a-fA-F?*]{24,})"\s*:\s*([^\n;]*;?)', re.M)


def read_zhl(path):
    """Yield (signature, declaration, source file) for each entry."""
    text = open(path, encoding="utf-8", errors="replace").read()
    # Strip // comments so signatures inside them are not collected.
    text = re.sub(r"//[^\n]*", "", text)
    for m in SIG_RE.finditer(text):
        decl = " ".join(m.group(2).split())
        yield m.group(1), decl, os.path.basename(path)


# ----------------------------------------------------------------------- driver

def collect_functions(gen_dir):
    """Set of translated function names, `sub_<rva>`, from generated units."""
    names = set()
    if not gen_dir:
        return names
    pat = re.compile(r"^void (sub_[0-9a-f]{8})\s*\(", re.M)
    for path in glob.glob(os.path.join(gen_dir, "guest_*.c")):
        with open(path, encoding="utf-8", errors="replace") as fh:
            names.update(pat.findall(fh.read()))
    return names


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Resolve LibZHL .zhl signatures to RVAs in a PE.",
        epilog="See DEVICE_NOTES-style caveats in REPENTOGON.md: this only "
               "resolves addresses, it does not hook anything.")
    ap.add_argument("--pe", required=True, help="unpacked isaac-ng.exe")
    ap.add_argument("--zhl", required=True,
                    help="directory of .zhl files, or a single .zhl")
    ap.add_argument("--gen", help="directory holding guest_*.c (optional)")
    ap.add_argument("--json", help="write resolved entries as JSON")
    ap.add_argument("--tsv", help="write resolved entries as TSV")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    pe = open(args.pe, "rb").read()
    sections = load_sections(pe)

    if os.path.isdir(args.zhl):
        paths = sorted(glob.glob(os.path.join(args.zhl, "*.zhl")))
    else:
        paths = [args.zhl]
    if not paths:
        raise SystemExit("no .zhl files found under %s" % args.zhl)

    functions = collect_functions(args.gen)

    total = unique = ambiguous = missing = invalid = 0
    resolved = []
    problems = []

    for path in paths:
        for sig, decl, source in read_zhl(path):
            parsed = parse_signature(sig)
            if parsed is None:
                invalid += 1
                continue
            total += 1
            hits = find_all(pe, *parsed)
            if not hits:
                missing += 1
                problems.append((source, "miss", decl, ""))
                continue
            if len(hits) > 1:
                ambiguous += 1
                problems.append((source, "ambiguous",
                                 decl, ", ".join("0x%x" % h for h in hits[:4])))
                continue
            rva = offset_to_rva(sections, hits[0])
            if rva is None:
                missing += 1
                problems.append((source, "outside-sections", decl, ""))
                continue
            unique += 1
            name = "sub_%08x" % rva
            resolved.append({
                "function": decl,
                "rva": rva,
                "runtime_va": 0x3C000000 + rva,
                "translated": name,
                "has_translation": (name in functions) if functions else None,
                "source": source,
            })

    if not args.quiet:
        print("signatures")
        print("  valid      %d" % total)
        print("  unique     %d  (%.2f%%)" % (unique, 100.0 * unique / total if total else 0))
        print("  ambiguous  %d" % ambiguous)
        print("  missing    %d" % missing)
        if invalid:
            print("  malformed  %d  (skipped)" % invalid)
        if functions:
            have = sum(1 for r in resolved if r["has_translation"])
            print("translations")
            print("  %d of %d resolved RVAs name a real sub_ function (%.1f%%)"
                  % (have, len(resolved), 100.0 * have / len(resolved) if resolved else 0))
        if problems:
            print("problems (first 10)")
            for source, kind, decl, detail in problems[:10]:
                print("  %-14s %-18s %s %s" % (source, kind, decl[:60], detail))

    if args.json:
        with open(args.json, "w") as fh:
            json.dump(resolved, fh, indent=1)
    if args.tsv:
        with open(args.tsv, "w") as fh:
            fh.write("rva\truntime_va\ttranslated\thas_translation\tfunction\n")
            for r in resolved:
                fh.write("%08x\t%08x\t%s\t%s\t%s\n" % (
                    r["rva"], r["runtime_va"], r["translated"],
                    r["has_translation"], r["function"]))

    return 0 if (ambiguous == 0 and missing == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
