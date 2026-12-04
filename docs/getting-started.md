# 本地运行参考应用

从本机浏览器打开工程概览，可以看到一次实际 HTTP 请求返回的应用名、状态和请求标识。默认前端监听 `127.0.0.1:5173`，后端监听 `127.0.0.1:8080`。本期是单企业、本机开发骨架，尚无正式认证，不用于生产部署。

## 1. 环境与目录

以下命令面向 macOS/Linux、Bash 与 Maven。新开终端时先进入 `platform-reference-app` 根目录。开发机需要 JDK 17 或 21、Maven 3.6.3+、Node 22.16.0、pnpm 10.20.0 和独立的 MySQL 8.4 开发实例及管理员使用的 MySQL 客户端。本次验收使用 MySQL 8.4.13。仅自动化实库验收脚本另需 Docker 与 Python 3。IDEA 断点调试使用与命令行一致的 JDK。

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

开发者持有当前获准的 `platform-parent` 源码时，从 L3 根执行以下命令。先核对平台工作树与本期修订，再把该源码的所有 POM 和 JAR 安装到自己的 Maven 本地仓库。本次平台制品来源为 `32787e3c38708e1324220e12c1db625661377998`。同版本 SNAPSHOT 的内容可以变化。

```bash
git -C ../platform-parent status --short --branch
git -C ../platform-parent rev-parse HEAD
mvn -B -f ../platform-parent/pom.xml -DskipTests install
mvn -B -f server/pom.xml clean verify
(cd ops/migration && mvn -B package dependency:build-classpath -Dmdep.outputFile=target/runtime-classpath.txt)
```

平台 `install` 用于生成本地依赖；L3 构建只读取 Maven 仓库。已获得同一批次制品的开发机可以从后两条命令开始。平台 BOM 和各级父 POM 都需要安装。IDEA 与两个 Maven 工程应使用同一个 settings 和本地仓库。使用新建的隔离仓库复验时，给上述**每一条** Maven 命令加同一个 `"-Dmaven.repo.local=$REPO"`，其中 `REPO` 是新建目录的绝对路径。第三方依赖可经已配置的 HTTPS Maven 镜像解析。本轮实际隔离与摘要见[制品来源](evidence/t02/platform-install.txt)。

## 3. 由数据库管理员准备本地开发库

在专用的本机 MySQL 8.4.13 实例上，以管理账号进入交互式 `mysql` 客户端。先执行 `SELECT VERSION();` 并核对连接目的地。下面的 SQL 用于首次创建**全新**的 `referencelocal`，不适用于已有库或账号。两个 `CREATE USER` 各返回一次数据库生成的随机密码，请分别保存到本机密码管理器。不要将客户端输出附在验收材料中。

```sql
CREATE DATABASE referencelocal CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'reference_migrator'@'%' IDENTIFIED BY RANDOM PASSWORD;
CREATE USER 'reference_runtime'@'%' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT ON referencelocal.* TO 'reference_migrator'@'%';
GRANT CREATE, INSERT, UPDATE, INDEX ON referencelocal.flyway_user_history TO 'reference_migrator'@'%';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.user_account TO 'reference_migrator'@'%';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.user_credential TO 'reference_migrator'@'%';
GRANT CREATE, ALTER, INSERT, REFERENCES ON referencelocal.user_bootstrap TO 'reference_migrator'@'%';
```

这里的 `%` 兼容隔离容器中的客户端来源，实例只向宿主回环地址提供连接；使用常驻实例时按实际本地连接来源限定账号 host。管理员只负责建库、建账号和分配权限。迁移账号的库级 SELECT 用于核对对象可见性，写权限逐表授予。Flyway 锁定读取历史时需要 UPDATE。日常应用仅使用下一节授予的运行权限。

## 4. 执行独立迁移

在 L3 根目录的 Bash 终端中设置部署账号。端口示例为 `3306`；临时实例用它实际映射的回环端口。此处的明文 JDBC 参数仅适用于本机开发实例。下列交互输入均不回显，真实口令不出现在 shell 历史或项目文件中。

```bash
export MIGRATION_SCHEMA=referencelocal
export MIGRATION_URL='jdbc:mysql://127.0.0.1:3306/referencelocal?sslMode=DISABLED&allowPublicKeyRetrieval=true'
export MIGRATION_USERNAME=reference_migrator
read -rs -p '迁移账号密码：' MIGRATION_PASSWORD; echo
export MIGRATION_PASSWORD
cd ops/migration
migration_cp="target/reference-migration-0.1.0-SNAPSHOT.jar:$(cat target/runtime-classpath.txt)"
java -cp "$migration_cp" com.platform.reference.migration.MigrationJob user migrate
java -cp "$migration_cp" com.platform.reference.migration.MigrationJob user validate
java -cp "$migration_cp" com.platform.reference.migration.MigrationJob reference migrate
unset MIGRATION_PASSWORD
cd ../..
```

空库首次应报告执行 **2** 个 SQL，再次运行 `user migrate` 应报告 **0**。User 历史为 `flyway_user_history`，SQL 来自 Starter 的 `db/platform/user`。L3 生产制品当前没有业务 SQL，`reference migrate` 成功退出并保留数据库现状。后续 L3 业务迁移将使用 `db/reference` 和 `flyway_reference_history`。

若目标是已有其他业务表的获准开发库，先由库所有者核对备份、目标 schema、完整对象及同名约束。在**确认无 User 对象和 User 历史**、取得这次的实际审批编号后，用 `user baseline-0 "$APPROVAL_ID"` 替换首次 `user migrate` 的两个参数。作业记录版本 0 后仍实际执行 V1/V2。仅有旧 V1 历史、目标名冲突、历史校验失败或所有权不清时，保持原库，按错误核对；本工具没有无人值守接管旧库或修复历史的入口。

迁移成功后，在管理员的 MySQL 客户端执行以下 SQL。T02 的应用只需能选择该库并执行只读探针，给运行账号一项表级读取权限即可。应用配置中不传入迁移密码或管理密码。

```sql
GRANT SELECT ON referencelocal.flyway_user_history TO 'reference_runtime'@'%';
SHOW GRANTS FOR 'reference_runtime'@'%';
```

## 5. 启动后端及实库检查

在 L3 根目录新开 Bash 终端，选择步骤 1 的 JDK。设置运行账号后，先用真实数据库验证一次 DataSource、MyBatis-Plus 拦截器和 Mapper 的 `SELECT 1`，再启动已打包的 JAR。

```bash
export SPRING_DATASOURCE_URL='jdbc:mysql://127.0.0.1:3306/referencelocal?sslMode=DISABLED&allowPublicKeyRetrieval=true'
export SPRING_DATASOURCE_USERNAME=reference_runtime
read -rs -p '运行账号密码：' SPRING_DATASOURCE_PASSWORD; echo
export SPRING_DATASOURCE_PASSWORD
mvn -B -f server/pom.xml -Dtest=MySqlConnectionIT test
java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar
```

`GET /api/system/status` 仅查询当前应用的 HTTP 状态。响应体中的 `UP` 不代表数据库可达。数据库问题通过上面的实库用例检查。后端启动不会自动执行 User 或 L3 迁移。

## 6. 启动前端并用浏览器核对

在另一个终端从 L3 根目录执行以下命令。前端无需数据库凭据。

```bash
cd web
corepack pnpm install --frozen-lockfile
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build
corepack pnpm dev
```

打开 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)，进入“工程概览”。浏览器开发者工具打开 **Network → Fetch/XHR**，点击页面刷新按钮，选中 `GET /api/system/status`。Request URL 应属于 5173 的前端来源，Vite 代转到 8080。检查 Response 的 `code` 为字符串 `"0"`，`data.application` 为 `platform-reference-app`，`data.status` 为 `UP`。页面展示的 `traceId` 应与本次响应头 `X-Request-Id` 一致。

保持页面和 Vite 打开，在后端终端按 **Ctrl+C** 后再点击页面刷新。页面应显示失败提示，旧的 UP 消失。重新执行同一 `java -jar` 命令，在页面点击“重试”，应恢复成功并得到新的请求标识。该路径也可用于查看侧栏、顶部导航及标签页。

## 7. IDEA 断点与停止服务

1. 在 IDEA 选择 **File → Open**，打开 `server/pom.xml` 作为 Maven 工程。将 Project SDK / Maven Runner JDK 设为 17 或 21，导入 Maven 依赖。若用了隔离仓库，在 IDEA 的 Maven 设置中使用同一仓库位置。
2. 停止命令行的后端以释放 8080。在 `com.platform.reference.ReferenceApplication` 建立本地 Application 或 Spring Boot 运行配置，通过本机运行配置注入三个 `SPRING_DATASOURCE_*` 环境变量。不要勾选将带凭据的配置存入项目。
3. 在 `SystemStatusController.status()` 的返回语句设置断点，点击 **Debug**。浏览器刷新状态，IDEA 应停在该请求上。点击 **Resume Program** 后回到 Network 查看实际响应。调试暂停超过前端请求超时后，可恢复执行并在页面重试。
4. 开发结束时，前端、后端各自用 **Ctrl+C**，IDEA 用 **Stop**。关闭持有运行凭据的终端。

## 8. 常见问题

| 现象 | 排查方法 |
| --- | --- |
| BOM 或父 POM 无法解析、依赖版本缺失 | 检查平台 HEAD、`mvn -version`、Maven settings 和库路径。先在同一仓库完成步骤 2 的平台 `install`。怀疑旧 SNAPSHOT 混用时使用全新的隔离库。 |
| 离线模式缺第三方构建插件 | 关闭首次构建的离线模式，使用可达的 HTTPS Maven Central 或组织镜像。确认 Boot 父 POM、驱动、Surefire provider 和 Maven 插件已下载后才使用 `-o`。 |
| pnpm 版本、Node engine 或锁文件报错 | 核对 `node -v`、`corepack pnpm --version` 和 `web/.nvmrc`，在 `web/` 下安装；保留锁文件，先排查网络和 registry。 |
| 8080 或 5173 已占用 | 先检查占用者。可从 L3 根执行 `SERVER_PORT=18080 java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar`，同时从 `web/` 执行 `L3_API_PROXY_TARGET=http://127.0.0.1:18080 corepack pnpm dev --port 15173`，打开前端实际端口。 |
| 页面显示 HTTP 5xx 或连接失败 | 在 Network 核对代理请求、返回码和 `X-Request-Id`。检查 JAR 进程、代理目标、端口与回环地址，修正后点击重试。HTTP 200 时仍需核对业务码。 |
| 驱动连接、认证或迁移失败 | 核对 JDBC 端口、数据库名、密码所属账号、MySQL 版本和实际 grants。使用部署作业 `user validate` 检查迁移历史；单独执行 `MySqlConnectionIT` 检查应用账号。 |

需要复验数据库边界时，完成步骤 2 的迁移打包后，在 L3 根目录运行 `python3 ops/migration/verify_mysql.py`。它只针对新创建的临时 MySQL 容器执行空库、共库、校验和与冲突负例。技术验收及截图见[任务状态](status.md)。
