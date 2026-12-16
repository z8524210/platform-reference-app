# 检索专项复验

[联合验收](README.md) · [结果摘录](checks.txt) · [两仓输入差异清单](changes.sha256)

## 环境与起点

从工作区根目录核对差异。下列命令中的 WORK 为同级放置三仓的隔离工作区，含本批未提交的源码和脚本，排除本机配置、凭据及旧构建输出。先核对实际修订和差异。下次如有新改动，重新建立对应清单。设置每套 JDK 的 JAVA_HOME 及 PATH，分别使用独立的 B、REPO。B 是新建的受限临时目录，REPO 是只含第三方依赖的 Maven 缓存副本，移出副本内原有的 com/platform。不要用日常仓库作为输出目录。

```sh
set -eu
umask 077
cd "$WORK"
shasum -a 256 -c platform-reference-app/docs/evidence/search/changes.sha256
cd platform-parent
mvn -B -o -fae "-Dmaven.repo.local=$REPO" clean install
PYTHONPATH="$PWD/tools" python3 -B - "$REPO" "$JAVA_HOME/bin/java" <<'PY'
from pathlib import Path
from sys import argv
from t10_support import seal_candidate, verify_candidate
repo = Path(argv[1])
seal_candidate(Path.cwd(), repo, Path(argv[2]))
verify_candidate(repo)
PY
python3 -Bu tools/verify-permission.py --candidate-repo "$REPO" --evidence-dir "$B/permission" -- -o
python3 -Bu tools/verify-l2.py --candidate-repo "$REPO" --evidence-dir "$B/arch" -- -s "$SETTINGS" -ntp
```

本批构建使用隔离的相同源码副本，封存前比对工作树的 469 项平台输入。SETTINGS 指本批临时 Maven 设置，架构检查通过 HTTPS Maven Central 解析原定版本。离线命令要求提前准备本次依赖。对照 [架构脚本](../../../../platform-parent/tools/verify-l2.py)和 [Permission 脚本](../../../../platform-parent/tools/verify-permission.py)核对预期失败、实际客户及清理结果。两次架构日志内容一致，均含 108 条退出 0、126 条预期退出 1 和 95 条其他检查。

### 旧 API 客户

从平台基线 `f3c0369` 构建或取出旧 API 及其 core 依赖。OLD_CP 和 NEW_CP 分别为旧版与本批同一组 JAR 的 classpath，仅包含 core 和 capability-permission-api。保持客户 class 文件不变，切换运行时 API。下列变量均用绝对路径，命令在平台仓运行。

```sh
SRC=tools/permission/customer/src/test/java/example/permission
PKG=example.permission
IFACE=com.platform.capability.permission.api.service.PermissionManagementService
mkdir "$B/old" "$B/cross" "$B/new"
javac -encoding UTF-8 --release 17 -cp "$OLD_CP" -d "$B/old" "$SRC/LegacyRoleClient.java"
java -cp "$B/old:$OLD_CP" "$PKG.LegacyRoleClient"
if javac -encoding UTF-8 --release 17 -cp "$B/old:$OLD_CP" -d "$B/old" \
    "$SRC/RoleSearchCompatibility.java" >"$B/rejection.log" 2>&1
then
  exit 1
fi
grep -q searchRoles "$B/rejection.log"
javap -public -classpath "$OLD_CP" "$IFACE" >"$B/old.api"
javap -public -classpath "$NEW_CP" "$IFACE" >"$B/new.api"
grep -v 'default .*searchRoles(' "$B/new.api" | cmp - "$B/old.api"
javac -encoding UTF-8 --release 17 -cp "$B/old:$NEW_CP" -d "$B/cross" "$SRC/RoleSearchCompatibility.java"
java -cp "$B/old:$B/cross:$NEW_CP" "$PKG.LegacyRoleClient"
java -cp "$B/old:$B/cross:$NEW_CP" "$PKG.RoleSearchCompatibility"
javac -encoding UTF-8 --release 17 -cp "$NEW_CP" -d "$B/new" \
  "$SRC/LegacyRoleClient.java" "$SRC/RoleSearchCompatibility.java"
java -cp "$B/new:$NEW_CP" "$PKG.LegacyRoleClient"
java -cp "$B/new:$NEW_CP" "$PKG.RoleSearchCompatibility"
```

## 独立应用消费

在每种 JDK 下各执行一次。CLIENT 是相应 REPO 的新副本，复制后和验证完成后都用 verify_candidate 核对。平台和应用的同版 SNAPSHOT 通过实际文件摘要识别。服务、工具及 SQL 在独立副本构建，同级保留工具测试用到的 Auth 脚本。

```sh
cd "$WORK/platform-reference-app"
mvn -B -o "-Dmaven.repo.local=$CLIENT" -f server/pom.xml clean verify \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$B/effective.xml" \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree "-DoutputFile=$B/tree.txt"
mvn -B -o "-Dmaven.repo.local=$CLIENT" -f bootstrap-tool/pom.xml clean verify
python3 -B -m unittest discover -s bootstrap-tool/tests -v
"$WORK/platform-sql-exporter/export-sql.sh" "$PWD/sql/export.properties" -- -o "-Dmaven.repo.local=$CLIENT"
D="$PWD/target/delivery/baseline"
J="$PWD/server/target/reference-server-0.1.0-SNAPSHOT.jar"
T="$PWD/bootstrap-tool/target/bootstrap-tool.jar"
python3 -B ops/verification/t03_artifacts.py "$CLIENT" "$J" 0.2.0-SNAPSHOT --with-permission --delivery "$D"
```

将实际包内 Permission 的 API 和 Starter 摘要与封存清单、架构 bytecode、独立客户 artifacts 和 C04、C05 的 delivery 摘要逐一比对。归档的 consumed 清单按文件名记录 JAR，SQL 相对导出目录记录。前端 web 清单相对构建目录记录。不同构建的 ZIP 元数据可能不同，应比对同一次构建的来源和实际消费。

## 浏览器与业务回归

使用本批 JDK 21 的 D、J、T 和 CLIENT。准备 Node 22.16.0、pnpm 10.20.0 和锁定依赖。DIST 指新的绝对输出路径。按[浏览器准备说明](../wp03/README.md#执行命令与复验说明)设置 PLAYWRIGHT_MODULE 和 BROWSER_EXECUTABLE。BATCH 使用未占用的安全批次名，勿预建截图目录。实际每个场景使用独立的临时实例。实库撤权和故障注入只可对场景自建且标识校验成功的实例执行。

```sh
(cd web && corepack pnpm test && corepack pnpm typecheck && corepack pnpm build --outDir "$DIST")
python3 -Bu ops/verification/t05.py search "$D" "$J" "$T" --dist "$DIST" --batch "$BATCH-search"
python3 -Bu ops/verification/t05.py wp03 "$D" "$J" "$T" --dist "$DIST" --batch "$BATCH-wp03"
python3 -Bu ops/verification/t05.py browser "$D" "$J" "$T" --dist "$DIST" --batch "$BATCH-browser"
python3 -Bu ops/verification/t05.py business "$D" "$J" "$T" --it-repo "$CLIENT"
```

旧版页面兼容场景从应用基线 `git archive --format=tar d9480f8 web` 导出到独立临时目录。核对 package.json 和 pnpm-lock.yaml 相同，使用本批依赖的副本重新构建。仅将 wp03 的 dist 参数换成该产物，另取批次名，仍指向新服务、新工具和相同来源的 SQL。

本批临时浏览器启动器将 Playwright 管道传给 `mcr.microsoft.com/playwright:v1.62.1-noble` 中的 Chromium Headless Shell。镜像为 ARM64，摘要 `sha256:dcc5531e97840b9b5e794f2814476b21571c5124a3fca2267d73041f56e7580e`。以 pwuser 运行，禁用额外能力及权限提升，不挂载主机目录或 Docker 套接字，不发布浏览器端口，结束自动删除容器。容器内仅将 T05_ORIGIN 指定的 127.0.0.1 随机端口转发到 host.docker.internal 的同一端口，保留实际浏览器源、请求和响应。搜索、WP03 和旧页面使用 TCP 转发。附加 browser 复验启动器改为 HTTP 逐请求连接，不重试，保留 Host、Origin、Cookie、响应码及响应头。 本机可启动受支持浏览器时可直接指定浏览器可执行文件，无需容器转发。
