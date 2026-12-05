# 本地运行参考应用

首次部署按第 1–6 节操作。已完成部署的日常开发只需第 5 节的运行环境和第 6 节的前端服务。浏览器在同一来源下访问登录页、工程概览及当前账户。

## 1. 环境与目录

以下命令面向 macOS/Linux、Bash 与 Maven。新开终端时先进入 `platform-reference-app` 根目录。开发机需要 JDK 17 或 21、Maven 3.6.3+、Node 22.16.0、pnpm 10.20.0 和独立的 MySQL 8.4 开发实例及管理员使用的 MySQL 客户端。本次验收使用 MySQL 8.4.13。迁移交付包的研发构建需要 Python 3，自动化实库验收另需 Docker。IDEA 断点调试使用与命令行一致的 JDK。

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

## 2. 安装平台快照

开发者持有当前获准的 `platform-parent` 源码时，从 L3 根执行以下命令。先核对平台工作树与本期修订，再把该源码的所有 POM 和 JAR 安装到自己的 Maven 本地仓库。T02 原始制品摘要及构建修订见专项证据。同版本 SNAPSHOT 的内容可以变化。

```bash
git -C ../platform-parent status --short --branch
git -C ../platform-parent rev-parse HEAD
mvn -B -f ../platform-parent/pom.xml -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter -am -DskipTests install
mvn -B -f server/pom.xml clean verify
```

平台 `install` 用于生成本地依赖；L3 构建只读取 Maven 仓库。已获得同一批次制品的开发机可以从后两条命令开始。平台 BOM 和各级父 POM 都需要安装。IDEA 与两个 Maven 工程应使用同一个 settings 和本地仓库。使用新建的隔离仓库复验时，给上述**每一条** Maven 命令加同一个 `"-Dmaven.repo.local=$REPO"`，其中 `REPO` 是新建目录的绝对路径。第三方依赖可经已配置的 HTTPS Maven 镜像解析。本轮两个隔离库、平台资源及 SQL 摘要见[P01 平台制品记录](evidence/t03-p01/platform.txt)。

## 3. 一次性准备数据库和三个账号

以下示例针对本机 MySQL 8.4、新建库和独立账号。DBA 按实际数据库来源限制 host，安全保存数据库生成的密码。迁移、引导和日常 Web 服务各自持有对应秘密。迁移需要库级 SELECT 进行全库对象检查，DDL 权限只授予获批对象。

```sql
CREATE DATABASE referencelocal CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'reference_migrator'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER 'reference_bootstrap'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER 'reference_runtime'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT ON referencelocal.* TO 'reference_migrator'@'localhost';
GRANT CREATE, INSERT, UPDATE, INDEX ON referencelocal.flyway_user_history TO 'reference_migrator'@'localhost';
GRANT CREATE, INSERT, UPDATE, INDEX ON referencelocal.flyway_auth_history TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.user_account TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.user_credential TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.user_bootstrap TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.auth_session TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.auth_refresh_token TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.auth_login_attempt TO 'reference_migrator'@'localhost';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.auth_audit TO 'reference_migrator'@'localhost';
```

执行第 4 节迁移后，由 DBA 在同一实例授予以下表权限。普通 Web 进程只能读取 User 数据。引导作业只消费 User，完成后锁定其专用数据库账号。

```sql
GRANT SELECT ON referencelocal.flyway_user_history TO 'reference_bootstrap'@'localhost';
GRANT SELECT, INSERT ON referencelocal.user_account TO 'reference_bootstrap'@'localhost';
GRANT SELECT, INSERT ON referencelocal.user_credential TO 'reference_bootstrap'@'localhost';
GRANT SELECT, UPDATE ON referencelocal.user_bootstrap TO 'reference_bootstrap'@'localhost';
GRANT SELECT ON referencelocal.flyway_user_history TO 'reference_runtime'@'localhost';
GRANT SELECT ON referencelocal.flyway_auth_history TO 'reference_runtime'@'localhost';
GRANT SELECT ON referencelocal.user_account TO 'reference_runtime'@'localhost';
GRANT SELECT ON referencelocal.user_bootstrap TO 'reference_runtime'@'localhost';
GRANT SELECT ON referencelocal.user_credential TO 'reference_runtime'@'localhost';
GRANT SELECT, INSERT, UPDATE ON referencelocal.auth_session TO 'reference_runtime'@'localhost';
GRANT SELECT, INSERT, UPDATE ON referencelocal.auth_refresh_token TO 'reference_runtime'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON referencelocal.auth_login_attempt TO 'reference_runtime'@'localhost';
GRANT SELECT, INSERT ON referencelocal.auth_audit TO 'reference_runtime'@'localhost';
```

## 4. 交付数据库迁移及 SQL 文件

**构建。** 在 L3 根目录运行 `ops/migration/build-delivery.sh`。正式包在 `ops/migration/target/delivery/migration/`。交付目录中有启动脚本、可执行 JAR、公开配置示例、指南和第三方声明索引。单独运行 Maven package 生成用于后续组装的中间制品，构建完整交付目录请使用上述脚本。部署机仅需 Java 17 或 21。再次构建可指定全新输出目录，例如 `ops/migration/build-delivery.sh application ./migration-next`。使用隔离 Maven 仓库时，将 Maven 参数放在 `--` 之后。

**部署。** 从 L3 根目录进入交付目录后运行下列命令。正式清单为 `modules=user,auth`。先将同目录 `migration.properties.example` 复制为 `migration.properties`，填写已审核的 schema、JDBC URL、专用迁移账号。非默认配置可由 `MIGRATION_CONFIG` 指定，显式路径缺失会失败。三个同名含义的环境变量 `MIGRATION_SCHEMA`、`MIGRATION_URL`、`MIGRATION_USERNAME` 分别优先于文件。密码由终端无回显输入，或由部署密钥机制注入 `MIGRATION_PASSWORD`。不要写入属性文件、URL 或命令参数。JDBC URL 使用单主机、显式库名。支持的连接参数为 `sslMode`、`allowPublicKeyRetrieval`、`connectionTimeZone`、`forceConnectionTimeZoneToSession`、`characterEncoding`、`connectTimeout`、`socketTimeout`、`enabledTLSProtocols`、`tlsVersions`、`trustCertificateKeyStoreUrl`、`trustCertificateKeyStoreType`。已有部署使用其他参数时需先复核。

```sh
cd ops/migration/target/delivery/migration
cp -n migration.properties.example migration.properties
# 按部署单在 migration.properties 填写 JDBC 地址、库名和迁移账号
read -rp '本次真实部署审批编号 ' APPROVAL_ID
./migrate.sh baseline-0 "$APPROVAL_ID"   # 只在全新空库首装
java -jar migration.jar validate
./migrate.sh info
./migrate.sh                            # 重跑核对执行数为 0
```

`java -jar migration.jar migrate` 与默认 Shell 动作相同。非空清单核对目标、锁和对象后，首次安装执行全部批准版本，合法升级只执行待迁移版本，重跑的执行数为 0。`info` 只读显示历史、已执行及待执行版本；`validate` 在有待执行版本时也会返回非零。非零退出时保留现场，按输出的已完成、失败、未执行模块核对历史与结构，MySQL DDL 可能已部分提交。共库中新增能力时，须由 DBA 审核备份、数据、保留对象名称及约束，由已获审批的部署者运行 `./migrate.sh 模块 baseline-0 "$APPROVAL_ID"`。对首次安装多个新模块的全新空库，可用一条显式审批命令 `./migrate.sh baseline-0 "$APPROVAL_ID"`。工具在同一部署锁内用普通迁移安装首个模块，随后为其他模块分别记录该审批的 0 基线并执行全部脚本。已有对象时整批初始化被拒；可按模块逐项审批。已初始化的多模块库可直接用默认命令统一升级。普通迁移不会隐式记录基线。

**离线 SQL。** 以下命令任选一条，每次使用新目录。父目录须已存在，路径由部署账号或系统管理员控制，避免共享写入权限和不受信任的 ACL。默认位置为当前工作目录的 `sql-export/`，显式相对路径也从调用者的工作目录解析。导出无需数据库配置、密码或 MySQL 服务。

```sh
./migrate.sh export
java -jar migration.jar export --output ./customer-sql
```

在有 SQL 的导出目录内，用 `shasum -a 256 -c checksums.sha256`（Linux 可用 `sha256sum -c`）核验。依照 `README.md` 中的模块及版本顺序，用 Navicat 在选定库中逐个运行文件，或在 mysql 客户端中逐个 `SOURCE 文件路径`；在每个文件后核对结果。清单 `manifest.txt` 记录 Maven 坐标、原路径与 SHA-256。存量库须先审查结构、数据和已执行版本。手工执行不会生成 Flyway 历史，后续切换须经过结构核对和基线审批。正式导出包含两个模块各自的 V1、V2 原始 SQL。

**User 专项。** 研发人员单独运行 `ops/migration/build-delivery.sh user-verification`，结果在 `ops/migration/target/delivery/user-verification/`。该目录的 `./migrate.sh export` 导出 User V1/V2。需要实库验证时，仅对专用的 MySQL 8.4 测试库配置专用迁移账号。DBA 对目标库直接授予 SELECT，对 `flyway_user_history` 授予 CREATE、INSERT、UPDATE、INDEX，对 `user_account`、`user_credential`、`user_bootstrap` 授予 CREATE、ALTER、INSERT、REFERENCES。含下划线或百分号的库名须按服务器 `partial_revokes` 规则准确授权。保留仅有 V1 的旧库现场，升级须专项核验。User 专项与当前后端启动相互独立。

### 研发人员选择、审核和构建

已有批准锁时，直接从 L3 根运行 `ops/migration/build-delivery.sh`。业务装配或迁移资源有变化时，先在应用真实 Maven 依赖中引入获准 Starter，再编辑 `ops/migration/plans/application.properties`。本轮正式选择为 `modules=user,auth`。资源位置、表约束、部署锁和 SQL 摘要由制品提供。

以下命令从 `ops/migration` 执行。候选与交付目录都使用新路径；同一流程也适用于独立开发和 CI。

```sh
./build-delivery.sh plan
diff -u plans/application.lock.properties target/plans/application.candidate.properties
# 审核模块、来源、原 SQL/描述摘要、对象、锁和获准起点之后，再执行此步。
cp target/plans/application.candidate.properties plans/application.lock.properties
./build-delivery.sh
```

`diff` 返回 1 表示发现差异，应逐项核实。候选生成不更新批准文件，正式构建用实际 Maven 输入重算并拒绝漂移。旧锁已通过且输入相同时可直接构建。已有默认输出时可指定新路径，例如 `./build-delivery.sh plan application target/plans/review-2.properties`、`./build-delivery.sh application target/delivery/migration-2`。不要复制一次失败构建的候选以绕过审核。

### 客户自有 SQL 与独立组合专项

客户应用薄 JAR 或实际运行依赖中的普通 Maven JAR 均可承载自有 SQL。每个 JAR 提供一份 `src/main/resources/META-INF/platform/migration.properties` 和一个模块目录，选择清单只登记模块标识。参考夹具将自有 SQL 放在 `db/customer/demo`，描述声明 `module=demo-business`、`location=db/customer/demo`、`requires=auth` 及所拥有的表、列、索引。它从 Maven 消费 User/Auth 原始 Starter，复用同一个执行器。实际项目将这两种资源放入自己的应用或自有依赖，再按上一节审核正式清单。

从 `ops/migration` 验证组合时执行以下命令，已批准的专项锁位于 `plans/fixture-verification.lock.properties`。专项只使用独立验收库。

```sh
./build-delivery.sh plan fixture-verification
diff -u plans/fixture-verification.lock.properties target/plans/fixture-verification.candidate.properties
./build-delivery.sh fixture-verification
./target/delivery/fixture-verification/migrate.sh export --output ./customer-sql
```

全新空库多模块首装使用上文显式审批的 `baseline-0`。Auth 仅接受由正式 V1 建立并与获准表定义匹配的旧库。User V1 仍走平台原专项审核。应用运行时启用条件或其他第三方 SQL 不能代替模块契约。正式构建与验收组合分别使用独立的装配和锁定文件。

**IDEA 调试。** 导入 `ops/migration/pom.xml` 以获得源码，构建交付包后在其目录运行下例。IDEA 新建 Remote JVM Debug 连接本机 5005，在 `MigrationJob.run` 或 `MigrationPlan.load` 设断点。使用完整 JAR 可以观察实际交付资源。

```sh
java -agentlib:jdwp=transport=dt_socket,server=y,suspend=y,address=127.0.0.1:5005 -jar migration.jar info
```

## 5. 部署密钥、首次开户与日常启动

**一次性签名密钥。** 在部署密钥管理位置生成 RSA 3072 位密钥。示例在当前 OS 用户的私有目录运行一次，成功后保留同一目录供重启使用。指定新的空目录，生产由部署控制面以只读挂载投递；运行账号仅可读。脚本适用于 Bash。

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

轮换时先发布新密钥文件，再原子替换同目录的 `keys.properties`。将旧的 kid 暂留在逗号分隔的 `trusted` 中；可选 `until.<kid>=<UTC Instant>` 约束旧公钥退役时刻，按现有会话策略定时移除。未知、过期及不可用密钥由 Auth 拒绝。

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

export SPRING_DATASOURCE_URL='jdbc:mysql://127.0.0.1:3306/referencelocal?sslMode=DISABLED&allowPublicKeyRetrieval=true'
export SPRING_DATASOURCE_USERNAME=reference_bootstrap
read -rsp '引导数据库账号密码 ' SPRING_DATASOURCE_PASSWORD; echo
export SPRING_DATASOURCE_PASSWORD
java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar --bootstrap-admin
unset SPRING_DATASOURCE_PASSWORD REFERENCE_DEPLOYMENT_DIR
```

命令通过无回显控制台读取新账户密码；部署流水线可由秘密提供器直接经 stdin 写入一行。默认至少 15 个 Unicode 码点，最多 1024 个 UTF-8 字节。User 在事务中完成账户、凭据及门闩写入。成功输出新主体 ID 与审批编号。失败退出非零；如果响应丢失，由可信 DBA 在对应库执行 `SELECT first_user_id,closed_by,closed_at FROM user_bootstrap WHERE id=1`，核对获准目标、闭合时点和审计主体，并通过真实登录核验。重复开户被拒绝。确认完成后，DBA 执行 `ALTER USER 'reference_bootstrap'@'localhost' ACCOUNT LOCK` 并撤回挂载。门闩永久保留；遗失密码须走另行授权的恢复流程。首个账户具有本人登录能力。

**日常启动后端。** 在应用根目录打开 Bash。每次新终端设置连接与密钥环境，使用低权限运行账号。

```bash
export SPRING_DATASOURCE_URL='jdbc:mysql://127.0.0.1:3306/referencelocal?sslMode=DISABLED&allowPublicKeyRetrieval=true'
export SPRING_DATASOURCE_USERNAME=reference_runtime
read -rsp '运行数据库账号密码 ' SPRING_DATASOURCE_PASSWORD; echo
export SPRING_DATASOURCE_PASSWORD
export SPRING_PROFILES_ACTIVE=local SERVER_ADDRESS=127.0.0.1
export REFERENCE_AUTH_ORIGIN=http://127.0.0.1:5173
export REFERENCE_AUTH_KEYS_DIRECTORY="$HOME/.reference-app/keys"
java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar
```

生产将来源配置为实际 HTTPS Origin，采用同源反向代理和带证书验证的 MySQL 连接，关闭 local profile，限制后端直连和数据库接入。普通 Web 模式要求关闭 `platform.user.bootstrap-enabled`。日志采集排除请求正文、请求及响应 Cookie、Authorization、JDBC 参数和密钥文件内容。API 返回的 `X-Request-Id` 用于关联故障。

## 6. 启动前端及浏览器登录

从 L3 根目录的新终端运行以下命令。首次安装依赖后，通常只需 `corepack pnpm dev`。

```bash
cd web
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

用支持 Web Locks 的浏览器打开 [工程概览](http://127.0.0.1:5173/)，输入刚刚创建的用户名和密码。核对当前账户与系统状态，再重新加载页面和打开第二个同源标签页。退出后所有标签页回到登录入口。401 凭据失效、403 来源或 CSRF 拒绝、503 权威依赖不可用有不同含义；不确定时按页面提示重新认证。若提示服务端注销未确认，保留请求标识供受控运维查询，旧会话可能仍有效。

## 7. IDEA 断点与停止服务

1. 在 IDEA 选择 **File → Open**，打开 `server/pom.xml` 作为 Maven 工程。将 Project SDK / Maven Runner JDK 设为 17 或 21，导入 Maven 依赖。若用了隔离仓库，在 IDEA 的 Maven 设置中使用同一仓库位置。
2. 停止命令行的后端以释放 8080。在 `com.platform.reference.ReferenceApplication` 建立本地 Application 或 Spring Boot 运行配置，通过本机运行配置注入第 5 节日常启动所列环境变量。不要勾选将带凭据的配置存入项目。
3. 在 `SystemStatusController.status()` 的返回语句设置断点，点击 **Debug**。浏览器刷新状态，IDEA 应停在该请求上。点击 **Resume Program** 后回到 Network 查看实际响应。调试暂停超过前端请求超时后，可恢复执行并在页面重试。
4. 开发结束时，前端、后端各自用 **Ctrl+C**，IDEA 用 **Stop**。关闭持有运行凭据的终端。

## 8. 常见问题

| 现象 | 排查方法 |
| --- | --- |
| BOM 或父 POM 无法解析、依赖版本缺失 | 检查平台 HEAD、`mvn -version`、Maven settings 和库路径。先在同一仓库完成步骤 2 的平台 `install`。怀疑旧 SNAPSHOT 混用时使用全新的隔离库。 |
| 离线模式缺第三方构建插件 | 关闭首次构建的离线模式，使用可达的 HTTPS Maven Central 或组织镜像。确认 Boot 父 POM、驱动、Surefire provider 和 Maven 插件已下载后才使用 `-o`。 |
| pnpm 版本、Node engine 或锁文件报错 | 核对 `node -v`、`corepack pnpm --version` 和 `web/.nvmrc`，在 `web/` 下安装；保留锁文件，先排查网络和 registry。 |
| 8080 或 5173 已占用 | 先检查占用者。可从 L3 根执行 `SERVER_PORT=18080 java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar`，同时从 `web/` 执行 `L3_API_PROXY_TARGET=http://127.0.0.1:18080 corepack pnpm dev --port 15173`，打开前端实际端口，并同步调整 REFERENCE_AUTH_ORIGIN。 |
| 页面显示 HTTP 5xx 或连接失败 | 在 Network 核对代理请求、返回码和 `X-Request-Id`。检查 JAR 进程、代理目标、端口与回环地址，修正后点击重试。HTTP 200 时仍需核对业务码。 |
| 驱动连接、认证或迁移失败 | 核对 JDBC 端口、数据库名、密码所属账号、MySQL 版本和实际 grants。使用匹配制品内的 `./migrate.sh validate` 检查迁移历史；单独执行 `MySqlConnectionIT` 检查应用账号。 |

P01 历史空清单和组合专项须使用该次归档的制品及源码，命令和摘要见 [P01 报告](evidence/t03-p01/README.md)。本轮正式认证、数据库与浏览器验证见 [T03 验收报告](evidence/t03/README.md)。
