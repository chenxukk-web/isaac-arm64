#!/usr/bin/env python3
"""把游戏资源打成若干分卷 STORED zip，供 APK assets 内嵌。

为什么是 STORED：resources/packed/*.a 内部已是 deflate，实测再压 100.0%（零收益），
压了只是白花 CPU 和安装时间。

为什么分卷：单个 2.4 GB 的 assets 条目在部分设备/安装器上有风险，且解压时
无法给出分卷进度。每个卷是**独立可读的 zip**，解压端依次处理即可。

两个路径的默认值指向开发者的设备与 Termux 主目录。在别的机器或容器上跑时
用环境变量覆写：ASSET_SRC（游戏目录，含 resources/ 的那层）与 ASSET_OUT
（输出目录，不存在会创建）。
"""
import os
import sys
import zipfile

SRC = os.environ.get("ASSET_SRC",
                     "/sdcard/Android/media/com.isaacport.launcher/files/game")
OUT = os.environ.get("ASSET_OUT",
                     "/data/data/com.termux/files/home/tmp/assets")
VOL_MAX = 600 * 1024 * 1024          # 每卷目标 600 MiB

# 明确排除，理由见提交记录：
#   packed/          23 个 .a 与 resources/packed/ 的 MD5 全部相同，纯重复
#   isaac            旧子进程模式的 PIE 可执行文件，进程内模式从不使用
#   libisaac.so      APK 的 lib/arm64-v8a/ 里本来就有，且外部会被覆盖
#   frames/          调试用截图
#   *.log, app_maps.txt, prev_*   运行日志
EXCL_DIRS = {"packed", "frames"}
EXCL_FILES = {"isaac", "libisaac.so", "app_maps.txt"}


def excluded(name, rel):
    top = rel.split(os.sep)[0]
    if top in EXCL_DIRS:
        return True
    if name in EXCL_FILES:
        return True
    if name.endswith(".log") or name.startswith("prev_"):
        return True
    return False


def collect():
    out = []
    for root, dirs, files in os.walk(SRC):
        rel_root = os.path.relpath(root, SRC)
        if rel_root != "." and rel_root.split(os.sep)[0] in EXCL_DIRS:
            dirs[:] = []
            continue
        dirs.sort()
        for f in sorted(files):
            rel = f if rel_root == "." else os.path.join(rel_root, f)
            if excluded(f, rel):
                continue
            p = os.path.join(root, f)
            try:
                sz = os.path.getsize(p)
            except OSError:
                continue
            out.append((p, rel.replace(os.sep, "/"), sz))
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    files = collect()
    total = sum(s for _, _, s in files)
    print(f"{len(files)} 个文件, {total / 1024 / 1024 / 1024:.2f} GB")

    vol = 0
    cur_size = 0
    zf = None
    written = 0
    written_bytes = 0
    manifest = []

    def open_vol():
        nonlocal vol, cur_size, zf
        path = os.path.join(OUT, f"game_{vol:02d}.zip")
        zf = zipfile.ZipFile(path, "w", zipfile.ZIP_STORED, allowZip64=True)
        cur_size = 0
        return path

    cur_path = open_vol()
    for p, rel, sz in files:
        if cur_size + sz > VOL_MAX and cur_size > 0:
            zf.close()
            manifest.append((os.path.basename(cur_path), cur_size))
            vol += 1
            cur_path = open_vol()
        try:
            zf.write(p, arcname="game/" + rel)
        except OSError as e:
            print(f"  跳过 {rel}: {e}", file=sys.stderr)
            continue
        cur_size += sz
        written += 1
        written_bytes += sz
        if written % 500 == 0:
            print(f"  {written}/{len(files)}  "
                  f"{written_bytes / 1024 / 1024 / 1024:.2f} GB", flush=True)
    zf.close()
    manifest.append((os.path.basename(cur_path), cur_size))

    print("\n生成分卷:")
    grand = 0
    for name, sz in manifest:
        full = os.path.join(OUT, name)
        real = os.path.getsize(full)
        grand += real
        print(f"  {name:16s} {real / 1024 / 1024:8.1f} MB")
    print(f"  合计 {grand / 1024 / 1024 / 1024:.2f} GB")

    with open(os.path.join(OUT, "volumes.txt"), "w") as f:
        for name, _ in manifest:
            f.write(name + "\n")


if __name__ == "__main__":
    main()
