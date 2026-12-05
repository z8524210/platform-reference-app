#!/bin/sh
# 从脚本位置定位实现；配置文件参数以调用目录为准。
set -eu
command -v python3 >/dev/null 2>&1 || { echo '需要 Python 3.8 或更高版本' >&2; exit 2; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo '需要 Python 3.8 或更高版本' >&2; exit 2; }
here=$(CDPATH='' cd -P -- "$(dirname -- "$0")" && pwd)
exec python3 -B "$here/build/export_sql.py" "$@"
