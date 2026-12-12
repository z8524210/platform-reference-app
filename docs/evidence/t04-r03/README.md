# L3-T04-R03 敏感授权交互与增量 SQL

**2026-12-13，初判 V3，终判 V3，技术验收 PASS。** A01–A20 在单实例同步 Web、同一 MySQL 主库及停服部署边界内通过。没有未补的必需技术证据。待负责人复核与人工体验，尚未接受或关闭。未连接、修改或清理负责人实践库。

**已部署 R02 的环境只需补 V004 和该表的 INSERT 权限，并配套升级前后端。** 保留原版 V003、执行记录及校验和，不重跑。[分权部署与失败恢复](../../t04-deployment.md#r02-存量升级与新装收尾) · [管理操作与接口](../../administration.md) · [架构和事务](../../architecture.md#菜单管理授权与仓库范围)

## 基线与批准范围

| 目录 | 分支与 HEAD | 本轮状态 |
| --- | --- | --- |
| platform-reference-app | dev · 6176acd04885fa29c32777226bae4301258f51a2 | 开工干净，交付时只有本轮未暂存变更，暂存区空 |
| platform-parent | prod-L2-20261202 · 5022bc85e7e8ee2dfb7cf917eb9b64426ecb6981 | 只读，工作区与暂存区干净 |
| platform-sql-exporter | main · 0e9ba40c4de7a42d66b1c5f5a7f17b631fec9adb | 只读，工作区与暂存区干净 |
| engineering-assets、工作空间根 | 非 Git 目录 | 未修改规范 |

按全局及工程 AGENTS、Engineering Assets 1.0.0 的 EV01–04、JD01–09 和 SH01–03 执行。初判基于共享授权、凭据风险、审计及初始化。终判核对生产接线、公开契约、SQL、前端、测试、文档和全部差异。负责人批准 R03-D01–D18，并在核实审计缺口后单独批准一张 L3 表、V004 及相应运行授权和验证。没有改 L2、POM、依赖、权限编码、默认策略或导出器。未暂存、提交、推送、合并、发布或部署到外部环境。

R02 的强制交接曾使原密码和旧会话失效。R03 取消该保证，保留正常改密、资格变更、退出及在线认证。有效会话可能直接获得新权限，持有旧密码的第三方也可能登录。管理员须先核实风险，必要时先通过独立账户功能处置。确认只证明完成相应操作，不能证明凭据安全。原验收见 [T04](../t04/README.md)、[R01](../t04-r01/README.md)、[R02](../t04-r02/README.md)。历史报告引用的旧交接源码及原始夹具按上表 L3 基线提交查阅，未改写报告。

## 实际变更清单

以下路径相对 L3 根，Java 路径按 main 或 test 下的 com/platform/reference 展开。同一格文件均位于所列目录。

| 操作 | 文件 |
| --- | --- |
| 新增 | main/iam/authorization 下 GrantService.java、GrantConfirmation.java |
| 修改 | main/administration 下 AdministrationDtos.java、RoleAdministrationController.java，main/iam/authorization 下 ManagementAuthorization.java、PermissionPolicyService.java，main/iam/auth 下 ManagementRequestFilter.java（仅更新注释），test/iam/authorization 下 ManagementAuthorizationTest.java |
| 删除 | main/iam/authorization 下 CredentialHandover.java。旧 DTO、交接提示接口、重置调用和前端表单随之移除 |
| 新增 | web/src/views/admin/GrantDialog.vue、sql/upgrade/V004__grant_confirmation.sql、ops/verification/t04_r03_sql.py |
| 修改 | web/src/api/administration.ts，web/src/views/admin 下 Assignments.vue、Roles.vue、Permissions.vue，web/tests 下 administration.test.mjs、t04-r02-browser.mjs |
| 修改 | sql/upgrade/V003__init_permission_policy.sql、ops/verification/t04_r02.py。延用 R02 回归入口，新增原版 SQL 参数仅供隔离兼容测试 |
| 修改 | README.md、bootstrap-tool/README.md，docs 下 administration.md、architecture.md、getting-started.md、roadmap.md、status.md、t04-deployment.md |
| 新增 | docs/evidence/t04-r03 下本记录、[runtime-sha256.txt](runtime-sha256.txt) 及下表 9 张 Chrome 截图 |

四类操作在原 PUT 路径追加 /impact 进行 GET 预览。普通授予和撤销无需风险字段。敏感授予提交 fingerprint 与 CHECK，空角色敏感绑定提交 NOTICE，已有成员提交精确中文短语。恢复产生新增有效敏感权限时嵌套 confirmation。旧 username、newPassword 交接输入被拒绝。User 分页及逐账户 Permission 配置查询受实际读取资格约束，系统管理资格和对应管理动作仍须同时成立。

摘要绑定操作者、动作、真实目标、配置、影响成员和生效情况。服务端在独占写请求中重算，Permission 写锁下的回调再对照实际编码及成员集合。相同范围的确定性摘要不承担防重放票据功能。未采用审批会话或版本表。按账户分页，每页 20 项，关系查询次数仍随规模上升。权限恢复还按页核对绑定角色。既有公平读写锁覆盖在线认证至事务提交，不覆盖多实例、异步或旁路写入。协调粒度和性能留到 T05/T06 复核。

## 专项矩阵与实测事实

证据入口为 [HTTP、业务、并发及浏览器编排](../../../ops/verification/t04_r02.py)、[SQL 夹具](../../../ops/verification/t04_r03_sql.py) 和 [Chrome 操作](../../../web/tests/t04-r02-browser.mjs)。场景数不计入单元测试数量。

| 编号 | 结果 | 本轮实测 |
| --- | --- | --- |
| A01 | PASS | 普通角色无请求体授予，第二个 Chrome 窗口确认框无输入。普通撤销与重授正常 |
| A02 | PASS | [红色提示、账户、角色、敏感权限及勾选](../screenshots.md#t04-r03)，未勾选按钮禁用，无用户名或新密码输入 |
| A03 | PASS | 原密码可重新登录，旧交接字段 400。补验全局停用重置密码后仍能授予、撤销敏感角色 |
| A04 | PASS | [已有两人角色](../screenshots.md#t04-r03)直接添加 user:update。比较前后全部成员关系行相同，实际写入可用。[授权后角色](../screenshots.md#t04-r03) · [绑定后权限](../screenshots.md#t04-r03) |
| A05 | PASS | [文字确认](../screenshots.md#t04-r03)逐字匹配。错误、空输入禁用，取消重开为空 |
| A06 | PASS | 缺确认、错误短语、尾空格、错误勾选值、跨目标或跨权限摘要均 409。伪造 operatorId 为 400 |
| A07 | PASS | 1→2、等量替换、添加或撤销另一敏感项后拒绝旧摘要。Chrome 两窗口 2→3 触发 409，[清空并显示新人数](../screenshots.md#t04-r03)，手工重新输入后才成功。撤销操作者当前管理动作后提交 403 |
| A08 | PASS | 系统角色停用、解除授权、撤销成员、管理停用和重置系统账户均拒绝。补验系统本人更新资料及凭原密码改密成功，旧令牌失效 |
| A09 | PASS | [IT 可管理普通目标，受保护目标无重置入口](../screenshots.md#t04-r03)。人事、运维越权 403，角色和权限停用后仍保护。头像输入隐藏，实库头像保留 |
| A10 | PASS | [核心项无开关](../screenshots.md#t04-r03)。即使预置异常可分配值仍拒绝核心绑定。有效格式确认不能绕过非管理员、自授、系统角色、禁止分配或失权检查。SPI 测试覆盖间接自授及精确恢复例外 |
| A11 | PASS | 停用角色也阻止关闭分配资格，解除后可关闭。扩展敏感标志仅影响保护。五项启停、另十一项禁止、[恢复确认](../screenshots.md#t04-r03)通过。补验超过 20 户，第二页停用成员计 1、即时新增计 0，恢复无新增时无需加强确认 |
| A12 | PASS | 主流程后新脚本库确认流水有授予 CHECK 5、绑定 NOTICE 10 和 TEXT 3、恢复权限 CHECK 8、恢复角色 CHECK 2，全部为实际首账户操作者。核对目标、权限、摘要、时间、人数。Permission 仍独立写动作审计 |
| A13 | PASS | 分别撤回 Permission 审计和 L3 流水 INSERT 均获 503，关系未写入、两处计数均不变。策略审计失败亦回滚。屏障并发按重置/敏感授予、绑定/关闭分配、重置/扩展保护顺序，最终轮为 403/200、200/409、403/204。早期轮还观察到重置先提交导致旧确认 409 |
| A14 | PASS | 比较资格版本、凭据更新时间、会话版本与撤销状态一致。原密码可用且原刷新会话能刷新。独立重置、本人改密仍使原令牌失效 |
| A15 | PASS | 同一未刷新令牌在授予后看到新增动作，双成员案例的用户资料写入在绑定前、绑定后、停用、恢复、解除后依次为 403、200、403、200、403 |
| A16 | PASS | 新库零输入，首账户 100920、closed_by 240488，提交回执 deploy@%、240488，新增 2/2/16。16 项、8 可分配、13 强制敏感、5 可启停一致 |
| A17 | PASS | 缺 V002、未闭合门闩及陈旧变量、系统角色停用、既有客户策略、重复执行均拒绝。末段 INSERT 1142 断开后原行不变。预建同名临时表成功，执行完同连接可再次建同名临时表 |
| A18 | PASS | R02 原件以 240505 写入，原 JAR 创建存量用户及查询角色。仅新增 V004 和 INSERT 后启动新 JAR，原密码登录、原关系、批量增权和撤权通过。16 条策略创建主体仍为 240505 |
| A19 | PASS | Chrome 真实生产构建与同源回环 JAR，验证普通、敏感、批量、冲突刷新、菜单、资料与受限账户操作。截图只含隔离样例。负责人人工体验独立待办 |
| A20 | PASS | 核对现行设计、接口、部署指南、状态、路线、历史记录、源码差异及工具入口。旧版报告不替代本轮验证 |

## SQL、审计和兼容

| 文件 | SHA-256 |
| --- | --- |
| V001 未修改 | `0f389ebe87f9dfeea2a64c912e0bf14efdd474008780fe4990f1824969c0672e` |
| V002 未修改 | `60c6022563d14227323809184121ea1cef5ce7e18448da9c26a08e38672065ea` |
| V003 原版，见 [R02 摘要](../t04-r02/checks.txt) | `1125c5eaab814498076bbf71f634e263de86a23e575376c14cc9764463599166` |
| V003 零参数版 | `ac389a72fdf5cf15b33861e0140d54de6551a715a1f6d3b73e26103d8462a4f6` |
| V004 新表 | `aa172b65db6e8c0ce39b22f224916efa2d0e71c1e41d842e0e39cbe069f5b2b0` |

V003 仅适用于未执行过任一版本的库。Permission 写锁后共享锁定闭合门闩，先清空内部变量。first_user_id 只核对成员，closed_by 只作为新增数据的初始化归属。CURRENT_USER() 是数据库匹配账户，实际 SQL 人员和审批由客户变更记录追溯。停用和撤销模拟均保留，未生成应用审计。两库均通过三张 L3 表共 27 列注释及 10 项运行身份拒绝断言。

Permission 审计只记动作与目标等固定字段，V002 审计仅容许两类布尔属性变更。新表 reference_grant_confirmation 与 Permission 共享主库 REQUIRED 写入，保存确认成功事件，不记录确认原文、密码、令牌或完整成员清单。无实际变化不追加。范围摘要供核对，不能从中还原名单。确认失败时不写成功流水。

## 运行环境和复验

macOS 26.6.2，Maven 3.8.3，Boot 3.5.16，release 17，JDK 17.0.1、Zulu 21.0.6，Python 3.12.6，Node 22.16.0，pnpm 10.20.0，Vite 7.3.8，Chrome 158.0.8127.108 及已有 Playwright，Docker MySQL 8.4.13。仅回环临时端口，测试连接不使用生产凭据。命令省略私有目录及环境值。

| 入口 | 命令与结果 |
| --- | --- |
| 源外构建 | `git archive HEAD server sql` 提取 L3 原版，按 `git ls-files -z --cached --others --exclude-standard -- server sql` 复制候选实际存在文件，排除忽略配置。切换 JAVA_HOME，分别执行 `mvn -o -B -f server/pom.xml clean verify`。基线 21 和候选 17、21 各 28 项，失败、错误、跳过均 0。候选 21 追加 `org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom -Doutput=... org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree` |
| 独立消费 | `python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission`。两套各 16 个内嵌库与实际仓库逐字节一致，local 0。17 包 SHA-256 为 `8ecd7ca8e4b8c26b4ac678503a90db2e276ef33b6f9811093165d134cf51cdef`，21 包为 `0084bf4c2c3a5eece524eaed02e50ef3c61777e1b2d5e5987f884de5deb3b6b6` |
| 平台 HEAD 归档 | `python3 -B tools/verify-architecture.py -o -ntp` 七组通过。JDK 17 执行 `mvn -o -B -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter,:capability-permission-starter -am clean package`，105 项通过。逐个解包比对所用 16 个库，除生成的 pom.properties 注释外一致 |
| 导出与验证 | `../platform-sql-exporter/export-sql.sh "$OLD/sql/export.properties" -- -o`，与工作区已有交付 `diff -qr` 一致，五份原件 `shasum -a 256 -c checksums.sha256` 通过。候选与基线 POM、装配及导出配置一致 |
| Web | web 下 `corepack pnpm typecheck` 两套通过，`corepack pnpm test` 23 项通过，`corepack pnpm build --outDir "$DIST"` 成功，主块 612.50 kB，保留 500 kB 警告 |
| 实库及 Chrome | 依次执行 `python3 -B ops/verification/t04_mysql.py start`、`python3 -B ops/verification/t04_mysql.py provision "$LAB" "$DELIVERY"`、`python3 -Bu ops/verification/t04_r02.py "$LAB" "$OLD_JAR" "$OLD_V003" "$JAR" --dist "$DIST" --evidence "$NEW_DIR"`。OLD 两项来自 R02 基线，JAR 为 21 包，浏览器配置 BROWSER_EXECUTABLE、PLAYWRIGHT_MODULE。浏览器和 Web 已退出 |
| 显式 IT 与补验 | 使用 Lab.env 的 t04run 运行身份执行 `mvn -o -B -f server/pom.xml -Dtest=MySqlConnectionIT,CredentialFailureIT test`，另 2 项通过。用同夹具 start、Browser、Lab.query 进行表中跨页、系统本人、独立重置资格和审计分组补验。每套均以 `python3 -B ops/verification/t04_mysql.py stop "$LAB"` 校验标签回收容器及私有输入 |

开发中，首次平台闭包因沙箱拒绝 Tomcat 监听失败，在授权环境重跑通过。测试代理仅支持接口，改用真实未接库的 JdbcTemplate 做无写入回调测试。缺表时受限账号先报 1142，已另查结构缺失。Chrome 首次用隐藏原生控件超时，改点可见标签。一次跨版本夹具错误地对旧 JAR 请求新预览，返回 404，改用旧普通绑定协议并换全新容器从头通过。最终证据未沿用中断运行的结果。

未复跑无关平台全量、历史密钥及开户工具、导出器全矩阵、HTTPS Cookie 全专项、Engineering Assets 安装或 V4 商业发布。未验证 Navicat 具体版本、客户实例、多实例和压力容量。T04、R01、R02、R03、Review R-02 均未正式关闭。开户工具 Java 化及标准 Checklist 延期，头像上传留待 T07，T05 未授权。
