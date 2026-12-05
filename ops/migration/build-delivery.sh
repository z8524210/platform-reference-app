#!/bin/sh
# 研发侧在全新的 Maven 输出目录组装，避免历史 profile 和测试资源串入客户包。
set -eu
here=$(CDPATH='' cd -P -- "$(dirname -- "$0")" && pwd)
mode=${1:-application}
if [ "$#" -gt 0 ]; then shift; fi
case "$mode" in
    application) name=migration ;;
    user-verification) name=user-verification ;;
    *) echo '用法：build-delivery.sh [application|user-verification] [新输出目录] [-- Maven 参数...]' >&2; exit 2 ;;
esac
out="$here/target/delivery/$name"
if [ "$#" -gt 0 ] && [ "$1" != -- ]; then out=$1; shift; fi
if [ "$#" -gt 0 ]; then
    [ "$1" = -- ] || { echo 'Maven 参数请放在 -- 之后' >&2; exit 2; }
    shift
fi
[ ! -e "$out" ] && [ ! -L "$out" ] || { echo '交付目录已存在，请指定新目录' >&2; exit 1; }
work=$(mktemp -d "${TMPDIR:-/tmp}/reference-migration.XXXXXXXX")
# macOS 的 /tmp 和 /var 可能是链接；导出冒烟检查使用实际目录。
work=$(CDPATH='' cd -P -- "$work" && pwd)
trap 'rm -rf -- "$work"' 0
if [ "$mode" = user-verification ]; then set -- "$@" -Puser-verification; fi
# 两段 Maven 调用之间核验薄 JAR 和所有实际依赖，合并前保留来源边界。
set -- -B -f "$here/pom.xml" "$@" "-Dmigration.build.directory=$work"
mvn "$@" package
python3 "$here/build/prepare_resources.py" "$here/plans/$mode.properties" "$work"
mvn "$@" jar:jar shade:shade
# 运行实际交付 JAR，复用运行端的清单完整性和 Flyway 版本语义进行离线验包。
java=${JAVA_HOME:+$JAVA_HOME/bin/}java
"$java" -jar "$work/executable/migration.jar" export --output "$work/checked-sql"
# 只复制此次构建的交付文件，避免复制配置、临时凭据或源码。
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
cp -- "$work/executable/migration.jar" "$here/distribution/README.md" "$here/distribution/THIRD-PARTY-NOTICES.txt" \
    "$here/distribution/migration.properties.example" "$here/distribution/migrate.sh" "$out/"
chmod 755 "$out/migrate.sh"
echo "迁移交付目录：$out"
