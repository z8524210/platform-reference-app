# L3 当前状态

本页维护 L3 的任务状态、授权、复核及关闭结论。[研发路线](roadmap.md)维护依赖与退出条件，[架构设计](architecture.md)维护设计决策。L0–L2 状态及必要跨层决策查阅所消费版本的 `platform-parent/docs/governance/status.md` 和对应交付资料。

## 现行制品基线

以 [server/pom.xml](../server/pom.xml)、[开户工具 POM](../bootstrap-tool/pom.xml)、[前端声明](../web/package.json)和[导出配置](../sql/export.properties)核对实际装配。服务使用独立 Spring Boot 3.5.16 父 POM、Java 17 编译基线、`com.platform:platform-bom:0.2.0-SNAPSHOT`，接入 User、Auth、Permission、Organization 和 Audit。部署入口为[接入指南](getting-started.md)、[新装说明](t04-deployment.md)及 [T05／WP01 升级指南](../sql/upgrade/README.md)。

SNAPSHOT 坐标不能唯一定位内容。新批次按实际平台修订、工作区差异、制品来源、依赖树和包内摘要确认。[T05 验收记录](evidence/t05/README.md)中的平台 `f4d1b90d81bc8999b8ec04f81179db70914f7d81` 和[摘要](evidence/t05/artifacts.sha256)只代表当批证据，不代替本批核验。WP01 独立消费 `platform-parent` 的 `32b1b76ecd85679bbc5bf4bb57620e93763c8e5c`，核对结果见 [WP01 执行与验收报告](evidence/wp01/README.md)。WP03 在隔离 Maven 仓库复用 `bfaadedc5781f84e75eb7d3f5547235bbf9aa88e` 对应的本地安装制品，见[应用依赖树](evidence/wp03/server-dependencies.txt)、[JDK 17](evidence/wp03/consumed-17.sha256) 和 [JDK 21](evidence/wp03/consumed-21.sha256) 包内摘要。

组织与角色检索使用平台 `f3c0369` 和应用 `d9480f8` 各自叠加[本批工作区差异](evidence/search/changes.sha256)。核对[应用依赖树](evidence/search/server-dependencies.txt)、[JDK 17](evidence/search/consumed-17.sha256) 和 [JDK 21](evidence/search/consumed-21.sha256) 包内制品。SEARCH-R01 沿用上述后端，前端以[整改后构建摘要](evidence/search/r01/web.sha256)为准。启用角色检索页面前须先配套升级 Permission 和服务端。

**原 WP05 第五阶段基准**　应用 `9e75233` 与平台 `1938505` 均叠加各自已确认的工作区成果。[联合复核与证据](evidence/wp05/stage5/README.md)覆盖独立消费、两跳升级、真实岗位办理和[资格读取成本](evidence/wp05/stage5/cost.md)。大角色授权存在超出页面等待时间的风险。负责人已认可第五阶段结果，保留大角色交付限制。修正前的服务仅用于[历史对照](evidence/wp05/reliability-stage1/README.md)。

**WP05R 第五阶段补充候选**　2026-12-17，平台 `3d76058`，L3 `4bf9bde` 加本批差异。[专项索引](evidence/wp05/reliability-stage5-supplement/README.md)区分两个任务书和不同批次。沿用第四阶段同批服务与开户工具，搭配[本批生产前端](evidence/wp05/reliability-stage5-supplement/web.sha256)、27 表及同版部署检查表。原整改前页面不能代替本批页面。候选限单企业、单管理员、单同步实例、单权威主库及隔离验证。

**当前人工复核版 review-04**　2026-12-19，应用 `e26d9f1` 加[本轮差异](evidence/ux-r3/changes.sha256)，平台 `fb701c8` 加[配套差异](evidence/ux-r3/jvm/provider.sha256)。坐标未变，Permission API、Starter、应用服务、原登记表加四列及其列权、新页面须按[同批输入](evidence/ux-r3/README.md)使用。保留 review-03 和全部历史批次的配套原件。两版本仅在各自的隔离环境中对照，沿用单企业、单管理员、单同步实例和单权威主库边界。

## 授权与复核

**WP05 正式验收前体验整改 UX-R3 · 2026-12-19**　[8 项整改与配套回流](ux-r3-plan.md)已完成。两仓 V3 工程验证通过，review-04 可按[八项操作单](evidence/ux-r3/manual.md)进行本机人工验收。保留 review-03。见[交付报告](evidence/ux-r3/README.md)、[实测成本及适用边界](evidence/ux-r3/performance.md)与[异常复验](evidence/ux-r3/verification.md#修正和复验记录)。待负责人实际核验。WP05 保持开放。未进行正式验收、关闭、客户切换、发布或后续建设。

**体验整改决策 · 2026-12-18 当日记录**　负责人已确定 F025 的历史信息留存范围、F011-B 的创建时间排序及岗位可见范围、F022 的本人联系方式维护及 T07 归属。见[14 项待办与建议顺序](ux-feedback.md#体验整改决策与顺序)。建议 WP05 正式验收前处理 8 项，验收后近期推进 F011-B，另 5 项按[后续节点](roadmap.md#跨阶段体验待办)处理。三项新能力均未实施。本次仅登记决策，未授权开发、变更平台契约或调整正式验收标准。

**用户体验整改专项 UX-R2 · 2026-12-18**　已按 review-03 [操作指南](evidence/ux-r2/manual.md)的 22 项场景整理[本地人工核验结果](evidence/ux-r2/manual-results.md)，部分依赖预置数据的子场景未覆盖。另有 [WP05 岗位核验 05-1～05-18](ux-feedback.md#wp05-岗位核验追加待办)经负责人确认通过。两批均未反馈阻塞操作的问题。UX-R2 和 WP05 保持开放，未进行正式验收或任务关闭，未授权客户切换、发布或启动下一阶段。

四批整改以 L3 `7e01219` 为起点，依据 [review-02 反馈](ux-feedback-review-02.md)和[专项实施任务书](ux-r2-plan.md)执行。[逐项对照](evidence/ux-r2/coverage.md)和[技术验证报告](evidence/ux-r2/README.md)保留提交人工审核时的记录。F004 及既有跨阶段待办维持原安排。

**现有功能体验整改 · 2026-12-18**　负责人授权结束仅记录反馈的安排，以 L3 `9c95cd6` 为起点，保留原体验版。复验版为 `review-02`。[专项记录](evidence/ux-review/README.md)、[逐项处理](ux-feedback.md#本轮整改记录)及[新旧版复验入口](evidence/ux-review/manual.md)供负责人核对。WP05 仍开放。正式接受、关闭、客户切换与下一阶段均须另行授权。

**后续研发待办 · 2026-12-18**　T07 建设 [F022 本人联系方式](roadmap.md#f022-本人联系方式)及 [UX07 岗位授权与交接](roadmap.md#ux07-岗位授权与交接)，结合 T06 实践评估 [UX10、UX15 人员综合权限](roadmap.md#ux10-和-ux15-人员综合权限评估)。T08 前完成 [UX17 管理员交接与应急恢复](roadmap.md#ux17-管理员交接与应急恢复)决策，结合 T08 实施验证。项目整体成型后复核 F004 工作台布局。进展和依据统一记在[研发路线待办](roadmap.md#跨阶段体验待办)。现有授权和客户交付限制不变。

2026-12-04，负责人认可《L3 标准客户应用整体架构设计与实践建设规划》v1.0，并在 T01 授权中明确同级建目录、五份文档归 L3、两份跨层治理文档归平台。T01 验收时工程仅有文档。随后按负责人要求新增项目评审包脚本，用法见 [README](../README.md)。负责人于同日正式接受 T01 的 V1 技术验收 PASS，批准关闭 T01，并授权 T02 独立工程骨架建设。

| 事项 | 状态 |
| --- | --- |
| 总体决策 | LD01–LD12、TD01–TD07 已认可并正式登记，完整内容只维护在[架构设计](architecture.md)。 |
| L3-T01 | V1 技术验收 PASS，负责人已正式接受并批准关闭。 |
| L3-T02 | 2026-12-05 负责人接受 V2 技术验收 PASS，正式关闭。 |
| L3-T02-R01 | 数据库迁移工具与 SQL 交付优化，初判及终判 V2，RA01–RA26 技术验收 PASS。2026-12-05 负责人接受并正式关闭，不启动 T02-R02。详见[逐项验收及真实制品证据](evidence/t02-r01/README.md)。 |
| L3-T03-P01 | 2026-12-05 单项授权，落实 MD01–MD09 与 T03-D02。初判、终判 V3，M01–M18 技术验收 PASS，2026-12-05 负责人接受并正式关闭。[完整执行报告及实库证据](evidence/t03-p01/README.md)。 |
| L3-T03 | 2026-12-05 负责人批准 D01–D08，原验收使用 P01 工具落实 D02。原 A01–A24 技术验收 V3 PASS。2026-12-10，负责人已完成并接受人工验收，接受原技术验收结果，批准调整 local 配置决策。[配置专项](#t03-环境配置专项验证) V3 PASS，按负责人授权正式关闭 L3-T03（**CLOSED**）。[原执行报告](evidence/t03/README.md) · [负责人实践入口](getting-started.md) |
| L3-T03-R01 | **CLOSED**。负责人已接受原 V2 技术验收 PASS 并正式关闭。A01–A24 及 MySQL 首装、增量证据保留于[原始执行报告](evidence/t03-r01/README.md)。 |
| L3-T03-R02 | **CLOSED**。**通用 SQL 提取工具独立工程化与旧迁移执行器移除**。负责人单项授权。初判与终判 V2，A01–A24 技术验收 PASS，2026-12-05 负责人已接受结论并正式关闭 R02。独立化、L3 清理与逐项证据见[本轮执行报告](evidence/t03-r02/README.md)。 |
| L3-T03-R03 | **CLOSED**。2026-12-06 负责人接受原 V3 技术验收 PASS，A01–A46 全部通过，正式关闭 R03。本轮数据库迁移及 SQL 交付机制专项结束，不启动 R04，独立 SQL 导出工具维持当前成果。[负责人签核](../../platform-parent/docs/governance/l3-t03-r03/README.md#负责人签核) · [独立应用验证](evidence/t03-r03/README.md) |
| JAVA-NAME-01 | 2026-12-11，负责人接受 V3 技术验收 PASS，正式关闭（CLOSED）。原验收消费 `prod-L2-20261202@da6c5a1` 加当时命名差异构建的 `0.2.0-SNAPSHOT`。双 JDK 各 13 项及 JDK 21 实库在线认证通过。[跨层迁移与摘要](../../platform-parent/docs/governance/java-name-01.md)。 |
| USER-AUTH-PC-01 | 2026-12-11，负责人接受 User/Auth 密码及凭据处理优化 V3 技术验收 PASS 及 Review R-01 整改验证结果，[专项与 Review R-01 均正式关闭（CLOSED）](../../platform-parent/docs/governance/user-auth-pc-01.md#负责人接受与正式关闭)。原验收中，L3 使用当时的平台开发快照复验首次开户、真实登录及故障协议。[P01–P20 与制品来源](../../platform-parent/docs/governance/user-auth-pc-01.md)。 |
| Auth 密钥辅助工具 | 2026-12-11，负责人接受 AK01–AK15 实施成果、AKT01–AKT20 原验收 V2 PASS 和 [CLI 体验优化复验 V2 PASS](../../platform-parent/docs/governance/auth-key-tool.md#cli-交互体验复验)，认可实际使用体验，[建设专项及 CLI 优化均正式关闭（CLOSED）](../../platform-parent/docs/governance/auth-key-tool.md#负责人接受与正式关闭)。原验收的 L3 [实库入口](../ops/verification/auth_key_rotation.py) 使用同一 Web JVM 核验轮换、过渡、截止、应急与在线会话边界。[接入指南](getting-started.md#5-部署密钥首次开户与日常启动)。 |
| 首次账户初始化辅助工具建设专项 | 2026-12-11，负责人接受原 V2 技术验收 PASS，认可 BST01–BST20 全部通过，[正式关闭（CLOSED）](evidence/bootstrap-tool/README.md#负责人接受与正式关闭)。当时的预检范围限于 local 可信回环 TLS 场景。[CLI 交互及排版优化](roadmap.md#延期处理事项)已转入 BOOTSTRAP-JAVA-01。 |
| L3-T04 基础管理与菜单权限 | 2026-12-13 负责人接受[原 V3 PASS，T04-A01–A16](evidence/t04/README.md)及人工实践成果，原 Review R-02 正式接受并关闭。当时权限管理不再新增整改，整体关闭延至 T05 第一版建成后。2026-12-14 负责人接受原技术验收及联合人工验收结果，T04 整体正式关闭（**CLOSED**）。 |
| L3-T04-R01 初始化 SQL 精简 | 2026-12-13 正式接受并关闭（CLOSED）。[V2 R01–R12](evidence/t04-r01/README.md)及同一部署主体零参数 V001 实践。 |
| L3-T04-R02 管理授权与权限体验 | 2026-12-13 正式接受并关闭（CLOSED）。[V3 R02-A01–A24](evidence/t04-r02/README.md)保留当时的强制凭据交接规则及增量升级实践。 |
| L3-T04-R03 敏感授权交互及增量 SQL | 2026-12-13 负责人完成最后一次体验，正式接受并关闭（CLOSED）。[V3 A01–A20](evidence/t04-r03/README.md)。现行[范围确认](administration.md)沿用 R03，确认表已并入应用建表基线。 |
| 原始验收证据归档及工作空间 ZIP 优化 | 2026-12-13 负责人接受 V1 PASS（E01–E10）。[历史索引](evidence/screenshots.md)与本地原件分离。 |
| BOOTSTRAP-JAVA-01 | 2026-12-13 单项授权，含原 CLI 交互及排版延期项。[初判及终判 V2，BJ01–BJ24 技术验收 PASS](evidence/bootstrap-java-01/README.md)。负责人在 IDEA Terminal 和独立实践库完成首次开户，反馈转入 R01。负责人正式接受原 V2 PASS 与人工实践并关闭（CLOSED）。 |
| BOOTSTRAP-JAVA-01-R01 | 2026-12-13 单项授权。[初判及终判 V2，BJR01-A01–A20 技术验收记录](evidence/bootstrap-java-01-r01/README.md)。BJ-UX01 在真实 IDEA 复现并修复，BJ-UX02 开放主机并验证远程 TLS，BJ-UX03 重排帮助，BJ-UX05 开放单 Profile。上述四项完成。负责人完成最终人工复验，接受原 V2 PASS 和复验成果，正式关闭（CLOSED）。 |
| TIME-01 | 2026-12-13 正式授权开工，承接 BJ-UX04。按修订 TIME-D16 在全新隔离数据库验证，无历史业务数据迁移。[初判及终判 V3，TM-A01–A20 技术验收 PASS](../../platform-parent/docs/governance/archive/time-01.md)，见[应用与开户实测](evidence/time-01/README.md)。2026-12-14 负责人接受原技术结论和实际部署环境的人工验证结果，正式关闭（**CLOSED**）。 |
| SQL-BASELINE-01 | 2026-12-13 负责人单项授权，[初判及终判 V3，SB-A01–A20 技术验收 PASS](../../platform-parent/docs/governance/archive/sql-baseline-01.md)。负责人已复核技术成果。原验收按当时的三份 V1，当前五份 V1 按[现行说明](t04-deployment.md)。2026-12-14 负责人确认已按当批 T05 部署清单完成[实际部署](#负责人联合人工验收)，接受原技术结论和部署验证结果，正式关闭（**CLOSED**）。 |
| 标准部署 Checklist | [现行表](../标准部署Checklist.xlsx)保留三页和新装 22 步，研发库升级简化为 U1–U4，摘要 `d5c23ff23a754456eb160e1db303b8dd6d78fa8f33a5058d58c8a141b97db953`。T05 人工部署版取 `a467252:标准部署Checklist.xlsx`（`24f0e50` 修订、`1c11ac8` 更名），[原始技术验收表](evidence/t05/artifacts.sha256)取 `4d495b9:标准部署Checklist.xlsx`。 |
| L3-T05 商品、仓库及资源授权 | 2026-12-13，负责人已确认二次优化设计 T05-D01–D23 并授权开工。第一版建设完成，[初判与终判 V3，T05-A01–A20 技术验收 PASS](evidence/t05/README.md)。2026-12-14 负责人接受原技术验收及原建设范围内的联合人工验收结果，正式关闭（**CLOSED**）。 |
| L3-WP01 仓库资源授权模型及治理规则调整 | 2026-12-14 负责人批准 WP01 及补充要求。按 [FD01–FD03](architecture.md#wp01-仓库授权与成功审计)完成 L3 实施，[V3 技术验收通过](evidence/wp01/README.md)。当批新装与 T05 升级仅使用独立临时库。2026-12-15 负责人正式接受技术和人工验收结果并关闭（**CLOSED**）。 |
| L3-WP01-R01 研发库升级简化 | 2026-12-14 按[四步操作说明](../sql/upgrade/README.md)简化升级，[V2 实库验证通过](evidence/wp01-r01/README.md)。当批未操作实践库。2026-12-15 负责人正式接受并关闭（**CLOSED**）。 |
| L3-WP01 实践库与人工验收 | 2026-12-15，负责人确认已按 R01 路径完成个人实践库升级，并完成 10 项引导式人工业务验收。升级前后 4 份范围、5 条明细数量一致。抽查存量授权、全部查看与局部维护、角色组合、新增与维护分离、指定名单、未来新仓、联动收缩、调岗、清空范围和解除最后角色均符合预期。 |
| L3-WP01-R02 仓库授权业务表达及交互简化 | 2026-12-15，范围说明、新增资格变化、个人角色解除、保存回执、只读与空列表五项 [V2 定向技术验证通过](evidence/wp01-r02/README.md)。负责人正式接受本次整改成果和技术结论并关闭（**CLOSED**）。 |
| WP02 全工程关键日志、异常处理及精确错误提示 | **CLOSED** · 2026-12-15，负责人接受主体建设、[V3 技术验收](evidence/wp02/README.md)及定向修正，确认 GPT 完成主体与增量复核，正式关闭。见[收口核对](#wp02-收口核对)和[应用契约](architecture.md#wp02-错误提示与办理结果)。 |
| WP03 权限配置及必要后台交互优化 | **CLOSED** · 2026-12-16，负责人正式接受主体建设成果、后续交互体验优化成果、[L3 V3 技术验收 PASS 结论](evidence/wp03/README.md)及 GPT 成果复核意见，批准关闭 WP03。见[收口核对](#wp03-收口核对)。 |
| 组织与角色检索 | **CLOSED** · 2026-12-16，负责人完成最终人工复核，O1–O3、R1 及专项内的 SEARCH-R01 一并关闭。见[收口核对](#组织与角色检索收口核对)。 |
| 当前阶段 | [WP01 及 R01、R02](#wp01-收口核对)、WP02、WP03 和[组织与角色检索](roadmap.md#组织与角色检索)均已关闭。不启动 WP01-R03。2026-12-17，负责人确认 WP05 v2.2 定稿、[第一阶段结果](evidence/wp05/stage1/README.md)与第二阶段 L2 User 建设及验证。第三阶段 [L3 授权与升级](evidence/wp05/stage3/README.md)已获确认。第四阶段 [检索与岗位办理](evidence/wp05/stage4/README.md)已获确认。第五阶段 [联合验证与交付复核](evidence/wp05/stage5/README.md)已获认可，WP05 保持开放。性能与授权可靠性修正专项 v1.2 正式定稿，[第一阶段冻结意见](evidence/wp05/reliability-stage1/README.md)和第二阶段 L2 建设与验证均获负责人确认。负责人已确认[第三阶段 L3 可靠写入与大角色](evidence/wp05/reliability-stage3/README.md)。[第四阶段 L3 实办与检索](evidence/wp05/reliability-stage4/README.md)已获负责人确认。负责人已复核[第五阶段首轮联合报告](evidence/wp05/reliability-stage5/README.md)，授权剩余修正、第五阶段补充联合复核、V4 范围技术取证、文档同步及人工验收准备。R10 明确停止与 A22 登记前作废提示已修正并按原时序复测，见[本批工程结论](evidence/wp05/reliability-stage5-supplement/README.md)。待负责人复核。未授权正式验收、关闭、发布、客户切换、[WP04](roadmap.md#后续候选)、L3-T06–T10 或 L2-T15。 |

### 组织与角色检索收口核对

2026-12-16，负责人认可专项评估和任务书后另行授权实施。主要业务体验通过后，负责人提出组织名称和编码之间的显示分隔符导致误匹配。该问题已在专项内修复，负责人完成最终人工复核。原报告中的待复核状态及根目录位置保留为当批记录。

- **联合验收**　[原 V3 结论](evidence/search/README.md) A01–A14 通过。管理树读取后，查找、定位及返回没有新增请求。从首页搜索原第 43 条角色只需一次列表请求。跨页、租户隔离和故障保护使用原技术证据。
- **局部整改**　[SEARCH-R01 V2 复验](evidence/search/r01/README.md)通过。管理页、上级选择和仓库归属分别匹配名称、编码与路径，保留真实中点。复验采用生产构建和隔离 HTTP 样本，未重复执行后端实库验收。
- **收口验证**　初判与终判均为 V1。收口前核对[整改后 31 份文件](evidence/search/r01/changes.sha256)、[原 168 张截图](evidence/search/screenshots.tsv)和[整改 8 张截图](evidence/search/r01/screenshots.tsv)的摘要。两仓仅更新平台状态、本页及研发路线，签核前清单保留原值。未重新构建、发布或部署。
- **本机归档**　工作区 `.local-archive/search/` 保存专项评估、实施任务书及两份原稿的 `原始评审稿.zip`。角色启停筛选、角色包含查询性能和超大组织树服务端检索保留为观察项，未纳入本次整改。

### WP03 收口核对

2026-12-15，负责人批准融合方案、实施任务书及最终补充，含 D07 仓库候选内父子关系披露。2026-12-16，负责人作出上表所列接受与关闭决定。原报告中的“待复核”保留为当批状态。

- **验收与复核**　保留[原 L3 V3 报告](evidence/wp03/README.md)、[A01–A10 验收证据](evidence/wp03/checks.txt)及[截图索引](evidence/wp03/screenshots.tsv)。后续[体验复核](evidence/wp03/README.md#体验复核与前后对比)、[二级目录和分页](evidence/wp03/README.md#二级目录和分页复核)、[人工验收反馈优化](evidence/wp03/README.md#人工验收反馈复核)分别保留各批 V2 定向验证记录。
- **范围决定**　负责人撤销此前拟定的“WP03 管理页面搜索及易用性补充实施”安排。人工体验提出的[组织管理搜索、状态筛选、树形定位及角色管理搜索](roadmap.md#组织与角色检索)统一纳入下一项建设，不作为 WP03 关闭条件，不另立整改任务。
- **收口验证**　初判、终判均为 **V1，一致性核对通过**。L3 `dev` 从 `5ca008d` 到 `6273a2a` 变动的 28 份文件与收口前工作区中的体验优化成果逐项一致。本次仓内仅更新状态与路线，已核对授权、证据摘要、链接及差异。原批次摘要保留签核前版本，未重跑 V3，未将未完成的人工体验步骤记为通过。
- **本机归档**　工作区 `.local-archive/wp03/` 保留设计评估与融合方案，`原始评审稿.zip` 保存调整相对链接前的原件。随仓验收证据仍在 `docs/evidence/wp03/`。

### WP02 收口核对

2026-12-15，按 V1.1、20 章任务书及最终补充交付。负责人接受隔离环境的 **V3 PASS**（T01–T20）与后续 V1 定向修正。原报告的“待复核”及候选标记反映当时状态，最终决定以上表为准。

- **整改与复核**　L3 `9c85cc1` 已包含组织精确输入提示修正。原定向验证为前端 51 项、类型检查与构建、后端 3 项、跨端响应 19 例及错配接口 18 例。负责人确认 GPT 独立执行 11 项回执测试通过，组织创建、编辑与错配保护符合预期。两份增量 ZIP 完整，6 项增量摘要和原包缺少的 9 份文件摘要均匹配。
- **记录与版本**　[原变更摘要](evidence/wp02/changes.sha256)保留原批次。定向核对记录、`定向修正.sha256` 和两份增量 ZIP 归档在工作区 `.local-archive/wp02/WP02-交付/`，清单 SHA-256 为 `2a9f1a81612a3ef23dd3a8e2bff585013b7b35e35d83363844e51cd210a69cea`。接受 `wp02-candidate-1`，Engineering Assets 1.2.0 已在本机生效。本轮仅执行 V1 规范生效和一致性核对，未重跑 V3 或历史专项。
- **本机归档**　`.local-archive/wp02/` 下可查阅 WP02-PRE 专项评估，`原始报告.zip` 保留调整相对链接前的评估和验收报告。隔离候选与当时的工作区脚本分别见 `WP02-交付/` 下的 `WP02-Engineering-Assets-候选.zip` 和 `WP02-定向修正及工作区脚本.zip`。原摘要按当时路径和内容核对，本机归档不随评审包分发。
- **兼容与限制**　107 项公开映射中 77 项 L2 默认 HTTP 状态调整，旧客户须核对状态分支和同名方法，不承诺跨版本 Java 异常对象序列化兼容。换号或撤权继续优先停访，未知结果不得自动重提。原报告的环境与证据范围保持不变。前端主块体积提示不阻塞关闭，未作生产部署或发布验收。

### WP01 收口核对

2026-12-15，按负责人授权完成 **V1 一致性核对**。对照 L3 基线 `82aef27` 和 R02 工作区差异，后端仅按操作类型组织已有授权影响结果，前端调整说明、确认和回执。授权模型、读取范围、风险确认、事务与审计规则、数据库结构和平台公共契约均未改变。

- **制品**　首批误带本地配置的临时包及配置副本已清除。核对 Git 索引、历史和本次执行记录，未发现提交、上传或发布。最终服务包通过 `t03_artifacts.py` 检查，20 份平台依赖、5 份 V1 SQL 匹配，无本地配置，包内 `application.yml` 与基线一致。
- **验收**　收口前逐项核对 [R02 原始摘要](evidence/wp01-r02/artifacts.sha256)，98 项全部一致。签核仅更新 `docs/status.md` 和 `docs/roadmap.md`，这两项摘要保留签核前版本。三轮技术报告保留各批次结论，当前签核以上表为准。未重复工程验证或 10 项人工验收，未将 R02 页面体验另记为人工通过。普通管理员独立操作体验留待后续，不影响本次关闭。

## 联合人工验收与产品专项评估

2026-12-14，负责人在《L3 联合人工验收及产品专项评估阶段收口》中正式确认分别关闭 TIME-01、SQL-BASELINE-01、L3-T04 整体和 L3-T05。上表所引技术验收及自动化证据保留各自的修订、等级与适用范围。以下实际部署及使用结果由负责人确认。本次 V1 只核对文档、证据引用和差异，未重新部署或复跑测试。

### 负责人联合人工验收

- **部署与时间**　负责人按当批 T05 清单完成实际环境部署，验证并接受现行时间规范和实现、初始化脚本及部署流程。当时新装流程先使用五份 L2 V1 和 L3 V001 建表，首次开户后再用 V002 完成初始授权。当批清单作为本阶段部署参考基线，SHA-256 为 `1fa5a6307c316ca64f72d2dcca7b6546c91c264aa879bb3cad53079c4828419e`。模板“是否完成”列留给各次部署使用，实际结果在此登记。
- **L3-T04**　负责人验证了系统管理员登录、用户管理、角色管理及权限分配、菜单与操作权限控制、人事管理员管理权限、IT 运维人员密码重置权限，以及普通账户停用与恢复、系统账户和敏感账户保护、权限动态停用、恢复与撤销。现行敏感授权沿用 R03 范围确认。
- **L3-T05**　负责人验证了组织、商品、仓库管理及组织与仓库的关联约束，核对了仓库资源授权、`SPECIFIED`、`ALL`、`NONE` 三种范围、相同角色不同范围的数据隔离、动作与范围组合控制、范围动态扩大、缩小、撤销与恢复，以及显式 `ALL` 与指定全部现有仓库的区别，并核对了 Audit 业务审计。
- **验收边界**　T05 依据[当时的单范围规则](evidence/t05/README.md)验收。用户的仓库动作共用一份范围，建仓需创建动作、显式 `ALL` 和有效组织。当时读写范围分离及建档职责待决，现由 L3-WP01 更新。以下候选项未因关闭而解决，也不追溯改变原验收结论。

### 产品专项评估候选索引

负责人已接受 [2026-12-14 完整评估报告](evidence/product-review-20261214.md)作为阶段成果和后续决策依据。UX01–UX11 由负责人在实际使用中发现（第五章），UX12–UX18 来自专项评估（第六章）。各项描述、证据、分级、未验证边界和优化建议以原章为准。下列各项为评估时的候选，风险推演不作已发生故障登记，报告分级不构成整改指令。

报告第十章关于库存推进顺序和多个客户重复出现共性后再提平台建设的建议，限于当时的评估背景。当前按[研发路线](roadmap.md)持续评估回流，多客户重复需求可作为复用依据，不设统一的客户数量门槛。

| 编号 | 问题或机会 | 评估性质与边界 |
| --- | --- | --- |
| UX01 | 后端异常日志及故障诊断能力不足 | 部分故障缺少关联日志，业务拒绝另判 |
| UX02 | 前端表单输入校验不完善 | 输入提示有缺口，后端已有校验 |
| UX03 | 后端错误响应及前端业务提示不够精确 | 提示不够具体，共享错误结构另议 |
| UX04 | 角色权限分配页面操作效率较低 | 配置效率问题，批量写入另议 |
| UX05 | 不可委派权限在普通角色分配页面中的展示价值不足 | 展示取舍，保留委派限制 |
| UX06 | 用户管理缺少搜索及筛选能力 | 检索需求，L2 契约待决 |
| UX07 | 用户创建与角色分配的管理职责不够合理 | 交接有断点，职责划分待决 |
| UX08 | 顶部导航缺少明确的当前登录用户标识 | 当前身份展示不足 |
| UX09 | 登录失败及会话失效提示不够友好 | 提示与会话处理分开判断 |
| UX10 | 权限体系缺少清晰的菜单、操作及治理权限分类 | 分类和配置提示不足，依赖规则待决 |
| UX11 | 仓库创建权限与数据资源范围的组合规则不够直观 | 现行组合规则有效，表达不足 |
| UX12 | 创建成功后缺少对象定位及后续操作引导 | 已确认创建后的返回路径，定位困难属边界推演 |
| UX13 | 停用账户恢复时可能重新获得历史权限 | 已确认保留授权关系，误恢复属潜在风险 |
| UX14 | 网络或服务异常可能导致前端失去访问状态 | 已确认前端行为，服务端会话未必注销 |
| UX15 | 仓库授权变更差异及实际影响不够直观 | 已确认授权差异呈现不足 |
| UX16 | 用户列表返回的个人资料可能超出列表展示需要 | 已确认查询范围，客户必要性待核 |
| UX17 | 系统管理员交接及应急恢复机制不足 | 已确认 Web 交接限制，停摆属潜在风险 |
| UX18 | 工程诊断首页及菜单分类不符合业务使用习惯 | 候选体验优化 |

### 产品专项评估待决策事项

下表保留原专项编号及当时的决策问题，来源为[产品专项评估第十一章](evidence/product-review-20261214.md)。其中 D01、D05 涉及当前仓库的部分按 [WP01](architecture.md#wp01-仓库授权与成功审计)办理。未覆盖事项不因本轮工作获准实施。

| 专项编号 | 决策主题 |
| --- | --- |
| 专项 D01 | 同一用户不同仓库动作是否共用资源范围 |
| 专项 D02 | 存在库存余额时的商品及仓库停用规则 |
| 专项 D03 | T06 前置能力及库存操作结果回执 |
| 专项 D04 | 自定义异常处理及故障诊断 |
| 专项 D05 | 仓库建档权限与 ALL 资源范围的关系 |
| 专项 D06 | 角色权限配置及实际授权结果表达 |
| 专项 D07 | 用户检索公共契约及个人资料可见范围 |
| 专项 D08 | 敏感账户保护与及时离职停用 |
| 专项 D09 | 受限角色委派及凭据交接 |
| 专项 D10 | 系统治理连续性及客户交付 |

### 后续授权边界

**原 WP01 授权范围。** 2026-12-14，负责人按 WP01 执行指令及 SQL 补充要求，仅授权实施仓库授权、建档、治理及相应提示、SQL、核对和验证。原专项 UX11、UX15 中与仓库相关的办理问题见[实际案例](administration.md#给同事开通仓库)。人员职责、授权交互其他部分、异常诊断与检索增强等当时留待另行决定。

原评估 P1–P5 和 WP01 的决定不改变已关闭任务，不能据此修改平台契约、启动其他工作包或推进库存开发。后续异常诊断与权限交互的实际处理范围分别见 [WP02](#wp02-收口核对) 和 [WP03](#wp03-收口核对)，现行授权以[授权与复核](#授权与复核)为准。

## 现行新装验证

以下入口仅限独立测试环境。先核对本批 JAR、SQL 交付目录及本地 Docker 可用的 `mysql:8.4.13` 镜像。勿传入实践库或个人配置。

**当前 UX-R3**　按[同版复验步骤](evidence/ux-r3/README.md#复验入口)核对配套 Permission 制品、两条建库路径、存量 WP05R 及完整升级链。当前授权实库入口使用 `wp05_reliability_http.py` 的 `--governance --it-repo`，配套恢复和升级入口需传 `--repository`。人工操作按[八项操作单](evidence/ux-r3/manual.md)执行。

**分项及历史复验**　下列旧包、旧协议和任务专用入口须按相应批次的源码、POM、SQL 与夹具使用。T05 的 `business`、`wp05` 使用当时的写协议。本轮复用的是 `matrix` 新装故障组。

- 用 `python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission --delivery "$DELIVERY"` 核对五项能力的导出和服务包依赖。
- 以 `python3 -Bu ops/verification/wp01_upgrade.py "$DELIVERY" "$T05_JAR" "$WP01_JAR"` 单独复验第一跳。中间包必须匹配 27 项 WP01 基线，不得传 WP05 服务包。
- 以 `python3 -Bu ops/verification/wp05_upgrade.py "$STAGE1" "$STAGE2" "$SERVER21"` 复验两跳连续升级和恢复。准备两阶段封存原件、历史 Git 修订（含 `a4672525`）、同批 JDK 21 服务、Node 22 及已安装的 web Vite。另用 `python3 -Bu ops/verification/t05.py wp05 "$DELIVERY" "$JAR" "$TOOL" --it-repo "$REPO"` 独立验证新装授权和实库 IT。使用 server/target 内的本批服务包、同批独占离线仓库和对应 POM。
- [第四阶段验证入口](evidence/wp05/stage4/README.md#复验入口)分开核对目录 HTTP、页长与故障、五条岗位路径、降权时序、代理诊断和既有页面回归。新页面配旧服务仅用于隔离反例。
- 用 `python3 -Bu ops/verification/t05.py business "$DELIVERY" "$JAR" "$TOOL"` 执行新库开户、授权、实库业务与审计回滚。将 business 换为 matrix 验证新装故障和分权。r03、显式 IT 和 browser 的隔离运行、前置变量与新批次规则见[WP01 执行记录](evidence/wp01/README.md#执行与复验)。
- 原 WP05 及此前配套版本保留原时间业务组。修正第三、四阶段使用 `python3 -B ops/verification/time_01.py "$DELIVERY" "$JAR" "$TOOL" Asia/Shanghai --grant-v1` 验证独立新库、Java 开户、登录、策略、授权确认、登记和终态时间。将时区替换为 `UTC` 在另一新实例复核。八向业务验证另见[第三阶段记录](evidence/wp05/reliability-stage3/README.md)。实办、恢复、目录批读和配套版本见[修正第四阶段](evidence/wp05/reliability-stage4/README.md#复验入口)，继续按唯一管理员和单主库边界准备交付。
- 第五阶段修正候选按[适用性和实测记录](evidence/wp05/reliability-stage5-supplement/verification.md)核对。[原合成岗位练习](evidence/wp05/reliability-stage5-supplement/manual.md)配套原源码。现工作区按[review-04 与 review-03 对照指南](evidence/ux-r3/manual.md)分别启动，独立建库，真实页面经同源代理连接同版服务。人工判断、客户容量和切换授权分别记录。
- 另用 `python3 -B ops/verification/t04_mysql.py start` 建立临时实例，将输出的私有目录记为 `WORK`。运行 `python3 -B ops/verification/t04_mysql.py provision "$WORK" "$DELIVERY"` 后，选用 `python3 -B ops/verification/t04_mysql.py matrix "$WORK" "$JAR"` 验证失败和冲突，或 `python3 -B ops/verification/t04_r02.py "$WORK" "$JAR"` 验证重启、授权、并发与业务流程。两条路径各用自己的全新实例。无论结果如何，结束后用 `python3 -B ops/verification/t04_mysql.py stop "$WORK"` 核对标签并回收该实例。

## 历史 SQL 复核

`docs/evidence/` 及以下各节中的 SQL 路径、执行命令、客户端与摘要均属于对应的历史基线。按当时修订复核，不用作当前部署说明。原报告和验收结论保留，当前新库仅使用[现行入口](t04-deployment.md)。历史 SQL 已移出正式目录，可在本仓用 `git show <修订>:<原路径>` 读取，并与原记录的 SHA-256 对照。例如在本仓执行 `git show 90e0622:sql/time-01/V001__init_system_permissions.sql | shasum -a 256`。

保留原 T03 的 `ops/verification/t03_mysql.py` 中 `read_delivery` 和 T04 的 `ops/verification/t04_http.py`。前者仅校验当时 User、Auth 各 V1/V2 的两模块交付，后者的管理验证限定原 14 项权限。两者须与相应历史制品配套使用。现行五模块、28 项权限走上节入口。

| 历史基线 | 本仓修订 |
| --- | --- |
| T04、R01、R02、R03 | `f83e2a2`、`669ca72`、`6176acd`、`d8ebf35` |
| TIME-01 | `90e0622` |
| SQL-BASELINE-01 及 T05 开工前基线 | `f6b8e6b` |

## T03 环境配置专项验证

2026-12-10，按 Engineering Assets 1.0.0 和两仓规范执行。L3 `dev@9b9ca10` 开工时仅路线已有五项登记，平台 `prod-L2-20261202@21dac19` 干净。负责人为降低本地 JAR 启动成本批准[方案 B](architecture.md#t03-实际认证接入)。初判、终判均为 **V3，C01–C11 PASS**。变更影响 L3 制品和 HTTP 开发例外的默认可用性。原报告的打包说明和 PASS 对应原候选，人工验收依据为负责人确认。

| 检查 | 本次结果 |
| --- | --- |
| C01、C02 | 主配置移除默认 local。独立目录只复制受控 server 文件，加入仅含 `reference.auth.origin=http://127.0.0.1:5173` 的 YAML 夹具。有效 POM 允许 local，两个 JAR 的主配置与源码一致，local 与夹具逐字节一致。 |
| C03 | 本机配置保留在原处，密码外部注入。两个包的应用资源只有上述两份 YAML。10 类无秘密标记文件在资源复制和增量打包中均被排除。核对内嵌依赖、密钥及审批文件，未发现秘密。无 local 文件时也通过独立构建和制品核验。 |
| C04–C06、C08 | 实际 JAR 六次按指定原因退出 1：无活动 Profile 使用 HTTP、qa 缺少 Origin、qa 使用 HTTP、local 非回环监听、非回环 HTTP 来源、来源带路径。qa 未读取包内 local 来源。命令行显式 local 且仅用包内来源时登录、本人查询、退出依次为 200、200、204。环境变量激活 local 的实库认证亦通过。 |
| C07 | 隔离 MySQL 8.4.13 上验证开户分权、并发与回滚，匿名 401、在线身份、刷新轮换及重放撤销、失效、注销、CSRF 与跨源拒绝、权威故障 503 及恢复。临时 qa 使用 HTTPS Origin，Chrome 经回环 TLS 代理访问新构建的 dist，登录、重载、退出通过，刷新 Cookie 符合 Secure、HttpOnly、Strict、host-only 和 `/api/auth`，退出后清除。测试容器、临时凭据与证书已回收。 |
| C09 | macOS、Maven 3.8.3、Boot 3.5.16，JDK 17.0.1 和 21.0.6 分别执行 `clean verify`，各 13 项，失败、错误、跳过均为 0。实库与浏览器使用新 JDK 21 包，另跑 MySqlConnectionIT 1 项通过。 |
| C10、C11 | 核对架构、启动方式、两仓状态与路线及完整 Git 差异。范围限于 L3 主配置、POM、专项夹具及文档和平台两份治理记录。原验收与整改档案保留。 |

**制品溯源。** 隔离 Maven 仓库先排除旧平台目录，按 [R03 摘要](evidence/t03-r03/platform-jars.sha256) 核对 28 个平台制品。两包各 14 个平台依赖与仓库逐字节一致，4 份 SQL 与 Starter 原件相符。JDK 17、21 新 JAR 的 SHA-256 依次为 `afbc07e64103ab01a94754cb3ab9bb69548bf25e2606eeda80c76caed5872e5c`、`25c87555d80d7420735c30bad17503f53da192fc1424a53ad5bb20eb405317b7`。

**复验入口。** 按 [R03 独立验证](evidence/t03-r03/README.md#在同批制品上复验) 准备隔离库和应用副本，将上述夹具置于 `src/main/resources/application-local.yml`，另留源外审核原件。运行 `mvn -B -o -s "$SETTINGS" "-Dmaven.repo.local=$REPO" -f "$SERVER/pom.xml" clean verify help:effective-pom dependency:tree`。给 `t03_artifacts.py` 追加 `--local-fixture "$FIXTURE"`。在同一临时库完成 bootstrap 和 verify 后、stop 前执行 `python3 -B ops/verification/t03_http.py verify-profiles "$INSTANCE" "$SERVER_JAR"`。HTTPS 参照[原浏览器入口](evidence/t03/README.md#9-从源码实际运行)，本次使用临时 qa。首次制品检查的参数注册顺序已修复，实库测试首次未找到 Maven，改用绝对路径后执行成功。

本次未改平台实现、依赖、数据库或前端协议，按影响验证独立消费及实际链路，未复跑平台全量、全浏览器竞态或发布专项。IDEA 配置按入口核对，未操作 IDE。Vite 保留主包体积提示。

## T02 独立工程骨架验收（签核前历史记录）

开工时平台 `prod-L2-20261202` 为 `32787e3c38708e1324220e12c1db625661377998`，L3 `dev` 为 `6f3bad54e44ec07f6ed239ac8a51f47c9cb1822f`。两个工程均已有独立 Git 和 origin，工作树及暂存区干净。保留原分支、远端和评审打包入口。平台变化限于两份跨层治理记录。

应用独立使用 Boot 3.5.16、release 17、MyBatis-Plus 3.5.16。可执行 JAR 以 Zulu 21.0.6、Maven 3.8.3 构建，应用驱动由 Boot 管理为 9.7.0。User 迁移沿用 Flyway Core/MySQL 11.20.3 和 Connector/J 26.10.0，在 MySQL 8.4.13 实测。模板来自 pure-admin-thin 非国际化 main，6.2.0，提交 `f0ff132561ab684bb78379239adf29f9a38ac7f1`。应用固定 Node 22.16.0、pnpm 10.20.0。按上游版本裁剪得到的初始锁命中已公开的生产依赖告警。本期保留模板与工具主线，对命中项作定向调整，其中 Axios 为 1.22.0、Vue 为 3.5.47、Vite 为 7.3.8。实际完整版本按本工程锁文件解析。

| 编号 | 结果 | 本轮实际证据 |
| --- | --- | --- |
| B01 T01 关闭 | PASS | 负责人接受 V1 PASS 并批准关闭。核对 L3 本页、路线与平台 `docs/governance/{status,l2-roadmap}.md`。原 A01–A09、延期及阶段门禁保留。 |
| B02 独立 Git | PASS | `git rev-parse --show-toplevel` 分别指向两个工程，前端没有嵌套仓库。使用 `git check-ignore --no-index` 对照打包脚本，19 种本地输入排除、8 种源码/锁/许可/示例保留。 |
| B03 独立 Maven | PASS | 官方 Boot 父 POM，导入平台 BOM。把客户 POM 与 src 单独复制到无平台源码的目录，JDK 17、21 各完成离线 `clean verify`。见[独立构建](evidence/t02/server-verification.txt)。 |
| B04 制品来源 | PASS | 从开工时干净 HEAD 导出平台源码；在无 `com/platform` 的仓库安装本轮快照，核对 41 份 POM、28 个 JAR，包内 9 个平台 JAR 再按字节比对。[安装记录](evidence/t02/platform-install.txt) · [SHA-256](evidence/t02/platform-artifacts.sha256) |
| B05 后端运行 | PASS | 空目录真实启动 Boot JAR，两次 GET 为 200，POST 为 405。平台封装与追踪头匹配；运行账号通过 MyBatis 工厂和测试 Mapper 连接 MySQL 并执行 SELECT 1。[运行与测试](evidence/t02/server-verification.txt) |
| B06 依赖边界 | PASS | 应用运行树及 JAR 内含 Web、Jackson、Log、MyBatis；无 L2 Starter、Security、Redis、Flyway、测试 Mapper。迁移进程单独解析一个平台 User JAR，无身份 SPI。[依赖树](evidence/t02/server-dependency-tree.txt) · [包内摘要](evidence/t02/server-build.txt) |
| B07 模板 | PASS | [上游与裁剪依据](evidence/t02/web-baseline.md)记录源码提交、版本、工具链和实际复用的布局、标签页、响应式菜单及主题。随包保留[上游许可证](../web/public/LICENSE-pure-admin.txt)及[第三方声明](../web/public/THIRD-PARTY-NOTICES.txt)。 |
| B08 前端构建 | PASS | 最终锁在新目录冻结安装成功。两套类型检查、5 项响应契约测试和 Vite 构建通过；两次构建 15 个产物摘要一致。[构建记录](evidence/t02/web-build.txt) · [依赖安全公告复核](evidence/t02/web-audit.json) |
| B09 数据库迁移 | PASS | User 首次执行 2、重跑 0，共库显式 baseline 0 后仍执行 V1/V2，客户记录保留。独立 L3 测试历史通过。同名表/视图/历史/约束、错误校验和、未审核单 V1、失败历史均拒绝。[实库结果与命令](evidence/t02/db-migration.md) |
| B10 开发边界 | PASS | 指南两段 SQL 在新库逐字执行，随机生成两份凭据，运行账号仅有 User 历史表 SELECT。实库六项越权请求获 MySQL 1142。两个开发服务监听回环地址，应用不接收迁移凭据。 |
| B11 浏览器联通 | PASS | 真实 Chrome 经 Vite 调用实际 JAR。观察加载态，核对 200 的业务数据和追踪头；停止 JAR 后返回 500、旧 UP 消失；重启后同页重试得到新的 200 和 traceId。[网络记录](evidence/t02/browser-network.json) · [成功截图](evidence/screenshots.md#t02) · [失败截图](evidence/screenshots.md#t02) |
| B12 可复现交付 | PASS | [负责人指南](getting-started.md)覆盖从建库到断点和停机。已在真实 JAR 上用 JDK 调试器断在 `SystemStatusController.status()` 第 18 行，恢复后返回 HTTP 200、业务码 0。 |

B01–B12 已全部通过。改动限于独立应用及其部署作业，平台公共契约、数据库脚本和生产源码均无变更，最终维持 V2。负责人尚待复核和决定是否关闭 T02。当前两个仓库均存在未提交的本轮修改，暂存区为空，未提交、推送、合并或发布。[两个工程的完整文件清单](evidence/t02/git-files.txt)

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

## 跨层事项

平台负责 L0–L2 契约、制品与阶段门禁。L2-T15 已有 L3 菜单与仓库范围实践可供评估，是否建设待负责人决定。T16 待批准交付范围再做阶段验收。T17/T18 暂缓。T19 跟踪独立参考应用与模板，T20 保留正式候选与发布验收。T15–T20 均未得到本轮开工授权。L0/L1-T09 的 CONDITIONAL PASS 与延期、AR02 的管理性收口及原整体 CONDITIONAL PASS 依平台历史记录保留。L3 里程碑不得替代平台 V4 或发布证据。
