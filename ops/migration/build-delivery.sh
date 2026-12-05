#!/bin/sh
# 构建期使用 Maven 原始制品。候选与正式审批锁分开，客户运行阶段只需要 Java。
set -eu
here=$(CDPATH='' cd -P -- "$(dirname -- "$0")" && pwd)
action=build
if [ "${1:-}" = plan ]; then action=plan; shift; fi
mode=application
if [ "$#" -gt 0 ] && [ "$1" != -- ]; then mode=$1; shift; fi
case "$mode" in
    application) name=migration; assembly="$here/../../server" ;;
    user-verification) name=$mode; assembly='' ;;
    # 其余测试装配由受版本控制的项目名映射定位，可新增客户测试模块而不改构建脚本。
    ''|*[!a-z0-9-]*) echo '迁移模式名称无效' >&2; exit 2 ;;
    *)
        mapping="$here/src/test/fixtures/$mode.project"
        [ -f "$mapping" ] || { echo '缺少对应测试装配，正式应用请使用 application' >&2; exit 2; }
        fixture=$(cat "$mapping")
        case "$fixture" in ''|*[!a-z0-9-]*) echo '测试项目须为 fixtures 下的单个目录名' >&2; exit 2 ;; esac
        name=$mode; assembly="$here/src/test/fixtures/$fixture" ;;
esac
if [ "$action" = plan ]; then out="$here/target/plans/$mode.candidate.properties"; else out="$here/target/delivery/$name"; fi
if [ "$#" -gt 0 ] && [ "$1" != -- ]; then out=$1; shift; fi
if [ "$#" -gt 0 ]; then
    [ "$1" = -- ] || { echo 'Maven 参数请放在 -- 之后' >&2; exit 2; }
    shift
fi
[ ! -e "$out" ] && [ ! -L "$out" ] || { echo '输出已存在，请另选新路径' >&2; exit 1; }
work=$(mktemp -d "${TMPDIR:-/tmp}/reference-migration.XXXXXXXX")
work=$(CDPATH='' cd -P -- "$work" && pwd)
trap 'rm -rf -- "$work"' 0
if [ -n "$assembly" ]; then
    # 从同一客户工程的 POM 和源码生成独立薄 JAR，保留真正生效的资源处理、Maven 依赖与坐标。
    # 在新的工程副本中构建，避免污染 server 的开发 target 或把 Boot 嵌套 JAR 当作 SQL 输入。
    # 连同应用目录内的自定义 Maven 资源目录和构建文件一起复制，避免只复制 src 而漏掉正式 SQL。
    python3 -c 'import shutil, sys
shutil.copytree(sys.argv[1], sys.argv[2], symlinks=True, ignore=shutil.ignore_patterns("target", ".git"))' \
        "$assembly" "$work/application"
    mvn -B -f "$work/application/pom.xml" "$@" -Dmaven.test.skip=true -Dspring-boot.repackage.skip=true package \
        org.apache.maven.plugins:maven-dependency-plugin:3.8.1:list -DincludeScope=runtime \
        -DoutputAbsoluteArtifactFilename=true "-DoutputFile=$work/application/resolved.txt"
else
    set -- "$@" -Puser-verification
fi
set -- -B -f "$here/pom.xml" "$@" "-Dmigration.build.directory=$work"
mvn "$@" package
python3 "$here/build/prepare_resources.py" "$action" "$here/plans/$mode.properties" "$work" "$out"
if [ "$action" = plan ]; then exit 0; fi
mvn "$@" jar:jar shade:shade
java=${JAVA_HOME:+$JAVA_HOME/bin/}java
"$java" -jar "$work/executable/migration.jar" export --output "$work/checked-sql"
mkdir -p -- "$(dirname -- "$out")"
mkdir -- "$out"
cp -- "$work/executable/migration.jar" "$here/distribution/README.md" "$here/distribution/THIRD-PARTY-NOTICES.txt" \
    "$here/distribution/migration.properties.example" "$here/distribution/migrate.sh" "$out/"
chmod 755 "$out/migrate.sh"
echo "迁移交付目录：$out"
