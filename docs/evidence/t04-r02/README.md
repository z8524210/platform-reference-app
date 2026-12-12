# L3-T04-R02 管理授权策略及权限管理体验增强

**2026-12-12，初判 V3，终判 V3，专项技术验收 PASS。** R02-A01–A24 全部取得本轮证据。在单实例同步 Web、同一主库和受控停服升级的范围内，未发现尚缺的必需技术门禁。负责人复核、实际增量升级、新功能体验、正式接受和 Git 提交仍待处理。未连接负责人实践库。

[完整文件清单](files.txt) · [构建、SQL 和实测结果](checks.txt) · [JDK 21 运行制品](runtime-sha256.txt) · [后台操作及 HTTP 契约](../../administration.md) · [存量升级步骤](../../t04-deployment.md#r02-存量升级与新装收尾)

## 交付与权限边界

T04 的 14 项目录扩为 16 项。原普通角色仅可配置三种查询的限制按本次批准调整。已有角色不会自动得到用户写权限。以下策略在 V003 完成后可直接使用，状态沿用存量值。

| 编码 | 允许分配给普通角色 | 账户保护 | Web 启停 |
| --- | --- | --- | --- |
| user:read、role:read、permission:read | 默认允许，可关闭 | 默认普通，可扩展 | 禁止 |
| user:create、user:update、user:disable、user:restore、user:reset-password | 默认允许，可关闭 | 强制 | 允许 |
| role:create、role:update、role:enable、role:disable | 永久禁止 | 强制 | 禁止 |
| role:permission:manage、user:role:manage | 永久禁止 | 强制 | 禁止 |
| 新增 permission:status:manage、permission:policy:manage | 永久禁止 | 强制 | 禁止 |

- [授权实现](../../../server/src/main/java/com/platform/reference/iam/authorization/ManagementAuthorization.java)按在线主体的当前有效动作判定。八项核心管理另需启用的 GLOBAL 系统角色。系统角色及其成员关系受独立保护。系统管理员持有相应有效动作时可管理其他敏感账户。本人可凭有效动作编辑一般资料，不能通过管理入口重置或停用自己。
- [配置查询](../../../server/src/main/java/com/platform/reference/iam/authorization/ConfiguredPermissions.java)通过 Permission 公开的 subjectRoles 和 rolePermissions 读取目标全部已配置关系，保留两层停用记录。先判断 system-admin，再将目标配置与 13 项强制及扩展敏感项的并集求交。任一命中即限制普通管理人员编辑、启停和重置其他受保护账户。无角色是合法空集。依赖异常、未知编码或策略不完整时拒绝相关判定。内部读逐次匹配真实主体、GLOBAL、动作及精确目标，禁止嵌套并在 finally 清理。普通调用者不因此获得角色或授权清单。
- [策略服务](../../../server/src/main/java/com/platform/reference/iam/authorization/PermissionPolicyService.java)取消分配资格时分页检查普通角色，包含停用角色。冲突保留关系并提示名称、编码、状态。策略修改按原值检查，实际变化与可信身份、前后值及 UTC 审计同事务。目录状态及角色关系仍由 Permission 维护和审计。
- [凭据交接](../../../server/src/main/java/com/platform/reference/iam/authorization/CredentialHandover.java)要求系统管理员有角色授予、用户读取、密码重置资格。每次授予含敏感项的角色都要匹配目标用户名并由 User 设置不同的新密码、递增资格版本，再按本次主体、目标、角色、完整权限集合授予。主库同一事务管理器下两项 REQUIRED 写入及 Permission 审计共同提交。独立读取只看已提交数据，交接事实仅在重置成功后保留至提交前复核。Auth 通过在线资格检查拒绝旧会话。归属核实、生成独立新密码及受控交付仍由管理员负责，系统不能验证线下收件人。网络中断导致结果未知时先核对关系再处置。
- 已有成员的角色不能直接增加敏感项。请先配置空角色，再逐人交接。增加查询的额外保护只更改保护范围，不更改实际授权，也无法消除以往的凭据泄漏。含此类查询的停用角色已有成员时拒绝直接恢复，需移除成员、启用再逐人交接。五项业务权限恢复保留原有合规绑定，仅系统角色恢复原有对应动作的逐角色回调允许影响操作者本人。
- [请求协调](../../../server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java)在 Bearer 认证前取得公平读写锁，带 Authorization 的 GET、HEAD、OPTIONS 共享，其余请求独占至同步处理返回，覆盖实际提交及异常。登录、刷新沿用 Auth，后续请求在线核验。写请求串行会限制吞吐，配置分页及独立读增加连接占用。未覆盖多 JVM、异步任务或绕过入口的直接写库。扩容前需重新设计并验证协调机制。

### 前后端变化

新增 PUT /api/admin/permissions/{id}/status、PUT /api/admin/permissions/{id}/policy 和 GET /api/admin/roles/{id}/handover-required。状态只收 enabled，策略只收 expected 和一个可变属性。用户角色 PUT 对敏感角色要求 username、newPassword。普通角色授予和撤销保留原流程。权限目录及角色权限返回策略和可变标志。用户列表、详情返回可用动作，非角色管理者看不到保护标志。资料更新可传 original 检查陈旧数据，服务端保留原头像。旧客户端不能再用资料编辑替换头像，前后端配套升级。

用户、角色、授权弹窗与目录沿用现有管理界面。Chrome 实拍为隔离测试数据，截图避开密码窗口。

| 角色或操作 | 页面证据 |
| --- | --- |
| 系统管理员 | [目录三项属性](../screenshots.md#t04-r02) · [核心属性及只读原因](../screenshots.md#t04-r02) · [全局停用](../screenshots.md#t04-r02) |
| 策略调整 | [取消允许分配](../screenshots.md#t04-r02) · [冲突角色及停用状态](../screenshots.md#t04-r02) · [增加账户保护](../screenshots.md#t04-r02) |
| 人事及 IT | [人事能操作的目标](../screenshots.md#t04-r02) · [运维可重置的目标](../screenshots.md#t04-r02) · [无头像地址的资料编辑](../screenshots.md#t04-r02) |
| 敏感授予 | [交接完成后的实际角色关系](../screenshots.md#t04-r02)，另以新凭据登录进入用户管理 |

## 专项验收矩阵

实库、HTTP、并发断言见 [t04_r02.py](../../../ops/verification/t04_r02.py) 的 baseline、upgrade、business 和 races。浏览器交互见 [t04-r02-browser.mjs](../../../web/tests/t04-r02-browser.mjs)。未把重复运行或矩阵条目计为单元测试数量。

| 编号 | 结果 | 实际核验 |
| --- | --- | --- |
| R02-A01 | PASS | V001 与 HEAD 逐字节相同，摘要见 checks.txt。两份增量与五份能力原件独立交付。 |
| R02-A02 | PASS | 旧 JAR 建立已有数据，新 JAR 完成全新路径。两库 13 → 15 表。旧账户原凭据登录，原禁用及撤权未被恢复。 |
| R02-A03 | PASS | 两库逐项比对 16 个编码、8 个可分配、13 个强制敏感、5 个可启停，初始化额外保护为零。 |
| R02-A04 | PASS | all-eight 普通角色逐项绑定八项，另建真实人事、IT 和查询角色。 |
| R02-A05 | PASS | 人事持用户查询及创建、更新、停用、恢复四项写权限，实际创建、维护和启停普通账户。越权重置被拒。 |
| R02-A06 | PASS | IT 仅有用户查询和重置。普通目标重置 204，新密码登录成功，旧令牌失效，停用操作 403。 |
| R02-A07 | PASS | 系统管理员编辑人事资料、重置人事密码，新凭据可登录。动作全局关闭时管理员同样被拒。 |
| R02-A08 | PASS | 人事和 IT 对系统账户、彼此及本人受限操作 403。自授、修改角色绑定及策略均拒绝。本人凭原密码改密后旧会话失效。 |
| R02-A09 | PASS | 人事的四项写权限全部停用，再停用角色，IT 两次重置均为 403。停用的扩展保护查询角色仍保护成员。 |
| R02-A10 | PASS | 解除冲突后关闭 role:read 的分配资格，再绑定 403。重新开放后可绑定，陈旧 expected 为 409。 |
| R02-A11 | PASS | 活跃及停用普通角色均触发 409，响应含实际停用角色，原绑定仍可逐项解除。 |
| R02-A12 | PASS | 增加 role:read 保护前后仍仅有同一查询，重置转为 403。撤掉保护后恢复 204。取消 user:read 保护后人事仍不可重置。 |
| R02-A13 | PASS | 解除强制敏感、开放核心分配均 403。隔离库人为写入异常核心可分配值后有效策略仍禁止，绑定被拒，测试后还原。 |
| R02-A14 | PASS | 五项逐一停用、恢复。系统和 IT 都失去重置，用户查询仍成功，角色绑定保留。含额外保护的成员角色直接恢复 403，移除后重授须交接。 |
| R02-A15 | PASS | 五项之外的 11 项停用请求全拒。系统角色停用、解绑、撤成员和普通角色绑定核心权限均拒绝。 |
| R02-A16 | PASS | 同一未过期令牌在提交后可见查询授权。IT 原令牌重置由可用到 403 再到 204，期间无刷新。 |
| R02-A17 | PASS | 注入审计 INSERT 故障获 503，策略未变。策略读取故障时目录及目标写 503。提交 operatorId 为 400。实际策略审计共 12 条，启停另由 Permission 各记 6 条。 |
| R02-A18 | PASS | 缺交接、错账户、原密码分别 409、409、400。有成员角色直接增加敏感项 403。Permission 审计失败时无角色且原会话、原密码可用。成功后旧密码、未过期令牌、刷新均拒绝。 |
| R02-A19 | PASS | 两客户端屏障并发。重置与交接为 403/200，交接密码可登录并获正确动作。绑定与关闭分配为 200/409，关系与策略一致。重置与扩展保护为 204/204，允许重置先提交，保护提交后重试为 403。未假定线程顺序。 |
| R02-A20 | PASS | 人事能完成内部目标判断，但直接读权限目录、角色、用户角色、角色权限和交接提示均 403。授权单测及真实回调验证内部读取隔离。 |
| R02-A21 | PASS | Chrome 核对两种菜单、普通与受保护目标按钮、确认文案、状态刷新、冲突名单、交接和新凭据登录。 |
| R02-A22 | PASS | 资料提交空 avatar 仍保留原值，重复原快照 409。浏览器无地址输入，保存后实库昵称为客户服务且头像仍为 existing.png。 |
| R02-A23 | PASS | 真实运行身份完成业务。两库各拒绝七类越权写入，含门闩、定义增删和改码、审计改删、DDL。开户及部署账号锁定后新连接均报 3118。 |
| R02-A24 | PASS | 本轮独立导出、两条部署路径、失败恢复、运行账号、真实前端构建与 Chrome 串联。部署示例另做语法、输入和清理检查。 |

## 负责人增量升级参考

1. 对照[部署说明及完整命令](../../t04-deployment.md#r02-存量升级与新装收尾)核准目标实例、版本回执和主体，备份并在副本演练，停止 Web 及其他写入。存量库保持原密钥和账户，跳过开户与 V001。全新库先按 User V1/V2、Auth V1/V2、Permission V1、首次开户、V001 的顺序完成基础部署。
2. 核对摘要，先执行 [V002](../../../sql/upgrade/V002__permission_policy_schema.sql) 创建 reference_permission_policy 和 reference_permission_policy_audit。逐表核验，DDL 单独提交。部分完成时保留现场，比对后只补经确认缺失的语句。
3. 专用连接设置本次真实部署主体 @upgrade_actor，首错停止且禁止自动重连，完整执行 [V003](../../../sql/upgrade/V003__init_permission_policy.sql)。事务只为原 GLOBAL 系统角色加两项授权，初始化 16 条策略。旧目录异常、系统成员不符合原基线或普通角色已有查询外的授权时先人工核查。保存 COMMITTED 回执，断线先回查再决定是否补做。
4. 检查 16 条策略、8 条可分配、零额外保护、两条新绑定及全部原有状态。为运行身份增授 permission_definition 的 name、description、enabled、update_time、update_by 列 UPDATE，策略表 SELECT 和四列 UPDATE，策略审计仅 INSERT。保留 T04 必需权限及应用库级 LOCK TABLES。Permission 更新会写回名称和说明，Web 只开放启停。撤回临时权限，再启用匹配的前后端，核验原凭据、角色和实际授权。升级后不能直接回退旧应用处理新授权。
5. 两个隔离库分别验证缺少主体被拒、末段 INSERT 缺权 1142 整笔回滚、恢复授权后成功、重跑被拒。存量库用原版本创建查询账户、普通角色、两种关系并停用角色，在停服窗口模拟已撤销 role:update 和已停用 user:restore。升级前后按原行比较账户、资格版本、角色、目录和绑定，原管理员与普通账户可登录。明确恢复 user:restore 后才生效。新装管理员拥有完整 16 项。

## 执行记录与复验条件

环境为 macOS arm64、Maven 3.8.3、JDK 17.0.1 / Zulu 21.0.6、release 17、Spring Boot 3.5.16、Docker 临时 MySQL 8.4.13、Python 3.12、Node 22.16.0、pnpm 10.20.0、Vite 7.3.8、系统 Chrome 和现有外部 Playwright。后端脱离工作区启动，使用在线认证、Origin、CSRF、独立 Cookie 和内存令牌，验证窗口设为 20 分钟。未写入凭据或会话到报告。

以下为实际命令归纳，省略机器路径和私有输入。OLD_JAR 来自 L3 基线归档，COPY 为候选副本，JAR 为相应可执行包，REPO 为现有 Maven 仓库。DIST 与 NEW_DIR 使用独立新路径。WORK 来自 start 的本轮输出。JAVA_HOME 按下文切换，浏览器设置 BROWSER_EXECUTABLE 及 PLAYWRIGHT_MODULE。实库 IT 使用夹具 Lab.env 提供的 t04run 运行身份。命令按工作目录分组，不能对业务库运行验证夹具。

| 位置及操作 | 实际命令与结果 |
| --- | --- |
| L3 基线及候选 | 基线用 git archive HEAD 提取 server 并配齐基线 SQL。候选用 `git ls-files -z --cached --others --exclude-standard -- server sql` 选取文件，以 tar 复制到新目录，排除忽略的本机配置。基线 JDK 21 测试 25 项通过。 |
| 候选后端 | `mvn -B -o -f "$COPY/server/pom.xml" clean verify` 两套 JDK 各 28 项，失败、错误、跳过均 0。21 追加 `org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom -Doutput="$COPY/effective.xml" org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree` 核对依赖。 |
| JDK 21 实库 IT | `mvn -B -o -f "$COPY/server/pom.xml" -Dtest=MySqlConnectionIT,CredentialFailureIT test` 两项通过，独立于 28 项。 |
| L3 归档检查 | `python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission` 两套包内各 16 个平台库均与所用仓库相同，敏感文件检查通过。 |
| 平台 HEAD 独立副本 | `mvn -o -B -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter,:capability-permission-starter -am clean package` 双 JDK 各 105 项，无失败、错误或跳过。仅选定依赖闭包。 |
| 架构 | `python3 -B ../platform-parent/tools/verify-architecture.py -o -ntp` 七组正反例通过。 |
| SQL | `../platform-sql-exporter/export-sql.sh "$COPY/sql/export.properties" -- -o` 后 `diff -qr target/delivery/t04 "$COPY/target/delivery/t04"` 无差异。`shasum -a 256 sql/{initialization,upgrade}/*.sql` 见摘要。 |
| web | `pnpm typecheck && pnpm test && pnpm build --outDir "$DIST"` 两套 vue-tsc 通过，22 项测试通过，跳过 0，构建成功。主包 612.52 kB，有大于 500 kB 的提示。 |
| L3 隔离环境 | `python3 -B ops/verification/t04_mysql.py start` 和 `python3 -B ops/verification/t04_mysql.py provision "$WORK" "$COPY/target/delivery/t04"`。两轮独占夹具，最终轮从空库开始。 |
| JDK 21 业务与页面 | `python3 -Bu ops/verification/t04_r02.py "$WORK" "$OLD_JAR" "$JAR" --dist "$DIST" --evidence "$NEW_DIR"` 运行两库升级、正式 HTTP、三组并发和 Chrome。用同源回环 HTTP 预览生产构建。另查 SHOW GRANTS、账号锁定后的登录拒绝、审计及头像终态。两轮均使用 `python3 -B ops/verification/t04_mysql.py stop "$WORK"` 完成回收。 |
| 文档和差异 | `bash -n` 检查升级示例，四个非法输入均退出 2。替身客户端核对主体行、SQL 原文、退出码和临时文件清理。实际数据库测试由夹具向 MySQL 客户端传入同一原件。另执行 Python AST、`node --check web/tests/t04-r02-browser.mjs`、相对链接、`git diff --check`、`git diff --cached --check` 及未跟踪文件核对。 |

平台快照的归档哈希与历史证据存在差异，故另做当前 HEAD 的独立重建。JDK 21 重编的类与已消费版本有差异。按相同 JDK 17 重建后逐个解包比较 16 个库，唯一不同条目均为 pom.properties 的生成注释，忽略注释后内容一致。未用历史哈希替代本轮验证。

过程中的失败已保留原因。基线缺 SQL 的副本补齐后重跑。开发中修正 DTO 和测试构造参数、测试代理装配，平台测试在允许本地监听的环境重跑。首次浏览器检查发现 Switch 和 Avatar 未注册，补齐并重新构建。随后截图保护在交接弹窗关闭动画中阻止采集，改为等待密码输入框移除后再截图。最终轮使用修正后的制品、脚本和新夹具。两套候选构建针对相同源码，完整业务联调使用 JDK 21。

## 差异、未执行项与治理

| 仓库 | 起止分支及 HEAD | 交付状态 |
| --- | --- | --- |
| platform-reference-app | dev，669ca72818446a607ce6f9a5959fff82a9327e29 | 开工干净。交付时 28 个已跟踪文件修改、24 个新增文件，全部未暂存。 |
| platform-parent | prod-L2-20261202，5022bc85e7e8ee2dfb7cf917eb9b64426ecb6981 | 工作区与暂存区干净 |
| platform-sql-exporter | main，0e9ba40c4de7a42d66b1c5f5a7f17b631fec9adb | 工作区与暂存区干净 |

终判保留 V3，依据是跨模块授权、凭据、并发和升级影响。未改生产依赖、构建契约、L2、工具实现、工程规范或原验收证据。bootstrap-tool 仅同步说明。无暂存、提交、推送、发布或生产部署。

未复跑固定 14 项和三项可分配旧断言的整套 T04 夹具。新脚本覆盖本轮适用的管理、菜单、本人改密和在线授权回归。未重做历史 HTTPS Cookie 专项、密钥与开户工具全矩阵、导出器全矩阵、Engineering Assets 安装、无关中间件或 V4 发布。未把历史通过计作本轮通过。未验证多实例、压力容量、客户库或生产网络。

[原 T04](../t04/README.md) 人工实践已完成，[R01](../t04-r01/README.md) 原实践记录保留。T04、R01、R02 和 Review R-02 均未正式关闭。首次开户工具 Java 化及标准部署 Checklist 延期，头像上传待 T07。T05 未授权。停在负责人复核节点。
