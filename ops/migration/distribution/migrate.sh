#!/bin/sh
# exec 保留 Java 退出状态和当前工作目录；相对导出路径以调用者所在目录为准。
set -eu
here=$(CDPATH='' cd -P -- "$(dirname -- "$0")" && pwd)
if [ -n "${JAVA_HOME:-}" ]; then java="$JAVA_HOME/bin/java"; else java=$(command -v java || :); fi
[ -n "$java" ] && [ -x "$java" ] || { echo '需要 Java 17 或更高版本，请检查 JAVA_HOME 或 PATH。' >&2; exit 1; }
version=$("$java" -version 2>&1) || { echo 'Java 运行环境不可用。' >&2; exit 1; }
major=$(printf '%s\n' "$version" | sed -n 's/.* version "\([0-9][0-9]*\).*/\1/p' | head -n 1)
[ "${major:-0}" -ge 17 ] || { echo '迁移作业需要 Java 17 或更高版本。' >&2; exit 1; }
[ -f "$here/migration.jar" ] || { echo '迁移脚本同目录缺少 migration.jar。' >&2; exit 1; }
if [ "$#" -eq 0 ]; then set -- migrate; fi
exec "$java" -jar "$here/migration.jar" "$@"
