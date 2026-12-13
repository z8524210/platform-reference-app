# 本地运行参考应用

> **升级现有开发环境**　JAVA-NAME-01 调整了 User 与 Auth 的 Java 名称。使用与参考应用配套的本轮平台快照，同步重编译客户实现，避免旧 `0.2.0-SNAPSHOT` 缓存。可在平台和应用两次 Maven 命令中指定同一个新的 `-Dmaven.repo.local` 目录，先在平台执行 `clean install`，再在应用 server 目录执行 `clean verify`。详见[类型对照](../../platform-parent/docs/governance/java-name-01.md)。

> **密码策略升级**　同一快照坐标下，`UserPasswordPolicy` 已从 `boolean accepts(String)` 改为 `Optional<ErrorCode> validate(String)`，源码和二进制均不兼容。参考应用使用平台默认策略。自行实现的客户须迁移并重新编译，空 Optional 表示通过，非空表示规则拒绝，异常或非法返回表示执行故障。首次开户是独立的非 Web 上下文，不会自动扫描 Web 应用的自定义 Bean。详见[User 接入指南](../../platform-parent/docs/guides/l2/user.md)。

首次部署按第 1–4 节准备并判断数据库就绪状态，通过后再按第 5、6 节启动应用。已完成部署的日常开发只需第 5 节的运行环境和第 6 节的前端服务。浏览器在同一来源下访问登录页、工程概览及当前账户。

## 1. 环境与目录

以下命令面向 macOS/Linux、Bash 与 Maven。新开终端时先进入 `platform-reference-app` 根目录。开发机需要 JDK 17 或 21、Maven 3.6.3+、Node 22.16.0、pnpm 10.20.0 和独立的 MySQL 8.4 开发实例及管理员使用的 MySQL 客户端。T03 原验收使用 MySQL 8.4.13。SQL 导出另需 Python 3.8+，独立实库验收使用 Docker。IDEA 断点调试使用与命令行一致的 JDK。

```bash
# macOS 已安装多套 JDK 时，显式选择本次编译和运行环境。
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export PATH="$JAVA_HOME/bin:$PATH"
java -version
mvn -version
node -v
(cd web && corepack pnpm --version)
```

Linux 将 `JAVA_HOME` 指向已安装的 JDK。Node 版本见 `web/.nvmrc`，可用已有的 Node 版本管理器切换。在这台 Mac，Node 22.16.0 位于 `/usr/local/bin`；若 `node -v` 输出 26，可先执行 `export PATH="/usr/local/bin:$PATH"`。在 `web/` 中使用 Corepack 会按 `package.json` 的 `packageManager` 调用指定 pnpm；首次使用需要能访问 npm 或已有对应缓存。

### 部署时间约定

首次开户前核对开户工具、Web、数据读写应用和部署 SQL 的时间约定。国内客户默认推荐使用 `Asia/Shanghai`，也可统一使用 UTC 或其他稳定偏移。Linux 采用系统时区，Docker 可按镜像时区数据设置 `TZ`，JVM 可在 `-jar` 前指定 `-Duser.timezone=Asia/Shanghai`。IDEA 的 VM options 需与部署环境一致。数据库时区由客户或 DBA 管理，应用和开户工具均不调整会话。工具将父 JVM 已生效的时区传给开户子进程，原生作业及后续 Web 进程需各自核对。

在各实际运行环境用相同 JDK 和环境变量检查。若给应用显式设置 JVM 时区，给下方 `jshell` 同时传相应的 `-J-Duser.timezone=Asia/Shanghai` 等选项。该检查反映当前启动环境，已运行实例另核实其有效配置。

```bash
jshell --execution local - <<'JAVA'
var time = java.time.ZonedDateTime.now();
System.out.println(time + " " + time.toInstant());
JAVA
```

在目标实例分别用部署连接、与应用一致的实际连接查询，核对两端时钟同步服务状态（如 Linux `timedatectl status` 或 `chronyc tracking`）。会话显示 `SYSTEM` 时也要检查有效偏移。

```sql
SELECT DATABASE(), @@session.time_zone, CURRENT_TIMESTAMP(6), UTC_TIMESTAMP(6),
       TIMESTAMPDIFF(SECOND, UTC_TIMESTAMP(6), CURRENT_TIMESTAMP(6)) AS offset_seconds;
```

例如上海当前偏移应为 28800 秒，东京为 32400 秒，UTC 为 0 秒。当地时刻、偏移或绝对时刻不符时停止部署，请环境维护方确认配置和同步状态。不能靠 JDBC 强设会话或在代码里补小时。预检成功、启动成功和当前偏移都无法证明已有记录采用了哪种时间约定。

- 账户、角色、策略变更和确认等当地审计时间按统一约定写入 `DATETIME(6)`。该类型无偏移信息，表示绝对时刻时要求在数据覆盖期内偏移稳定且无歧义。夏令时回拨区优先选 UTC 或稳定固定偏移，避免同一当地时间对应两个时刻。混用不同约定不受支持。
- `spring.jackson.time-zone` 仅覆盖适用的 Jackson 类型（如 `Date`）的处理，不更改 JVM 或数据库时区。`accessExpiresAt` 仍为绝对时刻，浏览器按 ISO 8601 解析。会话、令牌和密钥截止不按当地钟面计算。
- 已有数据须依据原应用与部署记录确认存储约定。旧版按 UTC 写入的库须保持统一 UTC 解释。不能仅改运行时区重新解释原值。切换约定需要基于实际数据另拟迁移方案。本轮保留既有研发库，体验新版请选择全新隔离库。

## 2. 准备 Maven 制品和应用

从本轮已整改的平台源码构建，或取得由该源码构建且来源可核对的 BOM、父 POM 与运行依赖。客户可以使用团队交付的 Maven 仓库或制品。开发者如有对应修订的 `platform-parent` 源码，可自行在该工程根目录安装本应用依赖。

```bash
cd ../platform-parent
git status --short --branch
git rev-parse HEAD
mvn -B ${REPO:+"-Dmaven.repo.local=$REPO"} -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter,:capability-permission-starter,:capability-organization-starter,:capability-audit-starter -am -DskipTests clean install
cd ../platform-reference-app
```

确认 Maven 使用预期的 settings、镜像和本地仓库。相同 SNAPSHOT 坐标可以对应不同内容，需核对来源修订及批次。若使用隔离仓库，各 Maven 命令均传入同一 `"-Dmaven.repo.local=$REPO"`，其中 `REPO` 为绝对路径。需要运行第 5 节的后端和开户命令时，在 L3 根目录执行 `mvn -B ${REPO:+"-Dmaven.repo.local=$REPO"} -f server/pom.xml clean verify`，仅导出 SQL 时可直接进入第 3 节。

**构建前检查配置。** `server/src/main/resources/application-local.yml` 等普通配置会随 Maven 构建进入 JAR。Git 忽略规则只影响版本管理。可在文件中保留回环 Origin 等非敏感值，数据库密码、Token、私钥、审批文件和仅供本机使用的敏感连接信息须留在资源目录外。用第 5 节的环境变量和受控挂载注入，构建镜像时同样排除秘密。交付前从干净目录构建并核对包内实际资源，勿将本机配置直接作为交付夹具。

## 3. 导出并审核 SQL

从 L3 根目录执行。每次在当前用户目录下建立新的交付批次，保留既有交付。也可将 `SQL_DELIVERY_PARENT` 指向其他已存在且可信的输出父目录。配置明确指定本应用和依赖；如第 2 节使用隔离仓库，先在本终端设置同一绝对路径 `REPO`。

```bash
(
  set -euo pipefail
  batch=$(mktemp -d "${SQL_DELIVERY_PARENT:-$HOME}/reference-sql.XXXXXXXX")
  printf 'application.pom=%s/server/pom.xml\nmodules=user,auth,permission,organization,audit\noutput=sql\n' "$PWD" > "$batch/reference.properties"
  set --
  if [[ -n ${REPO:-} ]]; then set -- -- "-Dmaven.repo.local=$REPO"; fi
  ../platform-sql-exporter/export-sql.sh "$batch/reference.properties" "$@"
  cd "$batch/sql"
  if command -v shasum >/dev/null; then shasum -a 256 -c checksums.sha256; else sha256sum -c checksums.sha256; fi
  cat manifest.txt
  pwd
)
```

把整个输出目录和单独交付的 [V001 建表](../sql/initialization/V001__create_reference_tables.sql)、[V002 初始授权](../sql/initialization/V002__init_system_permissions.sql) 交给 DBA。读取 `README.md` 和 `manifest.txt`，核对制品批次及两部分 SQL 摘要。若直接使用工程的 `sql/export.properties` 导出，默认输出为 `target/delivery/baseline/`。详见[独立工具说明](../../platform-sql-exporter/README.md)。

本轮处于研发阶段，只支持全新 MySQL 8.4 数据库，不覆盖旧版 V1 或其他研发版本。保留已有实践及学习库。由 DBA 为本次部署单独准备空库。在 Navicat 等客户端核准连接、实例和数据库，执行 `SELECT DATABASE(), VERSION(); SHOW TABLES;` 确认目标为空。正常应用尚未启动且窗口独占时，依次执行 **User V1 → Auth V1 → Permission V1 → Organization V1 → Audit V1 → L3 V001**。逐份记录执行结果和摘要。MySQL DDL 可能隐式提交，出现错误立即停止，由 DBA 核对实际结构和批准的处理方案。**V002 须等到第 5 节完成首次开户并核对后执行。**

## 4. 核对参考应用的数据库就绪条件

此时应有 19 张平台表和 7 张应用表，共 26 张。确认 User 首账户门闩开放，Auth 会话表含 `replay_detected` 及 `ck_auth_session_replay`，Permission 写锁存在。Organization 的五张表和 Audit 事件表均须就绪。应用 V001 应已创建策略、策略审计、风险确认、商品、仓库、用户范围及其明细表。按[标准部署 Checklist](../标准部署Checklist.xlsx)记录结果。各 Starter 启动时按运行身份只读核验自身前提。部署方另行核对 DDL、授权、数据和实际版本。

在已选中的目标库核对本批 SQL 与实际状态，以下示例可在 Navicat 查询窗口直接执行。

```sql
SELECT DATABASE() AS current_schema, VERSION() AS mysql_version;
SHOW TABLES;
SHOW INDEX FROM user_account;
SHOW CREATE TABLE auth_session;
SHOW CREATE TABLE auth_refresh_token;
SELECT id, first_user_id, closed_by, closed_at FROM user_bootstrap;
SELECT id FROM permission_write_lock;
```

门闩、写锁应各有一行且 id 为 1，开户前门闩其余三列均为空。若门闩已闭合，不重复开户，先查明审批及提交结果。缺少必要结构或控制数据时停止部署。

**账号分权。** 先按[部署说明](t04-deployment.md)为部署、一次性开户和正常运行配置各自的权限。正常创建账户需要写 User 账户和凭据，首次开户门闩仅允许正常运行账号读取。Permission 的锁定读取和变更审计另有授权要求。在隔离库实际核对 grants 后再开户。

在 Navicat 或 MySQL 客户端确认实例、选中目标库后，DBA 可为新部署创建以下两个本地账号。返回的随机密码通过秘密管理渠道分别交付；数据库连接来源按实际部署限制。已有账号先核对授权。以下示例仅创建开户、运行两个账号并授予开户权限。授权部署账号另由 DBA 按[第 3 节](t04-deployment.md#3-执行并核对-v002)单独配置。运行账号按[第 4 节](t04-deployment.md#4-撤回部署身份与正常运行)分表授权。

```sql
CREATE USER 'reference_bootstrap'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER 'reference_runtime'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT, INSERT ON user_account TO 'reference_bootstrap'@'localhost';
GRANT SELECT, INSERT ON user_credential TO 'reference_bootstrap'@'localhost';
GRANT SELECT, UPDATE ON user_bootstrap TO 'reference_bootstrap'@'localhost';
```

## 5. 部署密钥、首次开户与日常启动

**首次开户可使用 Java 中文向导。** 完成第 1–4 节并取得实际批准后，在 L3 根目录执行下方命令。若已取得独立工具包，可直接运行第二行并调整路径。参考应用须使用含开户协议 1 声明的新构建，旧包请重新构建或按下文走可信原生入口。

```bash
mvn -B -f bootstrap-tool/pom.xml clean verify
java -jar bootstrap-tool/target/bootstrap-tool.jar --jar server/target/reference-server-0.1.0-SNAPSHOT.jar
```

回车默认 `local`、`127.0.0.1` 和 `3306`。仅字面 `127.0.0.1` 使用 TLS REQUIRED，只加密，不校验证书身份。不要用此地址转发到远程数据库。

远程或自定义环境请配套更新工具和应用。下例从独立交付目录启动，第二步仍可修改预填值。

```bash
java -jar bootstrap-tool.jar --jar reference-server-0.1.0-SNAPSHOT.jar \
  --profile customer-a --host mysql.example.internal
```

单个 Profile 只选择受控包内配置，不能任意导入或改变开户数据源。其余地址（含 `localhost`）强制 VERIFY_IDENTITY，须使用与证书匹配的域名或 IPv4。默认采用同一 JVM 信任库。私有 CA 可在第二步指定独立 JKS 绝对路径或追加 `--trust-store "$CA_JKS"`，预检和子进程使用同一信任来源。独立 `--check-db` 不验证应用 Profile。

Docker 端口映射后的 MySQL 匹配来源可能不同于 localhost，请 DBA 按实际 Host 核对专用账号。密钥脚本已内置，跳过后仍须在日常启动前准备有效密钥。只在无回显提示输入密码，最终回车取消。成功后不要再次执行下方的开户命令，直接转到本节“首次授权”。操作、自动化秘密行序与异常恢复见 [bootstrap-tool 指南](../bootstrap-tool/README.md)。生产须由可信部署控制面核实制品、授权和信任配置，使用外部批准目录或按实际要求调用原生入口。

**原生 Java 路径与密钥准备。** 已由向导准备密钥时可直接复用同一有效目录。在 L3 根目录执行下面的 Bash 片段，或将 `tool` 指向单独交付的 [key-tool](../../platform-parent/platform-capability/capability-auth/key-tool/README.md) 副本。需要 Bash 3.2+ 和 OpenSSL 3。默认 RSA 3072 位，重复初始化只复用完整有效的安装。以下命令失败时退出所在 Shell，避免继续启动。

```bash
tool=../platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh
if ! KEYS_DIRECTORY="$("$tool" init --directory "$HOME/.reference-app/keys" \
    --non-interactive --yes --print-path)"; then
  printf '%s\n' '密钥初始化失败，停止后续操作。' >&2
  exit 1
fi
"$tool" check --directory "$KEYS_DIRECTORY" --non-interactive || exit 1
export REFERENCE_AUTH_KEYS_DIRECTORY="$KEYS_DIRECTORY"
```

`reference.auth.keys-directory` 接受上述绝对路径，环境变量为 `REFERENCE_AUTH_KEYS_DIRECTORY`。把密钥留在仓库、JAR 和镜像之外。目录 700，私钥、公钥和清单 400。生产由部署控制面按需投递只读挂载。仅在本地开发显式激活 `SPRING_PROFILES_ACTIVE=local` 并使用回环配置，详见下方日常启动段。

**手工 OpenSSL 参考。** 只有未使用工具且确认目标是新目录时才执行，已有密钥时跳过。保留同一目录供重启使用。

```bash
(
  set -euo pipefail
  umask 077
  mkdir -p "$HOME/.reference-app"
  mkdir "$HOME/.reference-app/keys"
  cd "$HOME/.reference-app/keys"
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 |
    openssl pkcs8 -topk8 -nocrypt -outform DER -out signing-01.pk8
  openssl pkey -inform DER -in signing-01.pk8 -pubout -outform DER -out signing-01.der
  printf '%s\n' 'current=signing-01' 'trusted=signing-01' > keys.properties
  chmod 400 signing-01.pk8 signing-01.der keys.properties
)
```

**轮换。** `DeploymentKeys` 每次读取原子发布的 `keys.properties`。普通轮换先 `prepare`，所有验签实例确认取得公钥再 `activate`。确认旧私钥停签且在途操作结束后，用 `retire --accept-until` 覆盖最后一批旧 JWT 的有效期和部署裕量。到达截止即拒绝，之后用 `retire` 移除该项。确认泄漏则用 `emergency --compromised-kid` 指定全部泄漏项并立即换签。逐实例核验，不要恢复含泄漏项的清单。两种切换都不会自动撤销刷新凭据和在线会话。详见[命令与恢复步骤](../../platform-parent/platform-capability/capability-auth/key-tool/README.md)。

**一次性开户。** 可信部署控制面先认证本次作业的执行者、审批具体开户目标，绑定真实正整数审计主体 ID。以下 Bash 片段演示控制面在已授权的本机部署 OS 账户下投递批准文件。正式环境由控制面完成前两段操作，Web 服务使用另一低权限账户。普通调用者不可替换挂载或访问引导数据库凭据。输入真实审批和账户资料，每行一个值。

```bash
umask 077
export REFERENCE_DEPLOYMENT_DIR="$HOME/.reference-app/first-account"
mkdir -m 700 "$REFERENCE_DEPLOYMENT_DIR" &&
(
  set -e
  read -rp '部署主体 ID ' actor
  read -rp '审批编号 ' approval
  read -rp '获准开户的登录名 ' login
  read -rp '显示名 ' nickname
  printf 'actorId=%s\napprovalId=%s\nusername=%s\nnickname=%s\n' "$actor" "$approval" "$login" "$nickname" > "$REFERENCE_DEPLOYMENT_DIR/approval.properties"
  chmod 400 "$REFERENCE_DEPLOYMENT_DIR/approval.properties"
)

read -rp '已核对的本地 MySQL 端口 ' db_port
read -rp '已核对的目标数据库名 ' db_name
export SPRING_DATASOURCE_URL="jdbc:mysql://127.0.0.1:${db_port}/${db_name}?sslMode=REQUIRED"
export SPRING_DATASOURCE_USERNAME=reference_bootstrap
read -rsp '引导数据库账号密码 ' SPRING_DATASOURCE_PASSWORD; echo
export SPRING_DATASOURCE_PASSWORD
SPRING_PROFILES_ACTIVE=local java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar --bootstrap-admin
unset SPRING_DATASOURCE_PASSWORD REFERENCE_DEPLOYMENT_DIR
```

开户命令只接受 `--bootstrap-admin` 一个参数，Profile 通过进程环境指定。密码由控制台无回显读取。无控制台时，可信秘密提供器可经标准输入写入一行 UTF-8，以 LF 结束。保留大小写及首尾空格，禁止空密码、NUL 和非法编码，最多 1024 个 UTF-8 字节。默认至少 15 个 Unicode 码点。请勿把密码写在命令行、审批文件或日志中。

User 在同一事务中写入账户、凭据并关闭门闩。成功时 Java 进程退出 0，输出新主体 ID 与审批编号。引导失败退出 1，额外传参退出 2。请在执行后续清理命令前读取 Java 进程的退出状态。密码过短时标准错误显示以下两行。

```text
引导失败：新密码长度不能少于15个字符
错误码：USER_PASSWORD_TOO_SHORT
```

| 错误码 | 处理方式 |
| --- | --- |
| `USER_PASSWORD_REQUIRED`、`USER_PASSWORD_TOO_SHORT`、`USER_PASSWORD_TOO_LONG`、`USER_PASSWORD_INVALID_FORMAT` | 按提示检查密码及输入编码。确认审批仍有效后重新执行开户命令。 |
| `USER_PASSWORD_REJECTED` | 按适用的密码规则更换新密码。 |
| `USER_PASSWORD_POLICY_FAILURE`、`USER_CREDENTIAL_FAILURE` | 联系维护方检查策略或凭据服务，恢复后再试。上述密码拒绝和执行故障均不会消耗门闩。 |
| `USER_BOOTSTRAP_CLOSED`、`USER_STORAGE_FAILURE` | 核查引导开关、数据库就绪状态及实际开户结果，避免盲目重试。 |
| `REFERENCE_BOOTSTRAP_FAILED` | L3 对未认可的客户错误及未知异常使用固定提示。请核对批准挂载、输入渠道和部署环境，不会展示客户自定义错误码、文案或原始异常。 |

如果回执丢失或提交结果不确定，由可信 DBA 在对应库执行 `SELECT first_user_id,closed_by,closed_at FROM user_bootstrap WHERE id=1`，核对获准目标、闭合时点和审计主体。重复开户被拒绝。

**首次授权。** 无论通过向导还是原生命令开户，成功后由同一获批部署主体按[部署说明](t04-deployment.md)核对实例、库、首账户、凭据、门闩、写锁和待初始化表。使用专用连接执行零参数 V002，禁止自动重连，首错停止并回滚或关闭连接，出错后禁止继续提交。核对首账户的唯一 GLOBAL 系统角色关系、完整的 27 项权限及 17 项可分配、10 项禁止分配策略，核对该账户显式 ALL、版本 1 且范围明细为空。非 Web 开户不启用 Organization 与 Audit，运行账号按[分表和列授权](t04-deployment.md#4-撤回部署身份与正常运行)单独配置。锁定专用开户账号（上例为 `ALTER USER 'reference_bootstrap'@'localhost' ACCOUNT LOCK`），撤回部署权限和批准挂载，再启动正常应用。门闩永久保留，遗失密码须走另行授权的恢复流程。

**日常启动后端。** 在应用根目录打开 Bash。每次新终端设置连接与密钥环境，使用低权限运行账号。

```bash
read -rp '已核对的本地 MySQL 端口 ' db_port
read -rp '已核对的目标数据库名 ' db_name
export SPRING_DATASOURCE_URL="jdbc:mysql://127.0.0.1:${db_port}/${db_name}?sslMode=DISABLED&allowPublicKeyRetrieval=true"
export SPRING_DATASOURCE_USERNAME=reference_runtime
read -rsp '运行数据库账号密码 ' SPRING_DATASOURCE_PASSWORD; echo
export SPRING_DATASOURCE_PASSWORD
export SPRING_PROFILES_ACTIVE=local SERVER_ADDRESS=127.0.0.1
export REFERENCE_AUTH_ORIGIN=http://127.0.0.1:5173
export REFERENCE_AUTH_KEYS_DIRECTORY="$HOME/.reference-app/keys"
java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar
```

主配置不默认激活 local。上例使用环境变量，也可省去 `SPRING_PROFILES_ACTIVE`，保留回环监听和其他运行变量，执行 `java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar --spring.profiles.active=local`。已随包提供的非敏感值可省去对应环境变量。其他环境显式选择实际 Profile，避免同时激活 local。

生产将来源配置为实际 HTTPS Origin，采用同源反向代理和带证书验证的 MySQL 连接，关闭 local profile，限制后端直连和数据库接入。普通 Web 模式要求关闭 `platform.user.bootstrap-enabled`。日志采集排除请求正文、请求及响应 Cookie、Authorization、JDBC 参数和密钥文件内容。API 返回的 `X-Request-Id` 用于关联故障。

## 6. 启动前端及浏览器登录

从 L3 根目录的新终端运行以下命令。首次安装依赖后，通常只需 `corepack pnpm dev`。

```bash
cd web
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

管理操作及角色分配方法见[管理后台使用说明](administration.md)。用支持 Web Locks 的浏览器打开 [工程概览](http://127.0.0.1:5173/)，输入刚刚创建的用户名和密码。核对当前账户与系统状态，再重新加载页面和打开第二个同源标签页。退出后所有标签页回到登录入口。401 凭据失效、403 权限、来源或 CSRF 拒绝、503 权威依赖不可用有不同含义；不确定时按页面提示重新认证。若提示服务端注销未确认，保留请求标识供受控运维查询，旧会话可能仍有效。

登录时，账户不存在、密码不匹配、账户不具备资格及冷却中的请求统一返回 HTTP 401 / `AUTH_LOGIN_REJECTED`。比较器执行故障由 Auth 转为 HTTP 503 / `AUTH_UNAVAILABLE`，不签发凭据、不增加失败次数，也不会清零已有失败次数或绕过冷却。登录响应不显示开户密码规则及内部原因。两种响应仍可被外部区分，部署方应继续执行登录限流和异常监测。

**在独立练习库试用业务流程**　首账户新建组织节点、商品和两座关联有效组织的仓库。用普通角色授予另一测试账户 `warehouse:read`，在“用户管理 → 仓库授权”指定其中一座。用另一浏览器配置文件登录测试账户，核对可见列表和总数。管理员撤销范围后，用原会话刷新应看到空列表。再验证启停、资料修改和全仓对新仓的可见性。商品编码、基本单位和仓库编码创建后固定。部署 SQL 不预置业务样本，勿在生产库造测试数据。

## 7. IDEA 断点与停止服务

1. 在 IDEA 选择 **File → Open**，打开 `server/pom.xml` 作为 Maven 工程。将 Project SDK / Maven Runner JDK 设为 17 或 21，导入 Maven 依赖。若用了隔离仓库，在 IDEA 的 Maven 设置中使用同一仓库位置。
2. 停止命令行的后端以释放 8080。在 **Run → Edit Configurations** 为 `com.platform.reference.ReferenceApplication` 建立 Spring Boot 运行配置，将 **Active profiles** 设为 `local` 并保存一次。普通 Application 配置可在 **Program arguments** 填 `--spring.profiles.active=local`。按第 5 节注入其余运行变量，避免重复指定 Profile。不要勾选将带凭据的配置存入项目。
3. 在 `SystemStatusController.status()` 的返回语句设置断点，点击 **Debug**。浏览器刷新状态，IDEA 应停在该请求上。点击 **Resume Program** 后回到 Network 查看实际响应。调试暂停超过前端请求超时后，可恢复执行并在页面重试。
4. 开发结束时，前端、后端各自用 **Ctrl+C**，IDEA 用 **Stop**。关闭持有运行凭据的终端。

## 8. 常见问题

| 现象 | 排查方法 |
| --- | --- |
| BOM 或父 POM 无法解析、依赖版本缺失 | 检查平台 HEAD、`mvn -version`、Maven settings 和库路径。按第 2 节获取本批制品或在同一仓库完成平台 `install`。怀疑旧 SNAPSHOT 混用时使用全新的隔离库。 |
| 离线模式缺第三方构建插件 | 关闭首次构建的离线模式，使用可达的 HTTPS Maven Central 或组织镜像。确认 Boot 父 POM、驱动、Surefire provider 和 Maven 插件已下载后才使用 `-o`。 |
| pnpm 版本、Node engine 或锁文件报错 | 核对 `node -v`、`corepack pnpm --version` 和 `web/.nvmrc`，在 `web/` 下安装；保留锁文件，先排查网络和 registry。 |
| 8080 或 5173 已占用 | 先检查占用者。可从 L3 根执行 `SERVER_PORT=18080 java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar`，同时从 `web/` 执行 `L3_API_PROXY_TARGET=http://127.0.0.1:18080 corepack pnpm dev --port 15173`，打开前端实际端口，并同步调整 REFERENCE_AUTH_ORIGIN。 |
| 本地 HTTP 启动被拒绝或缺少 Origin | 核对启动日志中的活动 Profile、回环监听和回环 Origin（完整协议、主机及实际端口，无路径）。若 local 文件在构建后才修改，重新构建或通过环境变量覆盖。其他环境显式提供 HTTPS Origin 和密钥目录。 |
| 页面显示 HTTP 5xx 或连接失败 | 在 Network 核对代理请求、返回码和 `X-Request-Id`。检查 JAR 进程、代理目标、端口与回环地址，修正后点击重试。HTTP 200 时仍需核对业务码。 |
| 驱动连接、认证或迁移失败 | 核对 JDBC 端口、数据库名、密码所属账号、MySQL 版本和实际 grants。按第 4 节核对运行所需的业务结构、约束和门闩；单独执行 `MySqlConnectionIT` 检查应用账号。 |

P01 历史空清单和组合专项须使用该次归档的制品及源码，命令和摘要见 [P01 报告](evidence/t03-p01/README.md)。原 T03 认证、数据库与浏览器验证见 [T03 验收报告](evidence/t03/README.md)。
