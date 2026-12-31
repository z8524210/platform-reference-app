# L3 当前状态

本页维护 L3 的任务状态、授权、复核及关闭结论。[研发路线](roadmap.md)维护依赖与退出条件，[架构设计](architecture.md)维护设计决策。L0–L2 状态及必要跨层决策查阅所消费版本的 `platform-parent/docs/governance/status.md` 和对应交付资料。

## 现行制品基线

**SQL02 · 2026-12-29，负责人已批准收口。** 同坐标新 Starter 改用[模块双路径](../../global-specification/engineering/sql-management.md)。[本批验证](../../platform-parent/docs/governance/archive/sql02/README.md)覆盖五模块新装、存量按清单升级、裁剪后再引入和隔离客户增装。配套工具新装选择 `--mode install`，保存[客户上次成功清单](getting-started.md#客户这次要执行什么)。旧 V1 资源名限原批次。GAP-L2-INSTALL 维持关闭。当次未启动应用字典或库存实施。

以 [server/pom.xml](../server/pom.xml)、[开户工具 POM](../bootstrap-tool/pom.xml)、[前端声明](../web/package.json)和[导出配置](../sql/export.properties)核对实际装配。服务使用独立 Spring Boot 3.5.16 父 POM、Java 17 编译基线、`com.platform:platform-bom:0.2.0-SNAPSHOT`，接入 User、Auth、Permission、Organization 和 Audit。部署入口为[接入指南](getting-started.md)、[新装说明](t04-deployment.md)及 [T05／WP01 升级指南](../sql/upgrade/README.md)。

**SD01、SPEC01 · 2026-12-29，负责人已批准两项收口。** 沿用[第一批](../../platform-parent/docs/governance/archive/sd01/README.md)的公共字段。[本次整改](../../platform-parent/docs/governance/archive/sd01/rectify/README.md#负责人收口决定)统一普通业务过滤和存量升级。跨模块继续按 ID 和公开接口关联，按[规范索引](../../global-specification/README.md)选读适用规则。同批复核取消普通标记取值 CHECK。已执行中间稿的研发库按[实际结构](../sql/upgrade/README.md#sd01-统一删除字段)核对。五模块中的 User、Organization 为 V2，其余三项为 V0。商品和仓库保留启停，无新增删除入口或运行写权。未装配 Settings、File。

**版本分流**　以下为当前五模块参考应用。客户按[实际起点选 SQL](getting-started.md#客户这次要执行什么)。[标准部署 Checklist](../标准部署Checklist.xlsx)共三页。新装按 1–22 步，已有库按[逐跳指南](../sql/upgrade/README.md)选择入口。不得重跑新装或跳过相应备份。

| 实际起点 | 起始步骤与边界 |
| --- | --- |
| T05 或 WP01 | U1 起。T05 转 WP01 前先备份，至 WP01 后在 U2 单独保留恢复点，再至原 WP05。 |
| 原 WP05 | U5–U6 按 [WP05R](../sql/upgrade/WP05R.md)停写、排空、备份、增建 24 列登记表和列权。 |
| UX-R3 后的 V0 或首批 SD01 的 V1 | [SD01 升级表](../sql/upgrade/README.md#sd01-统一删除字段)。按模块成功清单分别提取增量，L3 按自身起点补相应脚本。 |
| 标准 WP05R 或 UX-R2 | U7 按 [UX-R3](../sql/upgrade/UXR3.md)另备份、预检并补四列和列权。已有 28 列或非标准结构不得重复套用增量。 |

**F019 S4 专项工程交付**　应用 `22901d7d869f`、平台 `9cad5b044b1f` 分别加本批差异。S06 服务实际消费[平台 C01](../../platform-parent/docs/governance/archive/f019-s4/README.md)，Permission 与 Organization 的 API、Starter 成套更新，继续使用 User 目录摘要。开户工具未使用 L2。双 JDK 构建与错包检查已执行。W22 和 S06 的[日常、待核及跨千笔三类本机入口](evidence/f019-s4/practice.md)启动及退出已核。[组合复核](evidence/f019-s4/README.md)已完成，已于 12 月 21 日获负责人接受。保留 HR 越界空页耗时增加等[实测限制](evidence/f019-s4/performance.md)。未纳入 WP05 正式候选，未追加正式阶段验收。负责人于 12 月 20 日 17:11 更新 D2。S05 及后续批次按本人全部留存的有权匹配结果显示真实总数和总页数，每种查询只开放前 50 页。前次 S04／W16 的千笔取界结果不再代表现行口径。同日 19:10 按负责人决定，个人办理万笔及以上查阅不判性能达标，保留正确性、授权、收权及恢复，独立的万户用户目录等门禁不变。标准单主库、单同步实例、原留存和恢复边界不变。未授权客户切换。

**上一独立研发版 ROLE-02**　应用 `ad2a8527c403`、平台 `5fc91ea306ce` 各加本轮差异。采用 [w03 页面、R03 服务与配套工具](evidence/role02/manual.sha256)。同坐标必须选用含批读的 User API、Starter 和[同批依赖](evidence/role02/jvm/summary.tsv)。沿用 UX-R3 的 28 列登记表、列权和交付 SQL，无新增迁移、授权码或配置。原服务与 a05 分开封存。未授权现场升级或切换。

**原人工复核版 review-04**　2026-12-19，应用 `e26d9f1` 加[本轮差异](evidence/ux-r3/changes.sha256)，平台 `fb701c8` 加[配套差异](evidence/ux-r3/jvm/provider.sha256)。坐标未变，Permission API、Starter、应用服务、原登记表加四列及其列权、新页面须按[同批输入](evidence/ux-r3/README.md)使用。保留 review-03 和全部历史批次的配套原件。两版本仅在各自的隔离环境中对照，沿用单企业、单管理员、单同步实例和单权威主库边界。

**如何追溯**　SNAPSHOT 坐标相同不代表内容相同。先核对上方当前增量。原版以[UX-R3 清单摘要](evidence/ux-r3/changes.sha256)、依赖树和实包摘要核对。旧清单 U1–U4 只对应[当时版本](archive/verification-history.md#原-wp01-部署清单)。[历次制品对照](archive/verification-history.md#批次对照)保留 T05、WP01、WP03、检索和 WP05 两个基准。

## 授权与复核

### 库存建设安排

**2026-12-31，按负责人授权完成第 1 步，待负责人复核。** [评审决定 A–G](../库存专项需求/技术设计/inventory-detail.md#已确认的业务规则)已登记。原详设仅局部纠正，仍是评审稿。[业务及交互材料](../库存专项需求/README.md)本轮未改，差异见[后续修订位置](../库存专项需求/技术设计/inventory-detail.md#后续修订位置)。仅核文档和待办，无新增工程实证。L3-T06 保持开放。按[后续顺序](roadmap.md#库存建设顺序)逐项另批，尚未启动规范治理、平台优化、库存材料修订、方案统一整改、定稿、实施或验收。File 云适配也未启动。

**2026-12-30，负责人认可 WP04 字典建设计划取消及库存技术方案调整结果，正式批准本专项收口。** [WP04 保持已取消](#wp04-已取消)。T06 采用 L3 业务枚举，后续以[修订后的需求、原型和总体设计](../库存专项需求/README.md)为依据。收口复用[本次修订的原型证据](evidence/inventory-baseline/README.md#2026-12-30-调整原因核对)，未进行库存工程验收。

2026-12-30，另获授权形成 [L3-T06 库存台账详细技术设计评审稿](../库存专项需求/技术设计/inventory-detail.md)，完成[当时的业务推演和反向复核](../库存专项需求/技术设计/inventory-review.md#详细设计反向复核)。当时的岗位、样单及其他前置候选按 12 月 31 日决定更新。原制品、原型和算例的证据范围不变。

2026-12-27，按负责人确认范围形成[库存需求与原型定稿基线](evidence/inventory-baseline/README.md)。[PRD v0.2](../库存专项需求/PRD-库存台账.md) 与评审稿明确查单和续办的岗位边界。保留企业现场假设和延期事项。该次授权止于定稿。

2026-12-27，负责人确认库存待办复核结论。D02（停用条件）、L3-T06-04（凭据留存与补传评估）、L3-T06-05（分批收货与补送）、L3-T06-06（分批领料与交付）按需求或评估范围记为已完成，保留原编号。后三项纳入 L3-NEXT 下的 L3-T06。此次定稿不另计一项，不改变技术设计、工程实施和正式验收的授权状态。

2026-12-27，另获授权完成 [L3-T06 库存台账总体技术设计与依赖评估](../库存专项需求/技术设计/inventory-design.md)正式评审稿并提交负责人评审。核对定稿基线、现行源码、配置和既有制品证据，完成[岗位与数量推演](../库存专项需求/技术设计/inventory-review.md)。同日按负责人决定取消库存独立回执机制。依据本机 TD 1.2.2 修订 TD-20261227-07 [复核简化方案](../库存专项需求/技术设计/inventory-review.md#反向核对与二次复核)，合并仓品计序和批复控制，调整交班、查回及并发判定。该次为 V1 文档静态复核，未作库存工程实测。L3-T06-01 的实际负载、L3-T06-02 的并发与原单查回、L3-T06-03 的绑定与审计仍待工程取证。

**2026-12-28，负责人确认 L3-T06 总体技术设计与依赖评估阶段收口。** 已评审主稿和三份附录，认可单企业、单同步实例、同一权威主库下的模块化单体方向，保留 D02 和简化后的 D03。当时确认原字典方案的库存侧输入齐备，同意 [A–G](../库存专项需求/技术设计/inventory-dependencies.md#负责人决策) 的分工和决策节点，各具体方案当时待定。候选实现留待详细设计。复用前述推演、复核与适用证据，本次仅核对文档、引用和待办差异。

12 月 28 日的收口不增加统计项，未授权平台建设、授权规则调整、优化专项或库存实施。后续依赖按[负责人决策](../库存专项需求/技术设计/inventory-dependencies.md#负责人决策)跟踪。

### WP04 已取消

2026-12-30，负责人正式取消 L3 数据字典建设。参考应用没有明确的运行期自主维护需求。取消管理页、菜单、权限、接口、初始化、Settings 装配计划和 T07 字典联验，撤销库存详细设计前置条件。设计已[归档](archive/wp04/README.md)，未实施、未验收，不计完成。原 D1–D3 不再待决。其他业务参数有实际需求再评估，不纳入现行交付。

**历史范围。** 12 月 27 日曾决定将 T07 基础字典管理提前，28 日形成独立设计与评审修订，29 日确定删除和快照规则，30 日按 SD01、SPEC01、SQL02 修订设计并试走静态原型，随后取消。既有平台参数、字典及字典项删除能力、SQL 交付成果和各自收口结论均保留。客户可按[总纲](../../platform-parent/docs/governance/project-charter.md#七技术选型与最小必要建设)自主选装。

### SQL 安装与升级交付

2026-12-28　负责人认可 SQL 管理、安装及升级交付简化专项结果，**正式关闭 GAP-L2-INSTALL**。按客户上次交付和实际库选择模块完整原件与本次增量。[专项证据](evidence/sql-delivery/README.md)覆盖五模块新装、旧库加 Settings 和 File、恢复、分段升级与授权保护。平台八份 V1 仅改说明，摘要和随包制品须按批核对。未改变参考应用 POM、五模块运行基线或历史候选。File 实际装配和私有存储仍随 T06 复核。

### L3-VERIFY-02 脚本治理

2026-12-21，承接已关闭的 L3-VERIFY-01。负责人批准脚本治理 P0、P1，P2 暂缓。[入口分流](warehouse-verification.md#入口用途和调用线索)与推荐增强已完成 V2 定向验证，**待负责人复核**。见[实测与边界](evidence/l3-verify-01/recommend.md)。未改封存清单、业务断言、执行或对账规则，未移动或删除脚本。下方集中收口仅覆盖原批次。

### 20261221-集中收口

2026-12-21，负责人认可集中复核结论，正式接受并批准关闭下列成果（CLOSED）。以下以原批次证据为限，历史授权与交付时的待复核表述由本决定更新。

- **WP05-F019**　接受 A、B、C 至 [S4 组合交付](evidence/f019-s4/README.md)（V3，平台 C01、服务 S06、页面 W22），含 ROLE-02、L2 User 配套、F026-01 及 C04／C05 接线修正。COST-02／04／06／08 按评估结论关闭。因隔离状态偏差保留驱动默认配置，因返回范围扩大保留仓库按钮分查，角色与动作分读，保留各必要时点核权。外部客户仍须核对实际接线。
- **查询边界**　沿用单企业、单同步实例、单权威主库与隔离验证条件。全部有权匹配记录准确计数，每页 20 条，最多开放 50 页。同日同动作超过千笔仍可能无法翻遍。保留 [HR 越界空页变慢及原合计超预算记录](evidence/f019-s4/performance.md)，按已批准口径分列续页与取界成本。个人万笔以上（含万笔）纯查阅不作性能达标判断，正确性、授权、紧急收权、恢复和万户目录门禁不变。
- **前端四项**　[合并整改 V2](evidence/f019-f020/README.md) 经 12 月 21 日人工验收通过并关闭 F019-03、F019-04、F020-01、F020-02。W22 为整改前对照。
- **L3-VERIFY-01 已交付范围（V2）**　关闭首期 S0-01、S1-01～04（WH-01～04），v0.5 的 S2-01（A22 三例）、S3-01／02，验证复用增量及 [P0 对账与多清单比对](evidence/l3-verify-01/p0.md)。P0 程序清单 98 项（摘要前缀 `ca4d3b0c9263`）。沿用原 37 项及受影响 26 项测试记录，末批仅 WH-02 实库复验，其余九例未重跑。保留 WP05 九次历史失败。结论限本机指定输入与批次，工具不自动批准复用或替代门禁，未作完整 V4 或成本节省承诺。

F019-05、F019-READ、F019-EXPORT、L2-INTEGRATION、UX-R2 遗留、验证 P1 与未实施工作包均保留原状态。WP05 已关闭，性能验证继续暂缓。本次不追加正式候选、阶段验收、客户切换、发布或后续开工授权。

### 原批次授权与证据

**2026-12-21 · L3-VERIFY-01 P0 增量已关闭**　已增强历史异常统计、批量范围与执行对账、多清单和候选比对。见[操作指南](warehouse-verification.md#按需核对证据)及[本轮证据与限制](evidence/l3-verify-01/p0.md)。仅实施验证工具增量，未启动 P1，保留 WP05 已关闭结论。

**2026-12-21 · L3-VERIFY-01 验证复用增量已关闭**　L3 本仓加入[按改动发现和维护测试](warehouse-verification.md#从改动找到测试)、独立单库选跑和批末对账，复用原 WP05 三项专项。见[本机隔离验证与成本对照](evidence/l3-verify-01/reuse.md)。本轮仅调整验证工具和操作入口，保留正式门禁。未执行完整 V4，未改变平台、共享 Skill、工程规范或 WP05 决策状态。

**2026-12-21 · L3-VERIFY-01 v0.5 后续三包已关闭**　按授权实施 S2-01、S3-01、S3-02。本机隔离验证 A22 三例，完成独立会话换样本、跨候选证据核对、退出采集、中断回收与运行 Git 零差异检查。见[操作索引](warehouse-verification.md)和[脱敏证据及分段复盘](evidence/l3-verify-01/v0.5.md)。只读工具限明确输入，未执行完整 V4，未启动 R10。WP05 正式验收及任务关闭另决。

**2026-12-21 · L3-VERIFY-01 首期已关闭**　按负责人批准的 v0.3 实施 S0＋S1 五个工作包。仓库授权四例在本机隔离环境通过，完成中断恢复演练与同机独立会话换样本复现。见[场景索引与使用说明](warehouse-verification.md)和[首期证据及成本复盘](evidence/l3-verify-01/README.md)。首期交付时仅涉及本仓 S0、S1。

**2026-12-21 · 四项前端整改人工验收通过**　负责人授权合并实施 F019-03、F019-04、F020-01、F020-02，按 V2 核对两个弹窗。沿用 S06 服务，W22 留作整改前对照。现行操作见[办理查询](administration.md#从页面找回和处理)与[仓库授权](administration.md#给同事开通仓库)，[本轮工程记录](evidence/f019-f020/README.md)列出原图、实测结果与复核步骤。四项按原范围已完成。手动滚动时筛选栏移出视口另记 [F019-05](ux-feedback.md)，仅登记。WP05 正式验收及发布另决。

**2026-12-20 · F019 后续建设**　负责人批准 E1～E5、查询预算和条件式建设原则，授权自主研发至 S4 专项工程交付。A＋B＋C、ROLE-02、F01／F02／F03、F026-01、权威接线修正和符合条件的共性能力按[专项路线](roadmap.md#后续候选)同批核验。F020、导出、正式候选、正式验收、最终接受、任务关闭及发布另决。

**历史授权 · WP05-F019 第一批**　负责人授权第一批 S0a 业务与实测基线、S0b 平台权威资格接线调查、S1a 快速分页体验。C 仅评估规划，B 保留，F019-01 继续开放。沿用完整在线续查和原恢复规则。第一批不改平台、后端或 F020。后续增量依下述单独授权。是否纳入 WP05 正式候选、验收、关闭、发布分别决定。

**第一批工程交付，已随专项关闭。** [A 版 a05 与操作对比](evidence/wp05-f019-a/README.md)已完成 V2 范围验证，配套 review-04 原服务，本机独立取证。新增末页与数量提示、返回首页和有效位置回访。保留 [S0a 成本基线](evidence/wp05-f019-a/s0a/README.md)和 [S0b 客户接线对照](evidence/wp05-f019-a/s0b/README.md)。后者确认两个客户示例的权威读取存在契约差异，依赖这些接线的交付先处理。当前 L3 实际工厂对照未出现相同差异。当时 S1b、S1c 与后续阶段尚未启动。

**2026-12-20 · ROLE-02 与 L2 User**　负责人单独授权八种现有办理的对象辨认、最小目录摘要批读、L3 接入及两仓验证。已完成[独立研制与 V3 工程复核](evidence/role02/README.md)，仅对已授权的可见页按需取当前员工资料，F025 登记快照、原办理和恢复边界不变。保留 a05、原版及增量版的隔离体验入口。[负责人体验](evidence/role02/manual-results.md) 01～10 已完成，整体认可，F01／F02 及 F03 建议并入后续专项。该意见仅针对体验，未授权候选纳入、正式验收、任务关闭、发布或客户切换。

**review-04 本轮人工核验已收尾 · 2026-12-19**　按[八项操作单](evidence/ux-r3/manual.md)汇总，F019、F021、F023～F027 共 7 项主要场景符合预期。F026 停止申请后回执为「本次未执行」，`desk-check` 的 `user:directory:read` 仍未配置。F027 用账户 ID `9007199254740993` 精确查到 `night_043`。独占练习环境已结束，主库登记 21 条、终态 21 条、未决 0 条。

**review-04 当时的 F020 核验范围。** 已确认未修改时「核对」不可用，有变更时可预览，重读不会覆盖草稿，取消后原授权不变。原项 F020 已由负责人确认通过。范围切换和恢复原授权按上方两个子项独立复核。该批新增[2 项近期整改和 7 项未来待办](evidence/ux-r3/manual-results.md)。当时 WP05 保持开放，未进行正式验收或关闭，未授权客户切换或发布。

**UX-R3 工程验证**　[8 项整改与配套回流](ux-r3-plan.md)已完成，两仓 V3 工程验证通过。保留 review-03。见[交付报告](evidence/ux-r3/README.md)、[实测成本及适用边界](evidence/ux-r3/performance.md)与[异常复验](evidence/ux-r3/verification.md#修正和复验记录)。

**上轮保留事项**　review-03 的 [22 项操作](evidence/ux-r2/manual-results.md)仍有部分数据前提未覆盖，UX-R2 未正式验收或关闭。review-02 和 review-03 的范围见[授权记录](archive/feedback-history.md#review-02-与-review-03-的授权和复验)。

**后续决策**　2026-12-18 的三项决定中，[F025](ux-feedback.md#授权办理历史信息)已在 review-04 留存角色及权限的当时名称和编码。F011-B 和 F022 尚未实施。后续项、依赖与范围分别见[反馈记录](ux-feedback.md)和[研发路线](roadmap.md#跨阶段体验待办)。

## WP05 实施与复核

**2026-12-21 · WP05 已正式关闭（CLOSED）**　负责人认可[专项收口一致性复核结果](evidence/wp05/closeout/README.md)，批准关闭 WP05。WP05-ACCEPT 已完成，里程碑 7/7。按 EV03 对照原条款、两仓输入及后续整改记录，未发现本次范围内的阻塞项。性能验证暂缓，未单独执行 V4。非阻塞待办独立保留。两份主任务书归档于工作区 `.local-archive/wp05/`。

2026-12-17，负责人确认用户检索 v2.2、性能与授权可靠性修正 v1.2 定稿。两项按各自证据复核。

| 阶段 | 用户检索 WP05 · 前五阶段已认可 | 可靠性修正 WP05R · 含第五阶段补充工程成果已认可 |
| --- | --- | --- |
| 一 | [现状核对](evidence/wp05/stage1/README.md) | [冻结意见和旧基准](evidence/wp05/reliability-stage1/README.md) |
| 二 | [L2 User 目录](../../platform-parent/docs/governance/archive/wp05-user-stage2/README.md) | [L2 关系与资格批读](../../platform-parent/docs/governance/archive/wp05-reliability-stage2/README.md) |
| 三 | [L3 授权与升级](evidence/wp05/stage3/README.md) | [可靠写入与大角色](evidence/wp05/reliability-stage3/README.md) |
| 四 | [检索与岗位办理](evidence/wp05/stage4/README.md) | [实办与检索](evidence/wp05/reliability-stage4/README.md) |
| 五 | [联合验证与交付复核](evidence/wp05/stage5/README.md) | [首轮已复核](evidence/wp05/reliability-stage5/README.md)。2026-12-20 负责人认可[第五阶段补充联合复核](evidence/wp05/reliability-stage5-supplement/README.md)的工程成果及其适用限制，限原批次和原边界 |

当批授权覆盖剩余修正、第五阶段补充联合复核、V4 范围技术取证、文档同步及人工验收准备。R10 明确停止与 A22 登记前作废提示已修正并按原时序复测。[当时授权原文](archive/delivery-history.md#wp05-两批工程复核)。认可限原批次成果，当时 WP05 保持开放。

2026-12-18，负责人确认 [05-1～05-18 岗位核验](ux-feedback.md#wp05-岗位核验追加待办)通过。后续 review-04 的人工结果见[本轮核验](#授权与复核)。

- **授权边界**　此次关闭限 WP05 专项。正式阶段退出、其他专项签核、客户切换与发布均须另行决定。
- **其他项目**　当次未启动 WP01-R03，未授权 WP04、L3-T06–T10 或 L2-T15。

## 已签核任务与历史依据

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
| SQL-BASELINE-01 | 2026-12-13 负责人单项授权，[初判及终判 V3，SB-A01–A20 技术验收 PASS](../../platform-parent/docs/governance/archive/sql-baseline-01.md)。负责人已复核技术成果。原验收按当时的三份 V1，当前五份平台最终版按[现行说明](t04-deployment.md)。2026-12-14 负责人确认已按当批 T05 部署清单完成[实际部署](#负责人联合人工验收)，接受原技术结论和部署验证结果，正式关闭（**CLOSED**）。 |
| L3-T05 商品、仓库及资源授权 | 2026-12-13，负责人已确认二次优化设计 T05-D01–D23 并授权开工。第一版建设完成，[初判与终判 V3，T05-A01–A20 技术验收 PASS](evidence/t05/README.md)。2026-12-14 负责人接受原技术验收及原建设范围内的联合人工验收结果，正式关闭（**CLOSED**）。 |
| L3-WP01 仓库资源授权模型及治理规则调整 | 2026-12-14 负责人批准 WP01 及补充要求。按 [FD01–FD03](architecture.md#wp01-仓库授权与成功审计)完成 L3 实施，[V3 技术验收通过](evidence/wp01/README.md)。当批新装与 T05 升级仅使用独立临时库。2026-12-15 负责人正式接受技术和人工验收结果并关闭（**CLOSED**）。 |
| L3-WP01-R01 研发库升级简化 | 2026-12-14 按[四步操作说明](../sql/upgrade/README.md)简化升级，[V2 实库验证通过](evidence/wp01-r01/README.md)。当批未操作实践库。2026-12-15 负责人正式接受并关闭（**CLOSED**）。 |
| L3-WP01 实践库与人工验收 | 2026-12-15，负责人确认已按 R01 路径完成个人实践库升级，并完成 10 项引导式人工业务验收。升级前后 4 份范围、5 条明细数量一致。抽查存量授权、全部查看与局部维护、角色组合、新增与维护分离、指定名单、未来新仓、联动收缩、调岗、清空范围和解除最后角色均符合预期。 |
| L3-WP01-R02 仓库授权业务表达及交互简化 | 2026-12-15，范围说明、新增资格变化、个人角色解除、保存回执、只读与空列表五项 [V2 定向技术验证通过](evidence/wp01-r02/README.md)。负责人正式接受本次整改成果和技术结论并关闭（**CLOSED**）。 |
| WP02 全工程关键日志、异常处理及精确错误提示 | **CLOSED** · 2026-12-15，负责人接受主体建设、[V3 技术验收](evidence/wp02/README.md)及定向修正，确认 GPT 完成主体与增量复核，正式关闭。见[收口核对](#wp02-收口核对)和[应用契约](architecture.md#wp02-错误提示与办理结果)。 |
| WP03 权限配置及必要后台交互优化 | **CLOSED** · 2026-12-16，负责人正式接受主体建设成果、后续交互体验优化成果、[L3 V3 技术验收 PASS 结论](evidence/wp03/README.md)及 GPT 成果复核意见，批准关闭 WP03。见[收口核对](#wp03-收口核对)。 |
| WP05 用户检索与岗位办理 | **CLOSED** · 2026-12-21，负责人接受[专项收口复核结果](#wp05-实施与复核)，正式关闭。非阻塞待办独立保留。 |
| 组织与角色检索 | **CLOSED** · 2026-12-16，负责人完成最终人工复核，O1–O3、R1 及专项内的 SEARCH-R01 一并关闭。见[收口核对](#组织与角色检索收口核对)。 |

### 组织与角色检索收口核对

[组织定位、角色分页与 SEARCH-R01](archive/delivery-history.md#组织与角色检索收口核对)保留 O1–O3、R1 的证据和限制。查询权限与仓库候选权限分开。

### WP03 收口核对

[角色权限、跨模块核对与组织选择](archive/delivery-history.md#wp03-收口核对)保留定向优化和人工复核结果。当前操作查[核对角色权限](administration.md#核对角色权限)。

### WP02 收口核对

[诊断、精确提示与复核](archive/delivery-history.md#wp02-收口核对)记录原交付和增量复核。现行接口见[错误提示与办理结果](architecture.md#wp02-错误提示与办理结果)。

### WP01 收口核对

[双范围、研发库升级及交互整改](archive/delivery-history.md#wp01-收口核对)保留 WP01、R01 和 R02 的签核。按[当前仓库授权规则](architecture.md#wp01-仓库授权与成功审计)核对授权与成功审计。

## 联合人工验收与产品专项评估

[原范围和退出结论](archive/delivery-history.md#联合人工验收与产品专项评估)只覆盖当批部署和业务。原评估中的推演风险和建议不等于已发生的故障或开工决定。

### 负责人联合人工验收

2026-12-14，负责人接受当批 T04、T05、SQL-BASELINE-01 和 TIME-01 相关结果。详见[实际操作及签核范围](archive/delivery-history.md#负责人联合人工验收)。

### 产品专项评估候选索引

[UX01–UX18 原始编号](archive/delivery-history.md#产品专项评估候选索引)与[评估报告](evidence/product-review-20261214.md)保留原建议。后续按问题查[反馈和复验](ux-feedback.md#人工验收反馈)。

| 核对主题 | 当前依据 |
| --- | --- |
| 日志、校验、会话和恢复 | [WP02](#wp02-收口核对)和[后续操作复核](ux-feedback.md#本轮整改记录) |
| 权限分类、组织选择、授予影响 | [WP01](#wp01-收口核对)、[WP03](#wp03-收口核对)和[办理查证](administration.md#授权办理与查证) |
| 检索与个人资料 | [WP05](#wp05-实施与复核)和[岗位读取边界](ux-r2-directory-order.md#现行决策) |
| 交接、应急和综合权限 | [跨阶段安排](roadmap.md#跨阶段体验待办) |

### 产品专项评估待决策事项

[原始 D01–D10 及当时授权](archive/delivery-history.md#产品专项评估待决策事项)按主题追溯。下表只指明承接范围，不扩大原审批。

| 编号 | 承接与剩余边界 |
| --- | --- |
| D01、D05 | WP01 已覆盖仓库建档和双范围。其他资源另议。 |
| D02 | 停用规则已确认。结存和未完成业务清零后才可按授权停用，历史按权限可查。退料或更正前须恢复办理条件并重新核权。[并发停用](../库存专项需求/技术设计/inventory-data.md#两个容易漏掉的写入点)已列入详设评审稿，待按授权实证。 |
| D03 | 负责人已决定取消库存独立回执机制，采用[单次业务提交、事务内幂等及原单查回](../库存专项需求/技术设计/inventory-operations.md#d03-单次提交与原单查回)。出库扣账、本人签收后再交货。结果未明先核实，不重复办。沿真实业务交班，权限治理 `grant-v1` 不变。[防重及查回细节](../库存专项需求/技术设计/inventory-actions.md#幂等与中断)待评审。按动作重评，标准版可用模拟交接样例。验收语义未改，工程验证尚缺，未关闭。 |
| D04 | 已有 WP02 诊断与提示证据，公共错误契约仍按所属工程决策。 |
| D06、D07 | 结合 WP03 与 WP05 的授权结果、目录及资料可见范围核对。综合权限评估留至 T07。 |
| D08、D09、D10 | 现行保护及委派见[架构设计](architecture.md)。岗位交接和应急恢复仍按 T07、T08 的决策点处理。 |

## T03 环境配置专项验证

[原配置调整与 V3 记录](archive/verification-history.md#t03-环境配置专项验证)限 T03。当时的启动方式不能直接用于当前候选。

## 历史基线查找
| 需要复查 | 原记录 |
| --- | --- |
| T01 文档验收 | [平台基线](archive/verification-history.md#t01-历史平台基线)及[验收记录](archive/verification-history.md#t01-历史验收记录) |
| T02 工程骨架 | [独立工程原验收](archive/verification-history.md#t02-独立工程骨架验收签核前历史记录) |
| 原 SQL 版本 | [历史 SQL 复核](archive/verification-history.md#历史-sql-复核)及[当时部署顺序](archive/delivery-history.md#部署与验收顺序) |

## 现行新装验证

以下入口仅限独立测试环境。先核对本批 JAR、SQL 交付目录及本地 Docker 可用的 `mysql:8.4.13` 镜像。勿传入实践库或个人配置。

**SD01 定向复验。** `server` 的 `AccessContextTest` 检查新装入口和已支持的历史路径。新增合法升级文件不必加入全目录白名单。交付时按[实际起点](../sql/upgrade/README.md#sd01-统一删除字段)选脚本并核对摘要。从应用根运行 `python3 -B ops/verification/t05.py matrix "$DELIVERY" "$SERVER_JAR" "$BOOTSTRAP_JAR"`，在隔离库验证首次授权和 SD01、SD01R 对商品、仓库、权限及列权的实际影响。注释需明确 0 未删除、1 已删除，按实际含义复核，日常可见性沿用 `business` 场景。

**原 UX-R3**　按[同版复验步骤](evidence/ux-r3/README.md#复验入口)核对配套 Permission 制品、两条建库路径、存量 WP05R 及完整升级链。原授权实库入口使用 `wp05_reliability_http.py` 的 `--governance --it-repo`，配套恢复和升级入口需传 `--repository`。原批次人工操作按[八项操作单](evidence/ux-r3/manual.md)执行。F019-A 的本机预览、原版对比和工程验证另见[独立复验入口](evidence/wp05-f019-a/README.md#本机复验)。 ROLE-02 另见[当前复验](evidence/role02/README.md#本机体验)。

## 跨层事项

平台负责 L0–L2 契约、制品与阶段门禁。L2-T15 已有 L3 菜单与仓库范围实践可供评估，是否建设待负责人决定。T16 待批准交付范围再做阶段验收。T17/T18 暂缓。T19 跟踪独立参考应用与模板，T20 保留正式候选与发布验收。T15–T20 均未得到本轮开工授权。L0/L1-T09 的 CONDITIONAL PASS 与延期、AR02 的管理性收口及原整体 CONDITIONAL PASS 依平台历史记录保留。L3 里程碑不得替代平台 V4 或发布证据。
