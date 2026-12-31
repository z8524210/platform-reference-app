# 本地运行参考应用

**先核对[版本与授权](status.md#现行制品基线)。当前研发增量限隔离验证。** 授权写入使用成套的 [grant-v1 页面和服务](administration.md#授权办理与查证)。禁止只换服务、数据库或页面切换客户。先前批次保持原件配套。[ROLE-02 本机体验与复验](evidence/role02/README.md#本机体验)按新 User API 和 Starter 的同批制品启动，配套摘要见[实包清单](evidence/role02/manual.sha256)。原 POM 坐标未变，切勿拿旧快照构建本版。另有 [F019-A 工程复验](evidence/wp05-f019-a/README.md#本机复验)使用独立入口，选项 `--previous` 指 review-04。只在原批次源码和清单下使用 [UX-R3 操作单](evidence/ux-r3/manual.md)，那里的 `--previous` 指 review-03。切勿把练习入口指向已有数据库。

**已有环境先选路径。** 客户新增模块或定制业务先看[这次要执行什么](#客户这次要执行什么)。以下是参考应用已交付结构的分段说明。原 WP05 库从检查表 U5 开始，按 [WP05R 增量](../sql/upgrade/WP05R.md)停写、排空、备份、单独建表和补列授权。T05、WP01 先从 U1 开始，按[分段升级指南](../sql/upgrade/README.md)逐跳至原 WP05，从 T05 起步时在 U1 停写后先备份原库及运行授权，再执行 WP01 增量。核至 WP01 或原本就在 WP01 时，在 U2 另备 WP01。每次只按对应恢复点处置。标准 WP05R 或 UX-R2 的 24 列登记表从 U7 开始，按 [UX-R3 增量与恢复](../sql/upgrade/UXR3.md)补四列、检查和授权。已有库不重建既有表，不重做开户和初始授权。平台必须使用同批支持目录批读的 Permission API 与 Starter。

首次部署用[标准部署 Checklist](../标准部署Checklist.xlsx)逐步记录。按第 1–4 节完成环境、制品、建表和账号准备，按第 5 节完成首次开户、授权、回收及后端启动，再按第 6 节验证业务。日常开发从第 5 节“日常启动后端”和第 6 节开始。

## 1. 环境与目录

以下为常规构建环境。历史人工核验使用[当批固定版本与本机原件](evidence/ux-r3/manual.md#启动和退出)。F019-A 和 ROLE-02 的版本及批次见上方工程复验。命令面向 macOS/Linux。新开终端先进入 `platform-reference-app` 根目录。按实际步骤准备 JDK 17 或 21、Maven 3.6.3+、Python 3.8+、Bash 3.2+、OpenSSL 3.x、Node.js 22.x（至少 22.16.0）、pnpm 10.20.0、全新独立 MySQL 8.4 库和 DBA 客户端。若已有完整部署包，先按 Checklist 第 7 步核对批次和摘要，可跳过第 4–6 步的安装、构建和导出。独立实库验收另需 Docker。IDEA 与命令行选用一致的 JDK。

```bash
# macOS 已安装多套 JDK 时选择本次编译和运行环境
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export PATH="$JAVA_HOME/bin:$PATH"
java -version
mvn -version
python3 --version
bash --version
openssl version
node -v
(cd web && corepack pnpm --version)
```

Linux 将 `JAVA_HOME` 指向已安装的 JDK。Node.js 不匹配时先按[第 6 节](#6-启动前端及浏览器登录)在当前 Shell 初始化 fnm 并切换版本。Corepack 首次使用需要可访问 npm 或已有对应缓存。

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
- 已有数据须依据原应用与部署记录确认存储约定。不能仅改运行时区重新解释原值。切换约定需要基于实际数据另拟迁移方案。

## 2. 准备 Maven 制品和应用

**构建前检查配置。** `server/src/main/resources/application-local.yml` 等普通配置会随 Maven 构建进入 JAR。Git 忽略规则只影响版本管理。可在文件中保留回环 Origin 等非敏感值，数据库密码、Token、私钥、审批文件和仅供本机使用的敏感连接信息须留在资源目录外。用第 5 节的安全注入和受控挂载，构建镜像时同样排除秘密。交付前从干净目录构建并核对包内实际资源，勿将本机配置直接作为交付夹具。

使用与本批服务配套、来源可核对的 BOM、父 POM 和依赖。相同 SNAPSHOT 坐标可能对应不同内容。核对 Maven settings、镜像、平台修订及实际解析的制品。若使用隔离仓库，将 `REPO` 设为同一新的绝对路径并贯穿安装、构建与导出。

有对应平台源码时，在 `platform-parent` 根目录安装本批制品。`-DskipTests` 仅用于准备依赖，不能据此判定测试通过。使用已交付的 Maven 仓库时可跳过安装。

```bash
(
  set -e
  cd ../platform-parent
  git status --short --branch
  git rev-parse HEAD
  mvn -B ${REPO:+"-Dmaven.repo.local=$REPO"} clean install -DskipTests
)
```

已取得配套 JAR 时，按本批可信交付清单核对 SHA-256，无需重复构建。自行构建两份 JAR 时，在 L3 根目录执行下方命令。

**自行构建开户工具**时，除 Maven 制品外，还需本批已审核的 `auth-key.sh` 原件。构建时默认从同级 `platform-parent` 读取。没有同级平台源码时，按[开户工具构建说明](../bootstrap-tool/README.md#获取和运行)在第二条 Maven 命令中用 `-Dauth.key.source` 指定原件的绝对路径。不要覆盖 POM 锁定的 SHA-256。

```bash
mvn -B ${REPO:+"-Dmaven.repo.local=$REPO"} -f server/pom.xml clean verify &&
  mvn -B ${REPO:+"-Dmaven.repo.local=$REPO"} -f bootstrap-tool/pom.xml clean verify
```

取得 `server/target/reference-server-0.1.0-SNAPSHOT.jar` 和 `bootstrap-tool/target/bootstrap-tool.jar`，不要使用 `original-*.jar`。自定义集成需核对同批 [User 契约](../../platform-parent/docs/guides/l2/user.md)并重编译。首次开户使用独立的非 Web 上下文，不会自动扫描 Web 应用的自定义 Bean。

## 3. 导出并审核 SQL

### 客户这次要执行什么

按[同批平台规范](../../global-specification/engineering/sql-management.md)和[工具说明](../../platform-sql-exporter/README.md)准备交付。独立工程使用配套资料和工具目录。先取**该客户该库上次成功批次**的工程、SQL 摘要、执行记录和 `db-version.properties`，核对实际结构、数据和授权。旧客户没有清单时按[历史起点](../sql/upgrade/README.md#sd01-统一删除字段)核实后建立，不从旧文件名推断。

从应用根运行，先准备真实 POM、[模块配置](../sql/export.properties)和本批 Maven 仓。以下命令独立选用，输出必须是新目录。工具独立存放时替换入口路径。离线仓在末尾加 `-- -o "-Dmaven.repo.local=$REPO"`。

```sh
# 当前五模块首次安装
../platform-sql-exporter/export-sql.sh sql/export.properties --mode install

# 已有库按上次成功清单交付。下例沿用客户已保存的相对路径
../platform-sql-exporter/export-sql.sh sql/export.properties --mode upgrade \
  --baseline releases/last-success/db-version.properties --output target/delivery/upgrade-01
```

| 实际情况 | 交付人员的处理 |
| --- | --- |
| 已有五模块升级 | 核对各模块起点、目标和顺序。只交付工具选出的增量和配套的客户 SQL。全无变化时 L2 不执行 SQL |
| 第一次加 Settings 或 File | 先在客户 POM 和配置中加入模块，确认从未安装且无残留，升级命令加 `--add settings` 或 `--add file`。只对新增模块执行最终版。另配本次权限增量，File 还须提供私有存储与恢复条件。参考应用并未选装这两项 |
| 暂时裁剪，随后重新引入 | 同步调整依赖和配置。即使没有 SQL，也要保留目标清单中未引用模块的原版本。再次引用按该版本升级，不加 `--add` |
| 只想审核所有原件 | 使用 `--mode full --output target/delivery/review-01`，保留每模块两条路径，不能把这个目录交给新装执行器逐份执行 |

在选定输出目录执行 `shasum -a 256 -c checksums.sha256`（Linux 可用 `sha256sum -c`），核对 `manifest.txt` 的模式、实际制品和目标版本。部署方按清单顺序执行，L3 仍按客户实际版本组织，不能用 L2 版本号代替应用自身的升级记录。**只有部署、数据、授权和实际业务复核成功，才把新包作为下一次成功基线**。失败保留旧记录，部分提交先核实已完成步骤和恢复点。

增装不执行已有模块的建表、L3 全量 V001、开户或 V002。新增业务权限时，按获批目录、策略和实际角色做定向增量。核对目标唯一、作用域、资格和预期写入数，同一事务内防止漏授或误授，不覆盖原有授权。专用部署连接首错即停，DML 未提交则回滚。DDL 可能已部分生效，核清后按备份恢复或前向修复，禁止整包重跑。保留客户工程版本、制品及实际执行文件、摘要、顺序和结果即可追溯。

**版本边界。** [标准部署 Checklist](../标准部署Checklist.xlsx)和 [UX-R3 首用复核](../sql/upgrade/UXR3__review_grant_labels.sql)按本版五模块、27 表核对。原批仍按原流程执行。新组合随版本更新核对内容，按实际模块检查对象和权限，保留授权登记列权及负例，不套用旧表总数。

### 提取当前应用的原件

默认新装输出 `target/delivery/baseline`。已存在时给命令加 `--output` 指定另一新目录即可。下文按实际路径操作。

**以下为五模块参考应用全新安装。** 把整个输出目录及 L3 单独提供的 [V001 建表](../sql/initialization/V001__create_reference_tables.sql)、[V002 初始授权](../sql/initialization/V002__init_system_permissions.sql)、[首用复核 SQL](../sql/upgrade/UXR3__review_grant_labels.sql) 和[变量与复核说明](../sql/upgrade/UXR3.md)交给 DBA。读取 `README.md` 和 `manifest.txt`，核对来源及顺序。将同批两份 JAR、七份建表及初始化 SQL 和一份首用复核 SQL 的 SHA-256 与可信交付清单逐一比对，不能仅靠包内自校验。新装只在首用检查时用 `FRESH` 方式运行复核 SQL，跳过增量 DDL。若直接使用工程的 `sql/export.properties` 导出，默认输出为 `target/delivery/baseline/`。详见[独立工具说明](../../platform-sql-exporter/README.md)。

由 DBA 在 MySQL 8.4 单独准备 `utf8mb4`、`utf8mb4_0900_ai_ci` 空库，保留已有实践及学习库。在 Navicat 等客户端核准连接、实例和数据库，执行 `SELECT DATABASE(), VERSION(); SHOW TABLES;` 确认目标为空。正常应用尚未启动且窗口独占时，依次执行 **User → Auth → Permission → Organization → Audit 的最终版 → L3 V001**。逐份记录执行结果和摘要。MySQL DDL 可能隐式提交，出现错误立即停止，由 DBA 核对实际结构和批准的处理方案。**V002 须等到第 5 节完成首次开户并核对后执行。**

## 4. 核对参考应用的数据库就绪条件

此时应有 19 张平台表和 8 张应用表，共 27 张。确认 User 首账户门闩开放，Auth 会话表含 `replay_detected` 及 `ck_auth_session_replay`，Permission 写锁存在。Organization 的五张表和 Audit 事件表均须就绪。应用 V001 应已创建策略、策略审计、风险确认、授权办理登记、商品、仓库、用户范围及其明细表。范围主表必须同时有 read_mode、write_mode 和 version，明细表有 can_write。按[标准部署 Checklist](../标准部署Checklist.xlsx)记录结果。各 Starter 启动时按运行身份只读核验自身前提。部署方另行核对 DDL、授权、数据和实际版本。

**第 9 步。** 使用工作簿「数据库检查SQL」的 Q01–Q03，对照本批 SQL 逐项检查结构和控制数据。仅门闩和 Permission 写锁各一行且 id 为 1，门闩其余三列均为空。若门闩已闭合，不重复开户，先查明审批及提交结果。缺少必要结构或控制数据时停止部署。

**第 10 步。** 一次申请 bootstrap（临时开户）和 runtime（日常运行）两个数据库账号。DBA 按[账号授权模板说明](t04-deployment.md#2-首次开户与授权前检查)核对库、Host 和 partial_revokes，使用「账号授权模板」C12:C47 检查、创建、分权并核对 SHOW GRANTS。C44 为新装登记表列授权，C45 仅授本库 LOCK TABLES。随机密码经受控渠道分别交付。C49 的锁定命令留到第 17 步。

## 5. 部署密钥、首次开户与日常启动

**首次开户可使用 Java 中文向导。** 完成第 1–4 节并取得实际批准后，在 L3 根目录执行下方命令。若已取得独立工具包，请调整为本批 JAR 的路径。向导要求应用声明开户协议 1。

```bash
java -jar bootstrap-tool/target/bootstrap-tool.jar --jar server/target/reference-server-0.1.0-SNAPSHOT.jar
```

回车默认 `local`、`127.0.0.1` 和 `3306`。仅字面 `127.0.0.1` 使用 TLS REQUIRED，只加密，不校验证书身份。不要用此地址转发到远程数据库。

远程或自定义环境请配套更新工具和应用。下例从独立交付目录启动，第二步仍可修改预填值。

```bash
java -jar bootstrap-tool.jar --jar reference-server-0.1.0-SNAPSHOT.jar \
  --profile customer-a --host mysql.example.internal
```

单个 Profile 只选择受控包内配置，不能任意导入或改变开户数据源。其余地址（含 `localhost`）强制 VERIFY_IDENTITY，须使用与证书匹配的域名或 IPv4。默认采用同一 JVM 信任库。私有 CA 可在第二步指定独立 JKS 绝对路径或追加 `--trust-store "$CA_JKS"`，预检和子进程使用同一信任来源。独立 `--check-db` 不验证应用 Profile。

Docker 端口映射后的 MySQL 匹配来源可能不同于 localhost，请 DBA 按实际 Host 核对专用账号。使用 bootstrap 账号通过 JDBC 预检，初始化或校验 Auth 密钥并保留实际绝对目录。填入获批部署主体 ID、审批编号、登录名和显示名，首账户密码只在无回显提示输入两次（默认至少 15 个 Unicode 码点）。复核摘要后输入 `yes` 确认，直接回车取消。成功后不要再次执行下方的开户命令，直接转到本节“首次授权”。操作、自动化秘密行序与异常恢复见 [bootstrap-tool 指南](../bootstrap-tool/README.md)。生产须由可信部署控制面核实制品、授权和信任配置，使用外部批准目录或按实际要求调用原生入口。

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

**一次性开户。** 可信部署控制面先认证本次作业的执行者、审批具体开户目标，绑定真实正整数审计主体 ID。以下 Bash 片段演示已授权本机部署账户的操作。请从交互 Bash 执行，关闭命令跟踪。正式环境由控制面准备并投递批准文件，Web 服务使用另一低权限账户。普通调用者不可替换挂载或访问引导数据库凭据。输入真实审批和账户资料，每行一个值。

```bash
(
  set +x
  set -e
  umask 077
  export REFERENCE_DEPLOYMENT_DIR="$HOME/.reference-app/first-account"
  mkdir -m 700 "$REFERENCE_DEPLOYMENT_DIR"
  read -rp '部署主体 ID ' actor
  read -rp '审批编号 ' approval
  read -rp '获准开户的登录名 ' login
  read -rp '显示名 ' nickname
  printf 'actorId=%s\napprovalId=%s\nusername=%s\nnickname=%s\n' "$actor" "$approval" "$login" "$nickname" > "$REFERENCE_DEPLOYMENT_DIR/approval.properties"
  chmod 400 "$REFERENCE_DEPLOYMENT_DIR/approval.properties"
  read -rp '已核对的本地 MySQL 端口 ' db_port
  read -rp '已核对的目标数据库名 ' db_name
  export SPRING_DATASOURCE_URL="jdbc:mysql://127.0.0.1:${db_port}/${db_name}?sslMode=REQUIRED"
  read -rp '临时开户数据库账号 ' SPRING_DATASOURCE_USERNAME
  read -rsp '临时开户数据库账号密码 ' SPRING_DATASOURCE_PASSWORD
  printf '\n'
  export SPRING_DATASOURCE_USERNAME SPRING_DATASOURCE_PASSWORD
  SPRING_PROFILES_ACTIVE=local java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar --bootstrap-admin
)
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

**首次授权。** 向导和原生作业均需核对退出码、实际 userId、approvalId 和 Q04。DBA 按[部署说明](t04-deployment.md#2-首次开户与授权前检查)执行 Q01、Q05、Q06 并复核审批和部署历史。获批 DBA 直接在同一专用连接执行零参数 V002，禁止自动重连，首错停止并回滚或关闭连接。按[提交与复查步骤](t04-deployment.md#3-执行并核对-v002)核对 Q07–Q09 及回执，确认实际首账户、系统角色、28 项权限与策略、查看和维护均为显式 `ALL` 及版本 1，范围明细为空。结果不明先核实，不重跑。

使用 runtime 验证连接和时间，由 DBA 完成[登记表列授权与首用前检查](../sql/upgrade/UXR3.md#运行授权与复核)并核实 `UXR3_FRESH_CHECKED`，再按[第 16–17 步](t04-deployment.md#4-撤回部署身份与正常运行)关闭临时连接、锁定 bootstrap 并回收临时权限及批准材料。保留 runtime 和有效 Auth 密钥。门闩永久保留，遗失密码须走另行授权的恢复流程。

#### 认证授权与资料查询

- 先核[本次制品](status.md#现行制品基线)及[接入条件](architecture.md#普通资料请求如何核权)。同坐标快照须按包内实际内容核对 User、Auth、Permission、Organization 及使用时的 Tenant。此次没有数据库结构、初始化、动作码或列权增量。不要重跑开户、全量授权或覆盖已有范围。
- 在线 Bearer 认证要求同一权威主库、JDBC 事务管理器、InnoDB 和实际生效的短只读 `SERIALIZABLE`。本人摘要及服务状态也使用这段认证。核菜单、资料入口的动作映射，核授权后撤权、先撤再办、本人范围调整、账号停用及组织停用冲突。治理写可能同时使用业务连接和独立已提交读连接，按实际并发核连接池。
- 替换认证、授权或组织实现时，复核在线认证是否实际核过账号及资格版本、[限定动作](../../platform-parent/docs/guides/l2/permission.md#仅查本次需要的动作)是否实现、组织回调是否自行满足权威读取和事务要求。切换组织来源前一并替换 L3 同库名称、节点锁定与祖先查询。客户定制 Controller 迁入本版时，按[普通入口示例](architecture.md#普通资料请求如何核权)补动作映射并验证拒绝路径。不同主库、外部变权或多个写实例不能直接沿用。
- 在隔离环境按[复核入口](warehouse-verification.md#请求授权与并发)验证。若失败，暂停切换并核实已提交的业务和授权。回退按上一批服务、制品和适配代码整套恢复，不回滚真实授权或重置客户数据。

#### WP05 装配核对

- 在隔离验证中，按[调用及兼容清单](evidence/wp05/reliability-stage1/callers.md)分别核对旧入口拒绝、新协议八向办理和未涉及的原入口。检查代理保留协议头、禁缓存和禁改写，关闭写请求自动重试。按代表性规模核对普通及敏感绑定、角色恢复和收权。分别记录核对、登记、执行、查证、伴随等待及最终审计，浏览器耗时另计。超时按[值守说明](administration.md#办理结果与值守)先查本号。原 [10 秒等待及规模记录](evidence/wp05/stage5/cost.md)限当时页面和制品。

- UX-R3 的本人列表使用 GET `/api/admin/grants/v1/operations/history`。仅该入口可传一个 `X-Grant-After`，首页省略。代理原样转发，不记录头值，不缓存、改写或拼接。上线前在隔离环境经实际代理验证至少 21 条可见办理，前后页无重复、返回第一页和末页禁用正常，并核实[失效定位处理](administration.md#授权办理与查证)。
- 确认新服务使用同批 User、Permission API、Starter、默认服务和经审核的 L3 授权适配器。核对五份模块最终版、V001、V002 或相应增量，以及复核 SQL、服务包和页面摘要。确认 User 资格批读、Permission 精确目录批读、反查和锁内事实核验均由匹配实现提供。禁止只凭 SNAPSHOT 坐标换包。
- 标准 L3 的管理页面和权限目录显式取 20 条。检查 `platform.pagination.max-page-size`（默认 100）、专用覆盖 `platform.web.max-page-size`、`platform.mybatis.max-page-size` 和额外的 `PageSizeLimit`。Web 与实际持久层生效上限都须至少 20。任一不足时修正限制项，重启后复查权限两页 20＋8 及授权预览。独立 L2 客户仍可设较低上限。
- 让目录服务的计数和取页使用同一主库事务。标准应用只配置一个主数据源。自定义读写路由须额外验证外层只读事务挂起、主库连接与副本延迟，不能据单节点结果保证副本一致性。
- 登录和刷新会写库，升级时先按[UX-R3 回退与恢复规则](../sql/upgrade/UXR3.md#异常和回退)决定何时转入业务核验。仅有完整读取的用户查人成功仍可能混装。由系统管理员核实菜单、完整列表、目录每页 20 条、权限 20＋8、系统绑定及实际管理动作，查清任何 503。服务、数据库、平台件、页面、代理和处置流程全部核准后，先隔离旧实例，通知关闭旧标签页，同步静态文件并更新缓存。按[用户目录启用核对](#用户目录启用核对)验证新旧入口。

**日常启动后端。** 以下 Spring Boot YAML 仅用于可信本机开发。IDEA 可在 `server/src/main/resources/application-local.yml` 使用。替换所有中文占位符，数据库限本机回环，运行账号填写 runtime 的实际名称。`origin` 使用前端完整协议、主机和端口（如 `http://127.0.0.1:5173`），不带路径。密钥使用开户时核验的实际绝对目录。

```yaml
spring:
  datasource:
    driver-class-name: com.mysql.cj.jdbc.Driver
    url: "jdbc:mysql://<数据库IP或域名>:<数据库端口>/<数据库名称>?sslMode=DISABLED&allowPublicKeyRetrieval=true"
    username: "<数据库运行账号>"
    password: ${DB_PASSWORD}
reference:
  auth:
    origin: "<前端访问地址>"
    keys-directory: "<密钥文件目录>"
```

保留字面量 `${DB_PASSWORD}`，在启动环境中通过受控秘密提供器安全注入 `DB_PASSWORD`。不得将密码填入 YAML、命令行、日志或共享运行配置。IDEA 将 Active profiles 设为 `local`，运行主类 `com.platform.reference.ReferenceApplication`。确认 Tomcat 默认回环监听 8080，数据库、密钥及表结构检查通过，未启用开户模式。

本地运行 JAR 时，构建后修改的资源不会自动生效。可将同一 YAML 保存为受保护的外部 `application-local.yml`，从该文件所在目录运行下方命令。`APP_JAR` 为已核验服务包的绝对路径，`DB_PASSWORD` 在启动前安全注入。若选择重新构建，须重新核对制品及摘要。

```bash
java -jar "$APP_JAR" --spring.profiles.active=local
```

生产将来源配置为实际 HTTPS Origin，采用同源反向代理和带证书验证的 MySQL 连接，关闭 local profile，限制后端直连和数据库接入。普通 Web 模式要求关闭 `platform.user.bootstrap-enabled`。日志采集排除请求正文、请求及响应 Cookie、Authorization、JDBC 参数和密钥文件内容。API 返回的 `X-Request-Id` 用于关联故障。

## 6. 启动前端及浏览器登录

在 L3 根目录的新终端执行 `cd web`，先用 `node -v` 核对版本。要求 Node.js 22.x 且 ≥ 22.16.0，pnpm 10.20.0，见 [package.json](../web/package.json) 和 [.nvmrc](../web/.nvmrc)。若版本不符并已安装 fnm，以 zsh 为例，先初始化当前终端，再切换版本。尚未安装 22.16.0 时在 `fnm use` 前先执行 `fnm install 22.16.0`。

```zsh
eval "$(fnm env --shell zsh)"
fnm use 22.16.0
```

在同一 `web/` 终端核对版本，再安装并启动。首次安装后若依赖未变，通常只需运行最后一行。

```bash
node -v
corepack pnpm --version
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

使用 Vite 实际输出的本地地址。若端口变化，同步调整后端 `reference.auth.origin` 并重启。

管理操作及角色分配方法见[管理后台使用说明](administration.md)。用支持 Web Locks 的浏览器打开 [工作台](http://127.0.0.1:5173/)，输入刚刚创建的用户名和密码。核对顶栏用户名，点工作台「服务状态」查看应用和请求编号。重新加载页面，再打开第二个同源标签页。退出后所有标签页回到登录入口。401 凭据失效、403 权限、来源或 CSRF 拒绝、503 权威依赖不可用有不同含义。普通读取中断时可按提示重新核验原会话。其他情况按提示重新登录。若提示服务端注销未确认，保留请求标识供受控运维查询，旧会话可能仍有效。

登录时，账户不存在、密码不匹配、账户不具备资格及冷却中的请求统一返回 HTTP 401 / `AUTH_LOGIN_REJECTED`。比较器执行故障由 Auth 转为 HTTP 503 / `AUTH_UNAVAILABLE`，不签发凭据、不增加失败次数，也不会清零已有失败次数或绕过冷却。登录响应不显示开户密码规则及内部原因。两种响应仍可被外部区分，部署方应继续执行登录限流和异常监测。

**仅在独立练习库完成第 20–22 步。** 勿在生产库造测试数据。UX-R3 要先核对配套页面、服务和登记表。先查看「我的授权办理」，遇到超时或关窗按[办理结果与值守](administration.md#办理结果与值守)核实，再查当前关系并由目标岗位核对实际可用权限。早于 grant-v1 的 WP05 页面不能办理八向写入。review-03 已使用 grant-v1，仍可能发起写入，须同步撤下旧静态文件并关闭旧窗口。不要依赖协议拒绝隔离旧页面。

1. 首账户核对管理菜单和 28 项权限。创建普通角色和测试账户，用匹配版本核验[登记、敏感确认、查证、停止及收回](administration.md#授权办理与查证)。普通角色不可获得 `organization:manage`、`warehouse:scope:manage` 等核心权限。
2. 新增、编辑和移动组织节点，在有效组织下创建两座仓库。新增商品，核对商品和仓库的编辑、启停与查询。商品编码、基本单位和仓库编码创建后固定。停用仍有关联启用仓库的组织应被拒绝。
3. 按[岗位示例](administration.md#给同事开通仓库)为两名员工配置不同范围，分别用独立浏览器核对列表总数、详情和逐仓编辑资格。另用可集中建档但无维护范围的账户建仓并核对回执。全仓查看、仅维护北京的同事应看到新仓且只读。撤销范围后原会话刷新应失去对应访问权。由 DBA 执行 Q10，核对操作人、目标、两套前后范围、同一版本及当地时间，再退出登录。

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
| 8080 或 5173 已占用 | 先检查占用者，确认替代端口可用。按[第 5 节](#5-部署密钥首次开户与日常启动)准备外部 YAML、服务包路径和密码注入，从配置文件所在目录执行 `SERVER_PORT=18080 REFERENCE_AUTH_ORIGIN=http://127.0.0.1:15173 java -jar "$APP_JAR" --spring.profiles.active=local`。在 `web/` 执行 `L3_API_PROXY_TARGET=http://127.0.0.1:18080 corepack pnpm dev --port 15173`，打开 `http://127.0.0.1:15173`。 |
| 本地 HTTP 启动被拒绝或缺少 Origin | 核对活动 Profile、配置文件加载位置、回环监听和回环 Origin（完整协议、主机及实际端口，无路径）。构建后修改的资源须按第 5 节外置或重新构建。其他环境显式提供 HTTPS Origin 和密钥目录。 |
| 页面显示 HTTP 5xx 或连接失败 | 在 Network 核对代理请求、返回码和 `X-Request-Id`，保留可用的请求编号、`traceId`、操作和时间。检查 JAR 进程、代理目标、端口与回环地址。排除故障并确认当前身份后可重试只读查询。HTTP 200 时仍需核对业务码。 |
| 保存、授权等写操作后页面报错 | 先区分提交和刷新。已确认成功但刷新失败时，只重新读取。提交后未收到明确回执，不能根据 503 或断网判断已回滚。先由有权人员核对业务记录及必要审计，结果未明时不要重复提交。当前状态不能单独证明原请求是否成功。见[办理结果](architecture.md#wp02-错误提示与办理结果)及[异常处理示例](administration.md#调岗与异常处理)。 |
| 驱动连接、认证或迁移失败 | 核对 JDBC 端口、数据库名、密码所属账号、MySQL 版本和实际 grants。按第 4 节核对运行所需的业务结构、约束和门闩；单独执行 `MySqlConnectionIT` 检查应用账号。 |

### 用户目录启用核对

1. 先核对 [升级、回退与首次写入](../sql/upgrade/README.md)和[岗位资格](administration.md#给同事开通职责)。部署检查用批准的验证环境与账号。服务端需消费支持目录的 L2 User 制品，替换管理服务也须实现目录方法。同步更新服务、前端静态文件和缓存。保留原只写调用方的升级处置记录，勿以扩大读取权解决兼容问题。
2. 目录计数和取页必须使用同一主库快照。确认实际数据源路由，禁止把查询分发到只读副本。标准 L3 的 Web 和持久层生效页长上限均须至少 20。若其中任一低于 20，调整对应配置 `platform.web.max-page-size`、`platform.mybatis.max-page-size`（环境变量 `PLATFORM_WEB_MAX_PAGE_SIZE`、`PLATFORM_MYBATIS_MAX_PAGE_SIZE`），在验证环境重新启动并复查。其他 L2 客户的较小上限不受这一要求影响。
3. 用获准账户实际访问 `GET /api/admin/user-directory?pageNumber=1&pageSize=20`。须为 200，data.request 返回页码 1、页长 20，首屏人数为总数与 20 的较小值，摘要只有六项。显式 20 被拒绝就暂停启用。只验缺省请求不能发现较小的生效上限。404 先核对服务版本及路径，500 结合关联号检查提供方与替换实现。403 核对身份和两项读取，503 检查权威依赖。禁止回退到旧完整列表。
4. 分别核对仅目录与完整读取岗位的菜单、资料边界、目标条件和独立动作。以同一目标检查角色预览和仓库预览，后者须带匹配的 subjectId 与 proposal。页面或服务不配套时暂停操作。验证查询响应禁缓存，反向代理、访问日志、诊断、SQL 及采集工具不保留查询串或原文。本工程的 Vite 代理会在上游出错后移除诊断 URL 的查询串。不要在含真实人员资料的环境开启 Vite 请求调试、代理原文或 SQL 参数日志。客户环境无法控制 GET 地址留存时暂停开放，另行评审协议和恢复规则。
