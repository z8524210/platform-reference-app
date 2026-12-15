#!/bin/bash
# macOS 可双击运行。项目定位以脚本为准，输出和临时文件均位于项目之外。
set -eu
if ! command -v python3 >/dev/null 2>&1; then
    echo "打包需要 Python 3.8 或更新版本。" >&2
    exit 1
fi
exec python3 - "$0" "$@" <<'PY'
import argparse
import os
import sys
import tempfile
from pathlib import Path
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

PROJECT = "platform-reference-app"
SKIP_DIRS = {
    ".git", ".idea", ".vscode", ".settings", "__MACOSX", "__pycache__",
    "node_modules", ".vite", ".pnpm-store", "dist", "target", "logs", "coverage",
    ".secrets", ".local", "runtime", "mysql-data", "file-storage", "sql-export",
}
OUTPUT_NAMES = {f"{PROJECT}-clean.zip", f"{PROJECT}-full.zip"}


def raise_walk_error(error):
    # 无法读取某个子目录时中止，防止把缺件的归档当成成功结果。
    raise error


def excluded(name, relative=None):
    # 仅打包源码约定位置的公开模块契约；同名部署连接配置继续排除。
    if relative and relative.parts[-6:] == ("src", "main", "resources", "META-INF", "platform", "migration.properties"):
        return False
    if name.startswith(".env.") and name.endswith(".example"):
        return False
    if name == "approval.properties":
        return True
    if name.startswith("application-local.") and not name.startswith("application-local.example."):
        return True
    return (name in {".DS_Store", ".git", ".env", ".classpath", ".project", "migration.properties"} or name.startswith(".env.")
            or name.endswith((".pyc", ".pyo", ".pyd", ".log", ".p12", ".pfx", ".jks", ".pem", ".pk8", ".key",
                              ".pid", ".tmp", ".swp", ".iml", ".tsbuildinfo", ".local", "~")))


def pack(root, archive, full):
    for directory, dirs, files in os.walk(root, onerror=raise_walk_error):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not excluded(d))
        for name in dirs:
            if (base / name).is_symlink():
                raise ValueError(f"请核对目录符号链接：{(base / name).relative_to(root)}")
        archive.write(base, str(Path(PROJECT) / base.relative_to(root)))
        for name in sorted(files):
            path = base / name
            rel = path.relative_to(root)
            if excluded(name, rel) or (base == root and name in OUTPUT_NAMES):
                continue
            if not full and rel.parts[0] == "docs" and path.suffix.lower() == ".zip":
                print(f"日常包省略文档附件：{rel}")
                continue
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"请核对非常规输入文件：{rel}")
            archive.write(path, str(Path(PROJECT) / rel))


def main():
    parser = argparse.ArgumentParser(prog="zip_pakage.command", description="打包 L3 项目供评审")
    parser.add_argument("--full", action="store_true", help="同时携带 docs 下的 ZIP 附件")
    parser.add_argument("--output-dir", type=Path, help="源外输出目录，默认项目父目录")
    args = parser.parse_args(sys.argv[2:])
    root = Path(sys.argv[1]).resolve().parent
    if not all((root / name).is_file() for name in ("README.md", "AGENTS.md", "docs/architecture.md")):
        raise ValueError("请从 L3 项目根目录中的 zip_pakage.command 启动。")
    output = args.output_dir.resolve() if args.output_dir else root.parent
    if output == root or root in output.parents:
        raise ValueError("输出目录必须位于项目之外。")
    output.mkdir(parents=True, exist_ok=True)
    target = output / (PROJECT + ("-full.zip" if args.full else "-clean.zip"))
    # 临时文件与目标在同一文件系统，校验成功才原子替换上一次同模式的包。
    published = False
    try:
        with tempfile.TemporaryDirectory(prefix=".l3-pack-", dir=output) as work:
            temporary = Path(work) / target.name
            with ZipFile(temporary, "w", compression=ZIP_DEFLATED) as archive:
                pack(root, archive, args.full)
            with ZipFile(temporary) as archive:
                bad = archive.testzip()
                if bad is not None:
                    raise BadZipFile(f"条目校验失败：{bad}")
            os.replace(temporary, target)
            published = True
        print(f"{target}  {target.stat().st_size} 字节", flush=True)
    except (OSError, UnicodeError):
        if published:
            raise SystemExit("压缩包已发布，清理或回执失败。请先核对目标文件及摘要，勿直接覆盖重跑。") from None
        raise



if sys.version_info < (3, 8):
    sys.exit("打包需要 Python 3.8 或更新版本。")
try:
    main()
except (OSError, ValueError, BadZipFile) as error:
    sys.exit(f"打包失败：{error}")
PY
