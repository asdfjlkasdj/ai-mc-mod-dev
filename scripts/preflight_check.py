# -*- coding: utf-8 -*-
"""网易我的世界中国版 PE Add-on 打包前静态体检。

用法:
    python preflight_check.py <project_root>

检查项:
- 恰好 1 个行为包 + 1 个资源包，manifest 可解析，min_engine_version >= [1,18,0]；
- 行为包含 entities/ 目录；资源包含 textures/ 或 shader/ 目录；
- 所有路径仅含 ASCII 安全字符；无 __pycache__ / .pyc / 系统杂物；
- 所有 JSON 文件可按 UTF-8 解析；
- 脚本中无 import os / from os import；全局搜索遗留别名的提示；
- Python 语法检查：优先用 Python 2.7（若环境存在 D:\\Python2.7.13\\python.exe 或 PATH 中 python2），
  否则用当前 Python 3 做 compile 检查（仅兜底，不能完全替代 Python 2.7 检查）。
"""

from __future__ import print_function

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/\-]+$")
SKIP_DIRS = {"__pycache__", ".git", ".idea", ".vscode"}
SKIP_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
OS_IMPORT_RE = re.compile(r"^\s*(import\s+os\b|from\s+os\s+import\b)", re.MULTILINE)

DEFAULT_PY2_CANDIDATES = [
    r"D:\Python2.7.13\python.exe",
]


class Report(object):
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.checked = {"json": 0, "py": 0, "files": 0}

    def error(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)


def read_json(path, report):
    try:
        with open(path, "rb") as f:
            return json.loads(f.read().decode("utf-8-sig"))
    except Exception as exc:
        report.error("JSON 解析失败: %s (%s)" % (path, exc))
        return None


def find_packs(project_root, report):
    behavior, resource = [], []
    for name in sorted(os.listdir(project_root)):
        full = os.path.join(project_root, name)
        manifest_path = os.path.join(full, "manifest.json")
        if not os.path.isdir(full) or not os.path.isfile(manifest_path):
            continue
        data = read_json(manifest_path, report)
        if not data:
            continue
        modules = data.get("modules") or []
        mtype = modules[0].get("type") if modules and isinstance(modules[0], dict) else None
        if mtype == "data":
            behavior.append(full)
        elif mtype == "resources":
            resource.append(full)
    if len(behavior) != 1 or len(resource) != 1:
        report.error("需要恰好 1 个行为包(data)和 1 个资源包(resources)，实际 behavior=%d resource=%d"
                     % (len(behavior), len(resource)))
    return behavior, resource


def check_manifest(pack_dir, report):
    manifest_path = os.path.join(pack_dir, "manifest.json")
    data = read_json(manifest_path, report)
    if not data:
        return
    version = data.get("header", {}).get("version")
    if not isinstance(version, list) or len(version) < 3:
        report.error("%s: header.version 缺失或格式错误" % manifest_path)
    mev = data.get("header", {}).get("min_engine_version")
    if not isinstance(mev, list) or len(mev) < 3:
        report.error("%s: 缺少 min_engine_version（需 >= [1,18,0]）" % manifest_path)
    else:
        if tuple(mev[:3]) < (1, 18, 0):
            report.error("%s: min_engine_version=%s 低于 [1,18,0]（审核错误码 37）" % (manifest_path, mev))
    header_uuid = data.get("header", {}).get("uuid")
    if not header_uuid:
        report.error("%s: header.uuid 缺失" % manifest_path)
    for mod in data.get("modules") or []:
        if not mod.get("uuid"):
            report.error("%s: modules 中缺少 uuid" % manifest_path)
        if not mod.get("version"):
            report.error("%s: modules 中缺少 version" % manifest_path)


def walk_pack(pack_dir, report):
    for root, dirs, files in os.walk(pack_dir):
        for d in list(dirs):
            if d in SKIP_DIRS:
                report.error("存在应排除的缓存目录: %s" % os.path.join(root, d))
                dirs.remove(d)
        for name in files:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, pack_dir).replace(os.sep, "/")
            if name in SKIP_FILES or name.endswith((".pyc", ".pyo")):
                report.error("存在应排除的杂物/字节码文件: %s" % full)
            if not SAFE_PATH_RE.match(rel):
                report.error("路径含中文/空格/特殊符号（审核错误码 16）: %s" % full)
            else:
                report.checked["files"] += 1
            if name.lower().endswith(".json"):
                read_json(full, report)
                report.checked["json"] += 1
            if name.endswith(".py"):
                check_py_source(full, report)


def check_py_source(path, report):
    report.checked["py"] += 1
    with open(path, "rb") as f:
        raw = f.read()
    try:
        text = raw.decode("utf-8")
    except Exception:
        text = raw.decode("utf-8", "replace")
        report.error("Python 文件不是 UTF-8 编码: %s" % path)
    if OS_IMPORT_RE.search(text):
        report.error("使用了平台禁用模块 os（审核错误码 18）: %s" % path)


def find_python2():
    for cand in DEFAULT_PY2_CANDIDATES:
        if os.path.isfile(cand):
            return cand
    for cmd in ("python2", "python2.7"):
        found = shutil.which(cmd) if hasattr(shutil, "which") else None
        if found:
            return found
    return None


def compile_python3(path, report):
    try:
        with open(path, "rb") as f:
            compile(f.read(), path, "exec")
    except SyntaxError as exc:
        report.error("Python 3 语法检查失败: %s: %s" % (path, exc))


def compile_all_with_python(paths, py_exe, label, report):
    """把待检查文件列表交给指定解释器编译，不写入 .pyc 到工程。"""
    fd, temp_json = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    temp_script = None
    try:
        with open(temp_json, "w") as f:
            json.dump(paths, f)
        code = (
            "import json, sys\n"
            "paths = json.load(open(sys.argv[1]))\n"
            "bad = 0\n"
            "for p in paths:\n"
            "    try:\n"
            "        src = open(p, 'rb').read()\n"
            "        compile(src, p, 'exec')\n"
            "    except Exception as e:\n"
            "        bad += 1\n"
            "        sys.stdout.write('FAIL ' + p + ': ' + str(e) + '\\n')\n"
            "sys.exit(1 if bad else 0)\n"
        )
        fd, temp_script = tempfile.mkstemp(suffix=".py")
        os.close(fd)
        with open(temp_script, "w") as f:
            f.write(code)
        proc = subprocess.Popen([py_exe, temp_script, temp_json], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out, _ = proc.communicate()
        text = out.decode("utf-8", "replace") if isinstance(out, bytes) else str(out)
        if proc.returncode != 0:
            for line in text.splitlines():
                if line.startswith("FAIL "):
                    report.error("%s 编译失败: %s" % (label, line[5:]))
            if not text.strip():
                report.error("%s 编译失败（无输出）" % label)
    finally:
        for tmp in (temp_json, temp_script):
            if tmp and os.path.isfile(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass


def check_enchants_parity(behavior_dirs, resource_dirs, report):
    b = os.path.join(behavior_dirs[0], "netease_enchants")
    r = os.path.join(resource_dirs[0], "netease_enchants")
    if not (os.path.isdir(b) and os.path.isdir(r)):
        return
    b_names = set(n for n in os.listdir(b) if n.endswith(".json"))
    r_names = set(n for n in os.listdir(r) if n.endswith(".json"))
    only_b = sorted(b_names - r_names)
    only_r = sorted(r_names - b_names)
    if only_b or only_r:
        report.error("附魔 JSON 双包不一致: 仅行为包=%s; 仅资源包=%s" % (only_b, only_r))


def main(argv):
    if len(argv) < 2:
        print("用法: python preflight_check.py <project_root>")
        return 2
    project_root = os.path.abspath(argv[1])
    if not os.path.isdir(project_root):
        print("错误: 工程目录不存在: %s" % project_root)
        return 2

    report = Report()
    behavior, resource = find_packs(project_root, report)

    for pack in behavior + resource:
        top = os.path.basename(pack)
        if not SAFE_PATH_RE.match(top):
            report.error("包文件夹名含中文/特殊符号: %s" % top)
        check_manifest(pack, report)

    if behavior:
        if not os.path.isdir(os.path.join(behavior[0], "entities")):
            report.error("行为包缺少 entities/ 目录（审核错误码 24）: %s" % behavior[0])
    if resource:
        rp = resource[0]
        if not (os.path.isdir(os.path.join(rp, "textures")) or os.path.isdir(os.path.join(rp, "shader"))):
            report.error("资源包缺少 textures/ 或 shader/ 目录（审核错误码 24）: %s" % rp)
        lang = os.path.join(rp, "texts", "zh_CN.lang")
        if not os.path.isfile(lang):
            report.warn("资源包没有 texts/zh_CN.lang，确认是否用其他语言文件")
        ui_defs = os.path.join(rp, "ui", "_ui_defs.json")
        if os.path.isdir(os.path.join(rp, "ui")) and not os.path.isfile(ui_defs):
            report.warn("资源包有 ui/ 但缺少 ui/_ui_defs.json，自制 UI 不会自动注册")

    py_files = []
    for pack in behavior + resource:
        walk_pack(pack, report)
    for pack in behavior + resource:
        for root, dirs, files in os.walk(pack):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for name in files:
                if name.endswith(".py"):
                    py_files.append(os.path.join(root, name))

    py2 = find_python2()
    if py_files:
        if py2:
            compile_all_with_python(py_files, py2, "Python 2.7", report)
        else:
            report.warn("未找到 Python 2.7，仅用当前 Python 3 做语法检查；平台按 Python 2.7 审核，建议安装 Python 2.7 复检")
            for path in py_files:
                compile_python3(path, report)

    if behavior and resource:
        check_enchants_parity(behavior, resource, report)

    # 顶层无关文件提醒
    allowed_tops = set(os.path.basename(p) for p in behavior + resource)
    for name in sorted(os.listdir(project_root)):
        full = os.path.join(project_root, name)
        if os.path.isdir(full) and name not in allowed_tops and os.path.isfile(os.path.join(full, "manifest.json")):
            report.warn("工程根目录还存在另一个含 manifest 的文件夹，确认是否要一起打包: %s" % name)

    print("检查文件数: %d（JSON %d, Python %d）" % (report.checked["files"], report.checked["json"], report.checked["py"]))
    for w in report.warnings:
        print("[WARN] %s" % w)
    if report.errors:
        for e in report.errors:
            print("[ERROR] %s" % e)
        print("结果: 未通过，共 %d 个错误" % len(report.errors))
        return 1
    print("结果: 通过，可以打包")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))