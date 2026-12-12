# L3-T03 身份认证与安全闭环执行报告

## 1. 结论

2026-12-05，**技术验收 PASS，初判 V3，终判 V3**。A01–A24 的适用门禁均已取得本轮候选证据。使用正式迁移包、独立后端 JAR、真实 MySQL 和 Chrome 从空库完成开户、登录、恢复、过期续期及服务端注销。技术退出条件已达到，任务停在负责人复核。

## 2. 研发基线

| 工程或工具 | 本轮实际值 |
| --- | --- |
| platform-parent | `prod-L2-20261202`，`e23f01f64401f53c418d1bfb2da55c8e403aec00`，0.2.0-SNAPSHOT |
| platform-reference-app | `dev`，`79b518857527053500ed5d1ea56107c954668744`，0.1.0-SNAPSHOT |
| 服务端 | macOS 26.6.2；Maven 3.8.3、Boot 3.5.16、release 17；OpenJDK 17.0.1 与 Zulu 21.0.6 |
| 数据库 | MySQL 8.4.13；独立迁移作业 Flyway 11.20.3、Connector/J 26.10.0；Web 运行驱动 9.7.0 |
| 前端与浏览器 | Node 22.16.0、pnpm 10.20.0、Vue 3.5.47、Vite 7.3.8、Playwright 1.62.1、Chrome 158.0.8127.108 |

开工时两仓工作树及暂存区均干净。平台以该修订的源外快照构建，独立 Maven 仓库先排除旧平台制品，再安装本轮制品。测试数据库和部署凭据均在专属隔离环境创建。

## 3. 修改范围

| 范围 | 本轮职责 |
| --- | --- |
| 平台 | 仅更新两份跨层治理 Markdown。平台生产 Java、API、SPI、BOM、SQL 和迁移描述均沿用原版。 |
| 后端 | POM、运行配置、应用入口、八个 Web/部署生产类型，及相应测试。排除本机配置和私钥进入 JAR。 |
| 迁移与评审包 | 更新正式选择、批准锁、交付说明及评审 ZIP 的私钥、部署授权排除规则。P01 迁移执行器和候选生成逻辑沿用原版。 |
| 前端 | 认证 API、Pinia、登录页、路由、Axios、布局、首页和竞态回归；沿用原工程、组件及依赖锁。 |
| 验收与治理 | 源外实库、HTTP、制品及浏览器夹具；快速启动、架构、状态、路线、报告及脱敏证据。 |

逐文件新增、修改状态和路径见 [Git 文件清单](files.txt)。本轮无删除。

## 4. Maven 能力装配

沿用 `platform-bom:0.2.0-SNAPSHOT`，新增 `framework-starter-security`、`capability-user-starter`、`capability-auth-starter`。Web、MyBatis-Plus 和 MySQL 驱动继续由 server 声明。实际闭包包含 User/Auth API、L1 Jackson、Log、framework-contract、L0 上下文和异常契约、Spring Security Resource Server 6.5.11 及 Nimbus JOSE/JWT 9.37.4。认证请求现在依赖数据库和部署密钥的可用性。每个 Boot 内嵌平台 JAR 均与独立仓库按字节比对，正式迁移包另行验证依赖许可和 SPI。[运行依赖树与双 JDK 记录](build.txt) · [逐件摘要](artifacts.txt)

## 5. 正式数据库迁移

正式清单为 `modules=user,auth`。将候选中的描述摘要、锁、表、约束、历史、获准升级起点与原 Starter、四份冻结 SQL 和已批准的 P01 模块语义逐项核对后登记本轮批准锁。最终 server 源码重新生成的候选与批准文件逐字节相等。MySQL 新库首装需要部署审批，依次执行 User V1/V2 和 Auth V1/V2。两张历史表分别记录版本，Auth 另记显式 0 基线；重跑新增脚本数 0。独立离线导出四份 SQL，逐份通过 SHA-256 核验。[批准锁](../../../ops/migration/plans/application.lock.properties) · [数据库历史、锁与负例](mysql.md)

本机交付目录为 `ops/migration/target/t03/delivery/migration/`，原始 SQL 导出位于 `ops/migration/target/t03/sql/`。复验冻结的后端副本为 `server/target/t03/reference-server-0.1.0-SNAPSHOT.jar`。这些本地交付目录不进入 Git。

## 6. 首次账户初始化

`java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar --bootstrap-admin` 在非 Web 上下文只装配 User。部署控制面向独立 OS 作业账户投递受保护的 `approval.properties`，绑定可信 actorId、审批号及目标账户资料；运行账号只有 User 读权限。密码在无回显控制台输入，流水线可用秘密管道向 stdin 提供。User 执行密码策略、散列、门闩竞争和事务提交。拒绝场景使用非零退出状态；回执丢失可在同一目标库核对首账户、审批主体和门闩。Web 模式误开引导时启动失败。[首次部署与失败核对](../../getting-started.md) · [实测命令及数据库终态](mysql.md)

## 7. 在线认证与 HTTP

登录经 `AuthController → AuthAuthentication.login → AccountDirectory.verify → UserAuthentication.verify`，使用 User 权威主体和资格版本。刷新只读取受控 Cookie，通过 `AuthAuthentication.refresh` 轮换凭据。受保护请求经原生 Bearer 过滤器、`JwtAuthenticationProvider`、`AuthWebConfiguration.onlineDecoder` 到 `AuthSessions.authenticate`。会话及权威资格检查通过后，L1 从已认证上下文取得本人 ID。`/api/auth/me` 依据该 ID 读取资料。注销经 `AuthAuthentication.logout` 撤销服务端会话。RSA 密钥来自 `DeploymentKeys` 读取的部署目录，缺失或损坏时拒绝认证。契约、六个实际路径、CSRF 时序和默认寿命见[认证架构与决策](../../architecture.md)。

## 8. 浏览器交付

`/login` 登录后进入 `/overview`，首页显示本人账户与实际系统状态。Pinia 将 Access Token 保存在页内内存，Web Lock 覆盖同源所有 Cookie 变更。共享标记记录操作世代、阶段和已确认的账户 ID。页面关闭、换号、网络回执丢失及跨页退出均有专门处理。测试中，两页同时发出 6 个过期读取，同页合并后实际产生 2 次串行轮换，全部读取成功。生产 dist 在 HTTPS 下也完成登录、重载和退出，浏览器核对了 Secure Cookie 属性。[登录页](../screenshots.md#t03) · [受保护首页](../screenshots.md#t03) · [浏览器结果](browser.txt)

## 9. 从源码实际运行

**首次部署**依次使用[快速启动指南第 1–6 节](../../getting-started.md)。其中包含平台 Maven 安装、L3 独立构建、三组数据库账号的完整授权、正式首装审批、RSA DER 生成、部署身份挂载及无回显开户命令。部署方提供自己的审批编号、密钥和密码。

**日常开发**使用指南第 5 节的运行账号、密钥目录和可信来源环境。从 L3 根目录执行 `java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar`，另一终端执行 `cd web && corepack pnpm dev`。访问 `http://127.0.0.1:5173/`，输入部署时创建的账户。密钥与已迁移数据库可跨重启复用。IDEA 直接运行 `ReferenceApplication` 并注入相同环境。

以下是验收命令。变量代表本次隔离目录，`REPO` 是完成平台安装的仓库，`SERVER` 是仅复制了本轮 server POM 和 src 的独立工程，`PLATFORM` 为源修订解包目录。每套 JDK 分别设置 JAVA_HOME。实库命令、数据库账号和各阶段状态见[实库记录](mysql.md)。

```bash
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$PLATFORM/pom.xml" -pl platform-bom,:framework-starter-web,:framework-starter-security,:capability-auth-starter,:capability-user-starter -am -DskipTests install
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$PLATFORM/pom.xml" -pl :framework-starter-security,:framework-starter-web,:capability-auth-starter,:capability-user-starter -am verify
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$SERVER/pom.xml" verify
ops/migration/build-delivery.sh plan application "$NEW_PLAN" -- -o "-Dmaven.repo.local=$REPO"
cmp "$NEW_PLAN" ops/migration/plans/application.lock.properties
ops/migration/build-delivery.sh application "$NEW_DELIVERY" -- -o "-Dmaven.repo.local=$REPO"
java -jar "$NEW_DELIVERY/migration.jar" export --output "$NEW_EXPORT"
python3 ops/verification/t03_artifacts.py "$REPO" "$SERVER_JAR" "$NEW_DELIVERY/migration.jar" "$NEW_EXPORT"
(cd web && corepack pnpm typecheck && corepack pnpm test && corepack pnpm build)
```

真实浏览器验收在实库夹具执行 `python3 ops/verification/t03_http.py seed-browser "$WORK" "$SERVER_JAR"` 后进行。用 `WORK` 表示该实例专用临时目录。先在一个终端导入 `browser-server.env`、运行冻结后端；第二个终端启动 Vite；在第三个终端执行下例。Playwright 来自独立测试工具环境，`PLAYWRIGHT_MODULE` 可指定已安装的 Playwright 入口绝对路径，`BROWSER_EXECUTABLE` 指向 Chrome。截图目录须已存在；只在本轮专用账户库执行。

```bash
export T03_BROWSER_INPUT="$WORK/browser-input.json"
export T03_EVIDENCE="$NEW_SCREENSHOT_DIRECTORY"
node ops/verification/t03_browser.mjs
```

生产构建冒烟使用相同后端、`SERVER_PORT=18081`、`SPRING_PROFILES_ACTIVE=production` 及 `REFERENCE_AUTH_ORIGIN=https://127.0.0.1:5443`。以 `T03_TLS_KEY` 和 `T03_TLS_CERT` 指向私有临时测试密钥与相应证书，执行 `node ops/verification/t03_https.mjs`。该夹具启动仅限回环的 HTTPS dist 预览代理，Chrome 为该次浏览器进程信任指定的测试公钥。

## 10. A01–A24 逐项结果

| 编号 | 结果 | 本轮观测与证据 |
| --- | --- | --- |
| A01 独立消费 | PASS | 源外安装与构建，14 份 Boot 内嵌平台 JAR 对照独立仓库一致。[摘要](artifacts.txt) |
| A02 架构边界 | PASS | 限定闭包、无平台内部持久化引用；临时包加入未批准能力即被检查拒绝。[构建记录](build.txt) |
| A03 正式迁移 | PASS | 共库执行 4 条 SQL，有 7 张平台表和 2 张历史表，重跑 0 条。[实库](mysql.md) |
| A04 迁移安全 | PASS | 缺审批、保留对象冲突、持锁竞争及未批准 User 升级均拒绝，Auth 合法升级成功。[实库](mysql.md) |
| A05 正式导出 | PASS | 四份原始 SQL 与 Starter 字节一致，正式包无客户专项模块，脱机校验成功。[摘要](artifacts.txt) |
| A06 首账户 | PASS | 受控非 Web 命令成功，非法密码、缺挂载、可写批准文件和运行数据库账号拒绝。[实库](mysql.md) |
| A07 并发引导 | PASS | 两个独立 JVM 仅一方成功，重复命令非零退出，账户/凭据/闭合门闩为 1/1/1。[实库](mysql.md) |
| A08 引导异常 | PASS | 撤回凭据写权限后事务回滚至 0/0/0；丢弃成功回执后从数据库确认终态 1/1/1。[实库](mysql.md) |
| A09 引导隔离 | PASS | Web 误开引导拒绝启动，以合法认证请求访问引导 URL 返回 404。[实库](mysql.md) |
| A10 真实登录 | PASS | 实际首账户登录、读取本人和系统状态成功，匿名读取返回 401。[HTTP](mysql-output.txt) |
| A11 登录保护 | PASS | 错误凭据、未知及不合法账户统一失败；等价登录名累计同一冷却，期满恢复。[HTTP](mysql-output.txt) |
| A12 在线 JWT | PASS | 合法 JWT 实时读权威会话和 User，重启同密钥仍可用。[HTTP](mysql-output.txt) |
| A13 JWT 负例 | PASS | 错误受众、签名、密钥和过期令牌均获 401 及 Bearer Challenge。[HTTP](mysql-output.txt) |
| A14 身份 | PASS | 两个实际主体交错请求，伪造身份头未改变 /me 返回主体。[HTTP](mysql-output.txt) |
| A15 资格失效 | PASS | 停用、恢复、改密、重置均按资格版本生效，自然到期前旧 JWT 已遭拒绝。[实库](mysql.md) |
| A16 撤销 | PASS | 注销 204 后 Cookie 清除、旧 JWT 在过期前获 401。[实库](mysql.md) |
| A17 正常刷新 | PASS | 新短令牌和轮换 Cookie 可用，响应体仅含公开字段。[HTTP](mysql-output.txt) |
| A18 刷新重放 | PASS | 已消费 Cookie 返回 401，同时后继 JWT 失效，有重放撤销终态。[实库](mysql.md) |
| A19 并发刷新 | PASS | 真实两页各三次读取，同页合并、两次轮换最大并行数 1。[浏览器](browser.txt) |
| A20 认证竞争 | PASS | 在途退出、换号、迟到读取、轮换回执丢失、持锁页关闭、注销未确认等路径通过。[浏览器](browser.txt) |
| A21 Cookie/CSRF | PASS | 三个 POST 各有缺失、错误、跨源负例，本地与 HTTPS 传输属性、删除路径、no-store 均核对。[实库](mysql.md) · [浏览器](browser.txt) |
| A22 权威故障 | PASS | User 读取、会话读取、签名密钥分别故障均为 503，恢复后同一有效 JWT 获 200。[实库](mysql.md) |
| A23 浏览器闭环 | PASS | Chrome 完成实际登录、展示、重载、到期续期、退出；核验内存凭据边界与脱敏页面。[浏览器](browser.txt) |
| A24 工程交付 | PASS | 两套 JDK 各运行 13 项应用、99 项受影响平台测试，另有 MyBatis 真实连接；两组 TS 类型检查、17 项前端测试及生产构建通过。[后端](build.txt) · [前端](web.txt) |

## 11. 限制与风险

实际浏览器取证范围是本机 Chrome；其他浏览器须提供安全上下文、Web Locks 和可用的同源存储。缺少所需能力时页面禁止提交登录。生产 TLS 的反向代理配置、外部证书链、部署控制面、密钥挂载及数据库账号分权由部署方落实。本轮 HTTPS 证据使用临时测试证书。网络结果不确定时本地会话可以先清除，服务端撤销未获确认会明确提示。当前无权限管理、找回密码和会话管理后台。Vite 构建保留默认主包体积提示，主 JS 为 580.39 kB，gzip 204.91 kB。当前无阻塞技术退出或需要追加平台变更授权的问题。

## 12. 治理、Git 和清理

T02、T02-R01 已关闭。2026-12-05 负责人正式接受 P01 的 V3 PASS、M01–M18 并关闭 P01；迁移专项到此结束，不设 P02。D01–D08 已按本轮批准执行。T03 待负责人复核，T04 及后续尚未授权。两仓保持原研发分支，暂存区为空，本轮未提交、推送、合并或发布远程制品。真实浏览器使用临时用户目录；开发服务、HTTPS 预览、MySQL 容器和临时密钥均已回收。本地保留明确标记的验收制品、SQL 导出及本目录脱敏证据。
