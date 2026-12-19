# L3 历史验证与制品复核

从原任务状态中分出早期验收、旧命令和批次来源。以下“当前”“本次”以原记录的版本为准。先按[实际候选](../status.md#现行制品基线)区分版本。新装使用[新装说明](../t04-deployment.md)，不得把历史库和脚本当作升级入口。

## 历史链接查找

旧证据保留原文。文件已移除或行号已变化时，在 `platform-reference-app` 使用下列修订和原仓内路径查阅。单文件用 `git show <修订>:<路径>`，目录用 `git ls-tree <修订>:<路径>`。仅用于查证，不运行旧迁移。

| 原引用 | 可用修订 | 现行入口 |
| --- | --- | --- |
| T03、T03-R01 的 `ops/migration/` 及其脚本、测试和锁文件 | `17399e6` | [独立提取工具](../../../platform-sql-exporter/README.md) |
| T04、T04-R01/R02、TIME-01 的旧初始化和升级 SQL | `90e0622` | [新装](../t04-deployment.md)与[升级分流](../../sql/upgrade/README.md) |
| T04-R02 的 `CredentialHandover.java` | `6176acd` | [R03 复核](../evidence/t04-r03/README.md) |
| WP05 用户检索任务书和第一阶段的 `RoleAdministrationController.java` 第 189 行 | `9e75233` | [第一阶段原证据](../evidence/wp05/stage1/README.md) |

## 批次对照

SNAPSHOT 坐标不能唯一定位内容。新批次按实际平台修订、工作区差异、制品来源、依赖树和包内摘要确认。[T05 验收记录](../evidence/t05/README.md)中的平台 `f4d1b90d81bc8999b8ec04f81179db70914f7d81` 和[摘要](../evidence/t05/artifacts.sha256)只代表当批证据，不代替本批核验。WP01 独立消费 `platform-parent` 的 `32b1b76ecd85679bbc5bf4bb57620e93763c8e5c`，核对结果见 [WP01 执行与验收报告](../evidence/wp01/README.md)。WP03 在隔离 Maven 仓库复用 `bfaadedc5781f84e75eb7d3f5547235bbf9aa88e` 对应的本地安装制品，见[应用依赖树](../evidence/wp03/server-dependencies.txt)、[JDK 17](../evidence/wp03/consumed-17.sha256) 和 [JDK 21](../evidence/wp03/consumed-21.sha256) 包内摘要。

组织与角色检索使用平台 `f3c0369` 和应用 `d9480f8` 各自叠加[本批工作区差异](../evidence/search/changes.sha256)。核对[应用依赖树](../evidence/search/server-dependencies.txt)、[JDK 17](../evidence/search/consumed-17.sha256) 和 [JDK 21](../evidence/search/consumed-21.sha256) 包内制品。SEARCH-R01 沿用上述后端，前端以[整改后构建摘要](../evidence/search/r01/web.sha256)为准。启用角色检索页面前须先配套升级 Permission 和服务端。

**原 WP05 第五阶段基准**　应用 `9e75233` 与平台 `1938505` 均叠加各自已确认的工作区成果。[联合复核与证据](../evidence/wp05/stage5/README.md)覆盖独立消费、两跳升级、真实岗位办理和[资格读取成本](../evidence/wp05/stage5/cost.md)。大角色授权存在超出页面等待时间的风险。负责人已认可第五阶段结果，保留大角色交付限制。修正前的服务仅用于[历史对照](../evidence/wp05/reliability-stage1/README.md)。

**WP05R 第五阶段补充候选**　2026-12-17，平台 `3d76058`，L3 `4bf9bde` 加本批差异。[专项索引](../evidence/wp05/reliability-stage5-supplement/README.md)区分两个任务书和不同批次。沿用第四阶段同批服务与开户工具，搭配[本批生产前端](../evidence/wp05/reliability-stage5-supplement/web.sha256)、27 表及同版部署检查表。原整改前页面不能代替本批页面。候选限单企业、单管理员、单同步实例、单权威主库及隔离验证。

## 分项及历史复验

**分项及历史复验**　下列旧包、旧协议和任务专用入口须按相应批次的源码、POM、SQL 与夹具使用。T05 的 `business`、`wp05` 使用当时的写协议。本轮复用的是 `matrix` 新装故障组。

- 用 `python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission --delivery "$DELIVERY"` 核对五项能力的导出和服务包依赖。
- 以 `python3 -Bu ops/verification/wp01_upgrade.py "$DELIVERY" "$T05_JAR" "$WP01_JAR"` 单独复验第一跳。中间包必须匹配 27 项 WP01 基线，不得传 WP05 服务包。
- 以 `python3 -Bu ops/verification/wp05_upgrade.py "$STAGE1" "$STAGE2" "$SERVER21"` 复验两跳连续升级和恢复。准备两阶段封存原件、历史 Git 修订（含 `a4672525`）、同批 JDK 21 服务、Node 22 及已安装的 web Vite。另用 `python3 -Bu ops/verification/t05.py wp05 "$DELIVERY" "$JAR" "$TOOL" --it-repo "$REPO"` 独立验证新装授权和实库 IT。使用 server/target 内的本批服务包、同批独占离线仓库和对应 POM。
- [第四阶段验证入口](../evidence/wp05/stage4/README.md#复验入口)分开核对目录 HTTP、页长与故障、五条岗位路径、降权时序、代理诊断和既有页面回归。新页面配旧服务仅用于隔离反例。
- 用 `python3 -Bu ops/verification/t05.py business "$DELIVERY" "$JAR" "$TOOL"` 执行新库开户、授权、实库业务与审计回滚。将 business 换为 matrix 验证新装故障和分权。r03、显式 IT 和 browser 的隔离运行、前置变量与新批次规则见[WP01 执行记录](../evidence/wp01/README.md#执行与复验)。
- 原 WP05 及此前配套版本保留原时间业务组。修正第三、四阶段使用 `python3 -B ops/verification/time_01.py "$DELIVERY" "$JAR" "$TOOL" Asia/Shanghai --grant-v1` 验证独立新库、Java 开户、登录、策略、授权确认、登记和终态时间。将时区替换为 `UTC` 在另一新实例复核。八向业务验证另见[第三阶段记录](../evidence/wp05/reliability-stage3/README.md)。实办、恢复、目录批读和配套版本见[修正第四阶段](../evidence/wp05/reliability-stage4/README.md#复验入口)，继续按唯一管理员和单主库边界准备交付。
- 第五阶段修正候选按[适用性和实测记录](../evidence/wp05/reliability-stage5-supplement/verification.md)核对。[原合成岗位练习](../evidence/wp05/reliability-stage5-supplement/manual.md)配套原源码。现工作区按[review-04 与 review-03 对照指南](../evidence/ux-r3/manual.md)分别启动，独立建库，真实页面经同源代理连接同版服务。人工判断、客户容量和切换授权分别记录。
- 另用 `python3 -B ops/verification/t04_mysql.py start` 建立临时实例，将输出的私有目录记为 `WORK`。运行 `python3 -B ops/verification/t04_mysql.py provision "$WORK" "$DELIVERY"` 后，选用 `python3 -B ops/verification/t04_mysql.py matrix "$WORK" "$JAR"` 验证失败和冲突，或 `python3 -B ops/verification/t04_r02.py "$WORK" "$JAR"` 验证重启、授权、并发与业务流程。两条路径各用自己的全新实例。无论结果如何，结束后用 `python3 -B ops/verification/t04_mysql.py stop "$WORK"` 核对标签并回收该实例。

## 历史 SQL 复核

`docs/evidence/` 及以下各节中的 SQL 路径、执行命令、客户端与摘要均属于对应的历史基线。按当时修订复核，不用作当前部署说明。原报告和验收结论保留，当前新库仅使用[现行入口](../t04-deployment.md)。历史 SQL 已移出正式目录，可在本仓用 `git show <修订>:<原路径>` 读取，并与原记录的 SHA-256 对照。例如在本仓执行 `git show 90e0622:sql/time-01/V001__init_system_permissions.sql | shasum -a 256`。

保留原 T03 的 `ops/verification/t03_mysql.py` 中 `read_delivery` 和 T04 的 `ops/verification/t04_http.py`。前者仅校验当时 User、Auth 各 V1/V2 的两模块交付，后者的管理验证限定原 14 项权限。两者须与相应历史制品配套使用。现行五模块、28 项权限走上节入口。

| 历史基线 | 本仓修订 |
| --- | --- |
| T04、R01、R02、R03 | `f83e2a2`、`669ca72`、`6176acd`、`d8ebf35` |
| TIME-01 | `90e0622` |
| SQL-BASELINE-01 及 T05 开工前基线 | `f6b8e6b` |

## T03 环境配置专项验证

2026-12-10，按 Engineering Assets 1.0.0 和两仓规范执行。L3 `dev@9b9ca10` 开工时仅路线已有五项登记，平台 `prod-L2-20261202@21dac19` 干净。负责人为降低本地 JAR 启动成本批准[方案 B](../architecture.md#t03-实际认证接入)。初判、终判均为 **V3，C01–C11 PASS**。变更影响 L3 制品和 HTTP 开发例外的默认可用性。原报告的打包说明和 PASS 对应原候选，人工验收依据为负责人确认。

| 检查 | 本次结果 |
| --- | --- |
| C01、C02 | 主配置移除默认 local。独立目录只复制受控 server 文件，加入仅含 `reference.auth.origin=http://127.0.0.1:5173` 的 YAML 夹具。有效 POM 允许 local，两个 JAR 的主配置与源码一致，local 与夹具逐字节一致。 |
| C03 | 本机配置保留在原处，密码外部注入。两个包的应用资源只有上述两份 YAML。10 类无秘密标记文件在资源复制和增量打包中均被排除。核对内嵌依赖、密钥及审批文件，未发现秘密。无 local 文件时也通过独立构建和制品核验。 |
| C04–C06、C08 | 实际 JAR 六次按指定原因退出 1：无活动 Profile 使用 HTTP、qa 缺少 Origin、qa 使用 HTTP、local 非回环监听、非回环 HTTP 来源、来源带路径。qa 未读取包内 local 来源。命令行显式 local 且仅用包内来源时登录、本人查询、退出依次为 200、200、204。环境变量激活 local 的实库认证亦通过。 |
| C07 | 隔离 MySQL 8.4.13 上验证开户分权、并发与回滚，匿名 401、在线身份、刷新轮换及重放撤销、失效、注销、CSRF 与跨源拒绝、权威故障 503 及恢复。临时 qa 使用 HTTPS Origin，Chrome 经回环 TLS 代理访问新构建的 dist，登录、重载、退出通过，刷新 Cookie 符合 Secure、HttpOnly、Strict、host-only 和 `/api/auth`，退出后清除。测试容器、临时凭据与证书已回收。 |
| C09 | macOS、Maven 3.8.3、Boot 3.5.16，JDK 17.0.1 和 21.0.6 分别执行 `clean verify`，各 13 项，失败、错误、跳过均为 0。实库与浏览器使用新 JDK 21 包，另跑 MySqlConnectionIT 1 项通过。 |
| C10、C11 | 核对架构、启动方式、两仓状态与路线及完整 Git 差异。范围限于 L3 主配置、POM、专项夹具及文档和平台两份治理记录。原验收与整改档案保留。 |

**制品溯源。** 隔离 Maven 仓库先排除旧平台目录，按 [R03 摘要](../evidence/t03-r03/platform-jars.sha256) 核对 28 个平台制品。两包各 14 个平台依赖与仓库逐字节一致，4 份 SQL 与 Starter 原件相符。JDK 17、21 新 JAR 的 SHA-256 依次为 `afbc07e64103ab01a94754cb3ab9bb69548bf25e2606eeda80c76caed5872e5c`、`25c87555d80d7420735c30bad17503f53da192fc1424a53ad5bb20eb405317b7`。

**复验入口。** 按 [R03 独立验证](../evidence/t03-r03/README.md#在同批制品上复验) 准备隔离库和应用副本，将上述夹具置于 `src/main/resources/application-local.yml`，另留源外审核原件。运行 `mvn -B -o -s "$SETTINGS" "-Dmaven.repo.local=$REPO" -f "$SERVER/pom.xml" clean verify help:effective-pom dependency:tree`。给 `t03_artifacts.py` 追加 `--local-fixture "$FIXTURE"`。在同一临时库完成 bootstrap 和 verify 后、stop 前执行 `python3 -B ops/verification/t03_http.py verify-profiles "$INSTANCE" "$SERVER_JAR"`。HTTPS 参照[原浏览器入口](../evidence/t03/README.md#9-从源码实际运行)，本次使用临时 qa。首次制品检查的参数注册顺序已修复，实库测试首次未找到 Maven，改用绝对路径后执行成功。

本次未改平台实现、依赖、数据库或前端协议，按影响验证独立消费及实际链路，未复跑平台全量、全浏览器竞态或发布专项。IDEA 配置按入口核对，未操作 IDE。Vite 保留主包体积提示。

## T02 独立工程骨架验收（签核前历史记录）

开工时平台 `prod-L2-20261202` 为 `32787e3c38708e1324220e12c1db625661377998`，L3 `dev` 为 `6f3bad54e44ec07f6ed239ac8a51f47c9cb1822f`。两个工程均已有独立 Git 和 origin，工作树及暂存区干净。保留原分支、远端和评审打包入口。平台变化限于两份跨层治理记录。

应用独立使用 Boot 3.5.16、release 17、MyBatis-Plus 3.5.16。可执行 JAR 以 Zulu 21.0.6、Maven 3.8.3 构建，应用驱动由 Boot 管理为 9.7.0。User 迁移沿用 Flyway Core/MySQL 11.20.3 和 Connector/J 26.10.0，在 MySQL 8.4.13 实测。模板来自 pure-admin-thin 非国际化 main，6.2.0，提交 `f0ff132561ab684bb78379239adf29f9a38ac7f1`。应用固定 Node 22.16.0、pnpm 10.20.0。按上游版本裁剪得到的初始锁命中已公开的生产依赖告警。本期保留模板与工具主线，对命中项作定向调整，其中 Axios 为 1.22.0、Vue 为 3.5.47、Vite 为 7.3.8。实际完整版本按本工程锁文件解析。

| 编号 | 结果 | 本轮实际证据 |
| --- | --- | --- |
| B01 T01 关闭 | PASS | 负责人接受 V1 PASS 并批准关闭。核对 L3 本页、路线与平台 `docs/governance/{status,l2-roadmap}.md`。原 A01–A09、延期及阶段门禁保留。 |
| B02 独立 Git | PASS | `git rev-parse --show-toplevel` 分别指向两个工程，前端没有嵌套仓库。使用 `git check-ignore --no-index` 对照打包脚本，19 种本地输入排除、8 种源码/锁/许可/示例保留。 |
| B03 独立 Maven | PASS | 官方 Boot 父 POM，导入平台 BOM。把客户 POM 与 src 单独复制到无平台源码的目录，JDK 17、21 各完成离线 `clean verify`。见[独立构建](../evidence/t02/server-verification.txt)。 |
| B04 制品来源 | PASS | 从开工时干净 HEAD 导出平台源码；在无 `com/platform` 的仓库安装本轮快照，核对 41 份 POM、28 个 JAR，包内 9 个平台 JAR 再按字节比对。[安装记录](../evidence/t02/platform-install.txt) · [SHA-256](../evidence/t02/platform-artifacts.sha256) |
| B05 后端运行 | PASS | 空目录真实启动 Boot JAR，两次 GET 为 200，POST 为 405。平台封装与追踪头匹配；运行账号通过 MyBatis 工厂和测试 Mapper 连接 MySQL 并执行 SELECT 1。[运行与测试](../evidence/t02/server-verification.txt) |
| B06 依赖边界 | PASS | 应用运行树及 JAR 内含 Web、Jackson、Log、MyBatis；无 L2 Starter、Security、Redis、Flyway、测试 Mapper。迁移进程单独解析一个平台 User JAR，无身份 SPI。[依赖树](../evidence/t02/server-dependency-tree.txt) · [包内摘要](../evidence/t02/server-build.txt) |
| B07 模板 | PASS | [上游与裁剪依据](../evidence/t02/web-baseline.md)记录源码提交、版本、工具链和实际复用的布局、标签页、响应式菜单及主题。随包保留[上游许可证](../../web/public/LICENSE-pure-admin.txt)及[第三方声明](../../web/public/THIRD-PARTY-NOTICES.txt)。 |
| B08 前端构建 | PASS | 最终锁在新目录冻结安装成功。两套类型检查、5 项响应契约测试和 Vite 构建通过；两次构建 15 个产物摘要一致。[构建记录](../evidence/t02/web-build.txt) · [依赖安全公告复核](../evidence/t02/web-audit.json) |
| B09 数据库迁移 | PASS | User 首次执行 2、重跑 0，共库显式 baseline 0 后仍执行 V1/V2，客户记录保留。独立 L3 测试历史通过。同名表/视图/历史/约束、错误校验和、未审核单 V1、失败历史均拒绝。[实库结果与命令](../evidence/t02/db-migration.md) |
| B10 开发边界 | PASS | 指南两段 SQL 在新库逐字执行，随机生成两份凭据，运行账号仅有 User 历史表 SELECT。实库六项越权请求获 MySQL 1142。两个开发服务监听回环地址，应用不接收迁移凭据。 |
| B11 浏览器联通 | PASS | 真实 Chrome 经 Vite 调用实际 JAR。观察加载态，核对 200 的业务数据和追踪头；停止 JAR 后返回 500、旧 UP 消失；重启后同页重试得到新的 200 和 traceId。[网络记录](../evidence/t02/browser-network.json) · [成功截图](../evidence/screenshots.md#t02) · [失败截图](../evidence/screenshots.md#t02) |
| B12 可复现交付 | PASS | [负责人指南](../getting-started.md)覆盖从建库到断点和停机。已在真实 JAR 上用 JDK 调试器断在 `SystemStatusController.status()` 第 18 行，恢复后返回 HTTP 200、业务码 0。 |

B01–B12 已全部通过。改动限于独立应用及其部署作业，平台公共契约、数据库脚本和生产源码均无变更，最终维持 V2。负责人尚待复核和决定是否关闭 T02。当前两个仓库均存在未提交的本轮修改，暂存区为空，未提交、推送、合并或发布。[两个工程的完整文件清单](../evidence/t02/git-files.txt)

开发指南专项实际执行了以下步骤，环境值使用本次本机专用库与随机密码，全部成功。数据库详情、后端命令与前端结果分别见各项证据。

1. 管理员执行指南两段 SQL；在两段之间用作业 JAR 运行 `user migrate`、`user validate`、`reference migrate` 及第二次 `user migrate`。实际执行脚本数为 2、0、0、0。
2. 只用运行者环境执行 `mvn -B -o -s "$SETTINGS" "-Dmaven.repo.local=$REPO" -f server/pom.xml -Dtest=MySqlConnectionIT test`，1 项执行，失败、错误、跳过均为 0。
3. 在备用端口启动 `SERVER_PORT=18080 java -jar server/target/reference-server-0.1.0-SNAPSHOT.jar`，在 web 下启动 `L3_API_PROXY_TARGET=http://127.0.0.1:18080 corepack pnpm dev --port 15173`。访问 15173 的状态接口获得 HTTP 200、业务码 0 和匹配的追踪头。`lsof -nP -iTCP:<端口> -sTCP:LISTEN` 分别只列出 `127.0.0.1:15173` 和 `127.0.0.1:18080`。
4. 本机调试采用 JDK 21 的 `jdb -attach`，设置 `stop in com.platform.reference.system.SystemStatusController.status`，在 HTTP 调用时命中源码断点，继续后验证响应。IDEA 菜单操作是手工复现说明，本轮调试取证使用 JDWP/JDB。
5. 评审 ZIP 向新建的源外目录输出，保留负责人原先生成的评审包。用测试夹具核对默认和 `--full` 模式，以及私密配置与运行数据排除规则。在最终工程上两种模式均检验 CRC，并与 Git 已跟踪或可纳入的全部 89 个文件逐项比对内容，退出码均为 0。

本轮处理了模板锁定依赖的已公开告警。初始 `pnpm audit --prod` 显示 21 项高、25 项中、1 项低；最终锁的生产依赖及含开发依赖的全量检查均为 0 项已知告警。生产构建主 JS 为 511.36 kB（gzip 178.70 kB），Vite 保留默认的 500 kB 提示。模板上游没有固定 pnpm 的精确版本，本应用在兼容范围内选择并锁定实测工具版本。

验收结束后前后端已停止，临时 MySQL 实例已回收，本次指南生成的五份临时凭据文件已移除。

本期仅提供本地公开状态页面和离线部署作业。User 运行接线、管理员引导、认证和管理权限按 T03/T04 授权推进，库存按 T05/T06 授权推进。此前 V4 交付、生产部署、平台历史全量专项和商业发布均未在本轮执行。

## T01 历史平台基线

| 核对项 | 实际值 |
| --- | --- |
| Maven / 工具链 | `com.platform:platform-parent:0.2.0-SNAPSHOT`，同版 `platform-bom`；根 POM 声明 Spring Boot 3.5.16、Java release 17。 |
| 平台分支 / 实施基线 | `prod-L2-20261202`，`e7aeb94e70efb81206e76dd042652a2928497258`（审计收口）。恢复工作时工作区干净、暂存区为空。 |
| 暂停前现场 | 初检 HEAD `5b47530de8fe1b1be53a68474bf798e70b45f1cb`；平台 status、l2-roadmap 及 T14 审计归档存在未暂存的关闭记录，暂存区为空。目标目录原先不存在，暂停时仅已建 L3 根目录与空 docs。负责人提交后复核，三份文件内容与暂停前一致，平台代码、POM 未变。 |
| 平台能力 | User、Auth、Permission、Tenant、Organization、Settings、File、Audit 均有 API 与 Starter。T13、T13-R01、T14 已由负责人正式关闭。 |
| 输入依据 | 已完整核对规划 v1.0 和最新 T01 授权，并按上述实际源码及工作树核对。源码、POM 与接入指南用于判断契约；独立客户夹具和历史验收不作为 L3 运行证据。 |

## T01 历史验收记录

初判与终判均为 **V1**。本轮仅产生五份 L3 Markdown 和两份平台治理 Markdown 的增量，无构建输入、公共契约、数据库或运行行为变更。

| 编号 | 结果 | 本轮证据 |
| --- | --- | --- |
| A01 平台基线 | PASS | 对照根 POM、BOM、八个能力 API/Starter、治理记录与实际 Git 状态；基线变动仅为负责人提交的三份审计收口文档。 |
| A02 工程组织 | PASS | 独立枚举同级目录，包括隐藏项；仅有五份文档及 docs 子目录。所有 POM 的模块登记均无 L3，未初始化 Git。 |
| A03 架构决策 | PASS | 平台原有 Markdown 未占用 LD01–LD12；L3 正式表连续且每项一行，批准方向与待定实现分别说明。 |
| A04 架构设计 | PASS | 对照实际 API、SPI、装配、事务模板及独立客户接线，核对在线认证先于身份建立、仓库全链路授权、File 预上传及同源绑定、Audit 必记事件与回滚。迁移、部署及失败恢复均有适用边界。 |
| A05 研发规范 | PASS | 逐项核对授权要求的 15 类内容，涵盖独立消费、前后端与持久化约定、安全、事务、迁移、分级验收及回流；引用平台规范按制品修订定位。 |
| A06 研发路线 | PASS | T01–T10 十项逐一登记，包含启动依据、范围、最小成果、关键验证和统一复核要求；T05/T06 明确提前接入的依赖与开放条件。 |
| A07 文档归属 | PASS | 五份文档职责及入口齐备。检查五份新文档和两份平台治理文档的相对链接目标及章节锚点；平台仅维护跨层信息。 |
| A08 治理一致性 | PASS | 对照平台差异核对 T14 关闭，T15–T20 状态、阶段与发布门禁，以及原 CONDITIONAL PASS、管理性收口和延期记录。T01 待复核，后续任务未授权。 |
| A09 修改范围 | PASS | 对照实施基线核对平台仅两处授权文件，暂存区为空；独立枚举 L3 验证全部新增范围。未改代码、构建、配置或历史归档。 |

从工作目录执行的核对包括 `git -C platform-parent rev-parse HEAD`、`git -C platform-parent status --porcelain=v1 -b --untracked-files=all`、`git -C platform-parent diff --cached --name-status`、`git -C platform-parent diff --check`、`git -C platform-parent diff --unified=1` 和 `rg --files --hidden --no-ignore platform-reference-app`。另用 `rg` 定位源码与客户示例，用 Python 标准库检查实际目录、POM 模块、编号唯一性、源码类型、引用路径和 Markdown 相对链接及锚点。

本轮适用的文档检查均已完成。未执行 Maven 构建、双 JDK、数据库、Redis、浏览器、独立客户运行或 CI，这些专项留待实际变更或阶段门禁触发。现有夹具与平台历史验收均未复跑；独立制品消费、模板构建、浏览器安全、并发与事务、迁移及部署能力仍需 L3 后续实测。

## 原 WP01 部署清单

下行的“现行表”是原 WP01-R01 版本，按修订 `82aef27:标准部署Checklist.xlsx` 取回。文件名沿用至今，当前步骤见[版本分流](../status.md#现行制品基线)。

| 事项 | 原记录 |
| --- | --- |
| 标准部署 Checklist | [现行表](../../标准部署Checklist.xlsx)保留三页和新装 22 步，研发库升级简化为 U1–U4，摘要 `d5c23ff23a754456eb160e1db303b8dd6d78fa8f33a5058d58c8a141b97db953`。T05 人工部署版取 `a467252:标准部署Checklist.xlsx`（`24f0e50` 修订、`1c11ac8` 更名），[原始技术验收表](../evidence/t05/artifacts.sha256)取 `4d495b9:标准部署Checklist.xlsx`。 |
