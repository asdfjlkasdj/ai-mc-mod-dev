# -*- coding: utf-8 -*-
"""把网易我的世界中国版 PE Add-on 工程打成可上传 zip。

用法:
    python package_addon.py <project_root> [output.zip]

规则:
- zip 顶层只包含行为包文件夹和资源包文件夹；
- 自动识别含 manifest.json 的包类型（data=行为包, resources=资源包）；
- 显式写入所有目录条目（包括空的 entities/），避免审核错误码 24；
- 过滤 __pycache__ / .pyc / 系统杂物；
- 拒绝任何中文、空格或特殊符号路径（审核错误码 16）；
- 写完后用 zipfile.testzip() 校验。
"""

from __future__ import print_function

import json
import os
import re
import sys
import zipfile

SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")
SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode"}
SKIP_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
SKIP_SUFFIXES = (".pyc", ".pyo")
FIXED_DATE = (2020, 1, 1, 0, 0, 0)


def read_manifest(pack_dir):
    manifest_path = os.path.join(pack_dir, "manifest.json")
    with open(manifest_path, "rb") as f:
        data = json.loads(f.read().decode("utf-8-sig"))
    return data


def pack_type(manifest):
    modules = manifest.get("modules") or []
    if modules and isinstance(modules[0], dict):
        return modules[0].get("type")
    return None


def find_packs(project_root):
    behavior = []
    resource = []
    for name in sorted(os.listdir(project_root)):
        full = os.path.join(project_root, name)
        if not os.path.isdir(full):
            continue
        manifest_path = os.path.join(full, "manifest.json")
        if not os.path.isfile(manifest_path):
            continue
        try:
            mtype = pack_type(read_manifest(full))
        except Exception as exc:
            raise SystemExit("manifest.json 解析失败: %s (%s)" % (manifest_path, exc))
        if mtype == "data":
            behavior.append(full)
        elif mtype == "resources":
            resource.append(full)
    return behavior, resource


def is_safe(path):
    return bool(SAFE_PATH_RE.match(path))


def should_skip_file(filename):
    if filename in SKIP_FILES:
        return True
    return filename.endswith(SKIP_SUFFIXES)


def add_dir_entry(zf, arcname):
    if not arcname.endswith("/"):
        arcname += "/"
    info = zipfile.ZipInfo(arcname, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_STORED
    info.external_attr = 0o40775 << 16
    zf.writestr(info, b"")


def iter_pack_entries(pack_dir):
    """按稳定顺序产出 (arc_dir, arc_file, abs_dir, abs_file)。"""
    for root, dirs, files in os.walk(pack_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        files = sorted(f for f in files if not should_skip_file(f))
        rel_root = os.path.relpath(root, pack_dir)
        if rel_root == ".":
            rel_root = ""
        yield rel_root.replace(os.sep, "/"), files, root


def main(argv):
    if len(argv) < 2:
        print("用法: python package_addon.py <project_root> [output.zip]")
        return 2
    project_root = os.path.abspath(argv[1])
    if not os.path.isdir(project_root):
        print("错误: 工程目录不存在: %s" % project_root)
        return 2
    output = os.path.abspath(argv[2]) if len(argv) >= 3 else os.path.join(project_root, "release_mod.zip")

    behavior, resource = find_packs(project_root)
    if len(behavior) != 1 or len(resource) != 1:
        print("错误: 需要恰好 1 个行为包(data)和 1 个资源包(resources)，实际找到 behavior=%d resource=%d"
              % (len(behavior), len(resource)))
        return 1
    packs = [behavior[0], resource[0]]

    for pack in packs:
        top = os.path.basename(pack)
        if not is_safe(top):
            print("错误: 包文件夹名含中文或特殊符号: %s" % top)
            return 1

    entries = []
    bad_paths = []
    for pack in packs:
        top = os.path.basename(pack)
        for rel_root, files, abs_root in iter_pack_entries(pack):
            arc_dir = top + ("/" + rel_root if rel_root else "") + "/"
            if not is_safe(arc_dir):
                bad_paths.append(arc_dir)
            entries.append(("dir", arc_dir, None))
            for filename in files:
                abs_file = os.path.join(abs_root, filename)
                arc_file = arc_dir + filename
                if not is_safe(arc_file):
                    bad_paths.append(arc_file)
                entries.append(("file", arc_file, abs_file))

    if bad_paths:
        print("错误: 以下路径含中文/空格/特殊符号，请先改成 ASCII 安全名字:")
        for p in bad_paths:
            print("  - %s" % p)
        return 1

    out_dir = os.path.dirname(output)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)

    file_count = 0
    dir_count = 0
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as zf:
        for kind, arcname, abs_file in entries:
            if kind == "dir":
                add_dir_entry(zf, arcname)
                dir_count += 1
            else:
                info = zipfile.ZipInfo(arcname, date_time=FIXED_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                with open(abs_file, "rb") as f:
                    zf.writestr(info, f.read())
                file_count += 1

    with zipfile.ZipFile(output, "r") as zf:
        bad = zf.testzip()
        names = zf.namelist()
    if bad is not None:
        print("错误: zip 校验失败，损坏条目: %s" % bad)
        return 1

    top_dirs = sorted(set(n.split("/", 1)[0] for n in names if "/" in n))
    print("打包完成: %s" % output)
    print("顶层文件夹: %s" % ", ".join(top_dirs))
    print("条目数: %d (文件 %d, 目录 %d)，大小 %.1f KB" % (len(names), file_count, dir_count, os.path.getsize(output) / 1024.0))
    for required in (os.path.basename(behavior[0]) + "/entities/",
                     os.path.basename(behavior[0]) + "/manifest.json",
                     os.path.basename(resource[0]) + "/manifest.json"):
        if required not in names:
            print("警告: zip 中缺少关键条目 %s" % required)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))