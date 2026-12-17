"""Wwise 简体中文社区补丁。只处理用户已安装的、已核验版本的独立副本。"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

BUILDS = {
    "2024": ("2024.1.19.9223", "fd799bfee1e69c0aa555ce54ea5ddaebd35665a24e01321b14db8a11d88cbdfa"),
    "2026": ("2026.1.5.9357", "7a3ea22c2d42efbda5d81f8273a0eb658ba367292773a8eb32db1990cf89a858"),
}
EXE = Path("Authoring/x64/Release/bin/Wwise.exe")
ENTRY = "install-entry.json"
MARKER = ".wwise-zh-cn.json"
KNOWN = Path(os.environ.get("APPDATA", ".")) / "WwiseLauncher/Json/knownInstalls.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text("utf-8-sig"))


def dump(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def version(root):
    meta = load(root / ENTRY)["bundle"]
    if meta["type"] != "wwise" or not meta.get("id", "").startswith("wwise."):
        return ""
    v = meta["version"]
    return ".".join(str(v[k]) for k in ("year", "major", "minor", "build"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def originals(root, year):
    v, digest = BUILDS[year]
    require(version(root) == v, f"版本不符。需要 {v}，检测到 {version(root)}")
    require((root / EXE).is_file(), f"未找到 {root / EXE}")
    require(sha(root / EXE) == digest, "Wwise.exe 与已验证的英文原版不符。请先检查版本及现有汉化。")
    require(not (root / MARKER).exists(), "来源已是汉化副本。")


def known_paths(data):
    paths = json.loads(data.decode("utf-8-sig"))
    require(isinstance(paths, list) and all(isinstance(x, str) for x in paths),
            "Launcher 安装列表格式未知，已停止。")
    return paths


def registered():
    if not KNOWN.is_file():
        return
    for raw in known_paths(KNOWN.read_bytes()):
        root = Path(raw)
        try:
            ver = version(root)
        except (KeyError, OSError, ValueError, TypeError):
            continue
        if ver:
            yield ver, root


def status():
    rows = list(registered())
    if not rows:
        print("未找到 Launcher 登记的 Wwise。可用 --source 指定原版根目录并加 --standalone。")
    for v, root in rows:
        year = v.split(".")[0]
        if (root / MARKER).is_file():
            kind = "中文副本"
        elif (root / ".wwise-cn-copy").exists():
            kind = "已有其他汉化，保留不动"
        elif year not in BUILDS or BUILDS[year][0] != v:
            kind = "暂不支持"
        elif not (root / EXE).is_file() or sha(root / EXE) != BUILDS[year][1]:
            kind = "原版未通过校验"
        else:
            kind = "原版，可安装"
        print(f"{v}  {kind}  {root}")


def pick(year, explicit):
    if explicit:
        return Path(explicit).expanduser().resolve(strict=True)
    found = [root for v, root in registered() if v == BUILDS[year][0] and (root / EXE).is_file()]
    require(len(found) == 1, "没有找到唯一的匹配版本。请用 --source 或 --target 指定安装根目录。")
    return found[0].resolve(strict=True)


def launcher_closed():
    tasklist = Path(os.environ["SystemRoot"]) / "System32/tasklist.exe"
    result = subprocess.run([str(tasklist), "/FO", "CSV", "/NH"], check=True, capture_output=True)
    running = {row[0].lower() for row in csv.reader(result.stdout.decode("latin-1").splitlines()) if row}
    require(not running.intersection({"wwise launcher.exe", "wwise.exe", "wwiseconsole.exe"}),
            "请先保存工程，退出 Wwise、WwiseConsole 和 Audiokinetic Launcher。")


def changed(data, old, new):
    items = known_paths(data)
    matches = [i for i, item in enumerate(items) if Path(item).resolve() == old]
    require(len(matches) == 1, f"Launcher 没有唯一登记 {old}，未更改配置。")
    require(not any(Path(x).resolve() == new for x in items), "目标已在 Launcher 中登记。")
    items[matches[0]] = str(new)
    return (json.dumps(items, indent=4, ensure_ascii=False) + "\n").encode("utf-8")


def switch(old, new):
    launcher_closed()
    before = KNOWN.read_bytes()
    after = changed(before, old, new)
    backup = KNOWN.parent / "wwise-zh-cn-backups" / (uuid.uuid4().hex + ".json")
    backup.parent.mkdir(exist_ok=True)
    with backup.open("xb") as file:
        file.write(before)
    with tempfile.NamedTemporaryFile(dir=KNOWN.parent, delete=False) as file:
        file.write(after)
        tmp = Path(file.name)
    try:
        require(KNOWN.read_bytes() == before, "Launcher 配置已发生变化，请关闭后重试。")
        os.replace(tmp, KNOWN)
    finally:
        tmp.unlink(missing_ok=True)
    require(KNOWN.read_bytes() == after, f"请检查 Launcher 配置。原文件备份在 {backup}")
    print(f"Launcher 当前入口  {new}\n配置备份  {backup}")


def inspect_source(source):
    size = 0
    for root, dirs, files in os.walk(source, onerror=raise_error):
        for name in dirs + files:
            item = Path(root) / name
            info = item.lstat()
            require(not info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                    f"安装目录含链接或重解析点，请改用独立的原版安装。{item}")
            if stat.S_ISREG(info.st_mode):
                size += info.st_size
    return size


def raise_error(error):
    raise error


def layout(source, target, year):
    originals(source, year)
    require(not target.exists() and not target.is_symlink(), f"目标已存在，不会覆盖。{target}")
    require(not target.is_relative_to(source) and not source.is_relative_to(target), "原版与副本路径不能嵌套。")
    require(not target.is_relative_to(Path(__file__).resolve().parent), "请把副本放在仓库目录以外。")
    size = inspect_source(source)
    ancestor = next(p for p in target.parents if p.exists())
    free = shutil.disk_usage(ancestor).free
    print(f"版本  {BUILDS[year][0]}\n来源  {source}\n目标  {target}")
    print(f"副本预计占用 {size / 2**30:.2f} GiB，目标盘可用 {free / 2**30:.2f} GiB")
    require(free > size + 128 * 2**20, "目标盘空间不足，请用 --target 选择其他盘。")


def build(source, target, year):
    import engine
    v = BUILDS[year][0]
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.with_name(".wwise-zh-build-" + uuid.uuid4().hex[:10])
    print(f"正在复制原版并构建到临时目录  {stage}", flush=True)
    shutil.copytree(source, stage)
    stats = engine.apply(source, stage, v)
    entry = load(stage / ENTRY)
    for item in [entry, *entry.get("children", [])]:
        if item is entry or Path(item.get("targetDir", "")).resolve() == source:
            item["targetDir"] = str(target)
    dump(stage / ENTRY, entry)
    require(version(stage) == v and sha(stage / EXE) != BUILDS[year][1], "副本未通过构建校验。")
    originals(source, year)
    dump(stage / MARKER, {"source": str(source), "version": v, "stats": stats, "exe": sha(stage / EXE)})
    stage.rename(target)
    print(f"构建完成  {target / EXE}")


def check_copy(target, year):
    require((target / MARKER).is_file(), "未检测到本工具生成的副本。已有安装保持原样。")
    state = load(target / MARKER)
    require(state["version"] == version(target) == BUILDS[year][0], "副本版本不符。")
    require(sha(target / EXE) == state["exe"], "中文副本已变更，请检查安装。")
    return Path(state["source"]).resolve(strict=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("status", help="查看 Launcher 版本和安装路径")
    for action in ("plan", "install", "activate", "restore"):
        cmd = sub.add_parser(action)
        cmd.add_argument("year", choices=BUILDS)
        cmd.add_argument("--target", type=Path, help="中文副本根目录")
        if action in ("plan", "install"):
            cmd.add_argument("--source", type=Path, help="英文原版根目录")
            cmd.add_argument("--standalone", action="store_true", help="只建副本，不改 Launcher")
    args = parser.parse_args()
    require(os.name == "nt" and sys.maxsize > 2**32 and sys.version_info >= (3, 10),
            "需要 Windows x64 和 64 位 Python 3.10 或更新版本。")
    if args.action == "status":
        status()
        return
    year = args.year
    if args.action in ("restore", "activate"):
        if args.action == "activate":
            require(args.target, "请指定 --target 中文副本目录。")
        target = pick(year, args.target)
        source = check_copy(target, year)
        originals(source, year)
        if args.action == "activate":
            switch(source, target)
        else:
            switch(target, source)
        return
    source = pick(year, args.source)
    require(not (source / MARKER).exists(), "已安装中文副本。恢复英文请用 restore。")
    require(not (source / ".wwise-cn-copy").exists(), "检测到其他汉化版本，已保留。请指定英文原版并用 --standalone。")
    target = (args.target or source.with_name("Wwise-zh-CN-" + BUILDS[year][0])).expanduser().resolve()
    layout(source, target, year)
    if not args.standalone:
        changed(KNOWN.read_bytes(), source, target)
    print("仅生成独立副本" if args.standalone else "成功后将备份并切换 Launcher 的当前版本入口")
    if args.action == "plan":
        return
    if not args.standalone:
        launcher_closed()
    build(source, target, year)
    if not args.standalone:
        switch(source, target)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"操作未完成。{error}")
