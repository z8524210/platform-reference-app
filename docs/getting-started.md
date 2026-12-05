# 本地运行参考应用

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

## 2. 准备 Maven 制品和应用

先取得当前应用 POM 所声明的平台 BOM、父 POM 和运行依赖。客户可以使用团队交付的 Maven 仓库或制品。开发者如有对应修订的 `platform-parent` 源码，可自行在该工程根目录安装本应用依赖。

```bash
git status --short --branch
git rev-parse HEAD
mvn -B -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter -am -DskipTests install
```

确认 Maven 使用预期的 settings、镜像和本地仓库。相同 SNAPSHOT 坐标可以对应不同内容，需核对来源修订及批次。若使用隔离仓库，各 Maven 命令均传入同一 `"-Dmaven.repo.local=$REPO"`，其中 `REPO` 为绝对路径。需要运行第 5 节的后端和开户命令时，在 L3 根目录执行 `mvn -B -f server/pom.xml clean verify`，仅导出 SQL 时可直接进入第 3 节。

## 3. 导出并审核 SQL

从 L3 根目录在子 Shell 运行以下命令。示例配置选取本工程的 `server/pom.xml` 及 `user,auth`。如输出目录已存在，保留上次成果，复制工具的 `configs/reference-app.properties`，将副本中的 `output` 指向新目录。

```sh
(
  set -e
  cd ../platform-sql-exporter
  ./export-sql.sh configs/reference-app.properties
  cd target/delivery/reference-app
  shasum -a 256 -c checksums.sha256
)
```

将整个输出目录交给 DBA。Linux 可在交付目录用 `sha256sum -c checksums.sha256` 核验文件。阅读交付目录中的 `README.md` 和 `manifest.txt`，核对 MySQL 8.4 环境、目标库名和实际对象。详情见 [独立工具使用说明](../../platform-sql-exporter/README.md)。

- **新空库只需部署业务结构**：使用 Navicat 连接已核对的目标库，按交付 README 的顺序逐个「运行 SQL 文件」；也可在 MySQL 客户端逐个 `SOURCE`。每个文件成功后再执行下一个，最后核对表、列、索引和门闩。MySQL DDL 可能隐式提交，失败时停止并核对已完成对象。首次部署本参考应用并计划启动服务，请先阅读第 4 节，选择能记录真实迁移历史的安装路径再执行 DDL。
- **已有数据库**：先备份，在副本核对上次交付清单、实际版本、扩展字段、索引和约束。只向目标库发布经审核的新增版本。使用 Flyway 管理历史的库沿用同一历史链，由对应的受控部署路径执行新增脚本。结构或历史无法确认时保留现场，请 DBA 与模块所有者复核。

## 4. 核对参考应用的数据库就绪条件

**手工执行四个业务 SQL 后，新库仍不能直接启动 T03。** SQL 文件会创建业务对象，Flyway 历史由受控迁移流程记录。现有 Starter 启动检查如下。

| 使用入口 | 必需的历史与业务对象 |
| --- | --- |
| 首次开户和 Web 使用的 User | `UserSchemaValidator.verify` 要求 `flyway_user_history` 恰有一条匹配的成功 V1（原 V1 SQL 且 checksum 非空，或合法的 V1 BASELINE），且无失败行。还检查 `user_bootstrap.id=1`、完整用户名唯一索引和运行所需列。当前交付还包含 V2 注释迁移。 |
| Web 使用的 Auth | `AuthStore.checkSchema` 检查 `flyway_auth_history` 中 V1、V2 指定 SQL 名称的成功记录及非空 checksum，并探测四张 Auth 表的必要列，包括 `auth_session.replay_detected`。仅有 BASELINE 行无法满足检查。 |

R02 已移除 L3 自动迁移执行器。首次从空库部署时，在执行 DDL 前由部署方确认能满足上述真实历史要求的受控流程。已手工建表且缺少历史时，暂停开户及 Web 启动，由负责人和 DBA 评估接管方式，保留业务对象和历史。交付包的 SHA-256 不能替代数据库历史。数据库运行契约解耦及 Flyway 全面移除仅登记为后续候选。

**负责人在既有 `referencelocal` 的 Navicat 核对步骤**。T03 人工核验当前暂停。待负责人决定恢复后，先连到预期开发实例，使用只读查询核对目标与对象，以下示例不修改数据库。

```sql
SELECT DATABASE() AS current_schema, VERSION() AS mysql_version;
SHOW TABLES;
```

确认库名为 `referencelocal`，能看到三张 User、四张 Auth 业务表和两张历史表之后，再检查记录。

```sql
SELECT version, type, script, checksum, success
FROM flyway_user_history ORDER BY installed_rank;
SELECT version, type, script, checksum, success
FROM flyway_auth_history ORDER BY installed_rank;
SHOW INDEX FROM user_account;
SHOW CREATE TABLE auth_session;
SELECT id, first_user_id, closed_at FROM user_bootstrap WHERE id=1;
```

对照本批清单和原部署记录。已完整部署同批 V1/V2 且结构一致时，直接复用库与已有密钥或账户。门闩已闭合时跳过首次开户。发现历史缺失、失败、对象漂移或未知版本，停止后续操作，由 DBA 在备份副本核查；不得重放历史建表 SQL、手工写历史行或关闭 Starter 检查。

**启动用数据库权限**。新部署由 DBA 创建独立开户账号 `reference_bootstrap` 和运行账号 `reference_runtime`，安全投递密码。已有账号先检查 grants。新库可用下列前两行生成并安全保存专用密码，已有账号跳过创建语句。其余授权由 DBA 在业务表及真实历史就绪后按实际库名和 host 执行。完成后回到 L3 根目录继续第 5 节。

```sql
CREATE USER 'reference_bootstrap'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER 'reference_runtime'@'localhost' IDENTIFIED BY RANDOM PASSWORD;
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
| BOM 或父 POM 无法解析、依赖版本缺失 | 检查平台 HEAD、`mvn -version`、Maven settings 和库路径。按第 2 节获取本批制品或在同一仓库完成平台 `install`。怀疑旧 SNAPSHOT 混用时使用全新的隔离库。 |
| 离线模式缺第三方构建插件 | 关闭首次构建的离线模式，使用可达的 HTTPS Maven Central 或组织镜像。确认 Boot 父 POM、驱动、Surefire provider 和 Maven 插件已下载后才使用 `-o`。 |
| pnpm 版本、Node engine 或锁文件报错 | 核对 `node -v`、`corepack pnpm --version` 和 `web/.nvmrc`，在 `web/` 下安装；保留锁文件，先排查网络和 registry。 |
| 8080 或 5173 已占用 | 先检查占用者。可从 L3 根执行 `SERVER_PORT=18080 java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar`，同时从 `web/` 执行 `L3_API_PROXY_TARGET=http://127.0.0.1:18080 corepack pnpm dev --port 15173`，打开前端实际端口，并同步调整 REFERENCE_AUTH_ORIGIN。 |
| 页面显示 HTTP 5xx 或连接失败 | 在 Network 核对代理请求、返回码和 `X-Request-Id`。检查 JAR 进程、代理目标、端口与回环地址，修正后点击重试。HTTP 200 时仍需核对业务码。 |
| 驱动连接、认证或迁移失败 | 核对 JDBC 端口、数据库名、密码所属账号、MySQL 版本和实际 grants。按第 4 节只读核对两份历史和业务结构；单独执行 `MySqlConnectionIT` 检查应用账号。 |

P01 历史空清单和组合专项须使用该次归档的制品及源码，命令和摘要见 [P01 报告](evidence/t03-p01/README.md)。原 T03 认证、数据库与浏览器验证见 [T03 验收报告](evidence/t03/README.md)。
