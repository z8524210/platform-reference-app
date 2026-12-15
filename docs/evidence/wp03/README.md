# WP03 权限配置及必要后台交互优化执行报告

2026-12-15　｜　**L3 V3 技术验证 PASS**　｜　**待负责人及 GPT 成果复核，未正式关闭**

## 体验复核与前后对比

2026-12-15 对首轮交付的提示语、操作衔接和排版进行复核。**已修复，等待负责人及 GPT 复核。** 相对首轮调整 10 份前端源码、2 份测试和[操作指南](../../administration.md#核对角色权限)。本节记录最新结果。下方首轮的 64 项测试、71 张截图、前端产物及变更摘要只对应修复前的版本。

| 场景 | 修复前 | 修复后 |
| --- | --- | --- |
| 权限目录 | 折叠后按模块或状态筛选，命中的权限可能仍然不可见。分组与筛选按钮样式混杂。 | 筛选时展开匹配组，清空后恢复先前折叠状态。标题与表格对齐，标明全局影响。 |
| 角色配置 | 空角色首屏出现 5 条缺查询入口的提醒。只读角色仍提示逐项提交。 | 首屏重复提醒降为 0。已配置动作按模块提示一次，待添加动作在确认时提示。只读角色明确不可修改。 |
| 跨模块纠错 | 筛选外的配置不醒目，从全部已配置定位查询后会覆盖原筛选。 | 单独标出「另 1 项在商品管理」。可从查询项回到全部已配置，再返回原模块、关键词、视图和列表位置。 |
| 确认与反馈 | 提交前出现红色叉号，容易误判为失败。提交中仍能切去定位查询。成功消息重复。 | 分开展示目标、影响和风险。确认前定位会废弃预览，提交中禁止切走。授予和解除保留一条行内结果，未变化时不报成功。 |
| 角色分配 | 空表占位，角色名称、编码和职责分散在多列，收起摘要后难回原处。 | 空表改为一句提示，角色名称和编码合并显示。摘要与列表独立滚动，键盘收起后焦点回到对应按钮。 |
| 组织选择 | 编码重复显示，刷新按钮紧贴路径。 | 刷新放在字段右上角。选中后显示名称，下方用路径和编码核对同名组织。 |
| 窄屏 | 在 390 像素宽的窗口中，已选「仓库管理」被挤出可见区。 | 模块换行，搜索、视图和统计分层展示。浏览器核对模块、分配、摘要及确认内容宽度。 |

### 修复后的验证

- **范围与级别**　交互调整初判和终判均为 V2。累计 WP03 仍为 V3。对照[首轮清单](changes.sha256)和[最新清单](ux-changes.sha256)，27 份工作文件中 13 份有变化。后端、权限规则、D07 契约、依赖、SQL 和构建链路未再变动。JDK 17 和 21 的构建副本各核对了服务与开户工具目录下的 93 份文件（90 份源码、资源及测试文件，另有 2 份 POM 和 1 份说明）。已复核 69 份平台文件、BOM、每个应用包的 20 个平台 JAR 和 5 份 SQL。沿用同批双 JDK 验证记录和 JDK 21 运行包，本次未重复构建或重跑后端全量回归。
- **前端**　在 `web/` 使用 Node 22.16.0、pnpm 10.20.0，执行 `corepack pnpm test`、`corepack pnpm typecheck`、`corepack pnpm build --outDir "$B/ux2"`。66 项通过，两套类型检查和生产构建成功。[最终前端摘要](ux-web.sha256)相对产物目录记录全部 40 份文件。主 JS 文件 638.55 kB，仍超过 500 kB 默认告警线。
- **真实流程**　沿用下方运行环境和变量，执行 `python3 -Bu ops/verification/t05.py <场景> "$D" "$J" "$T" --dist "$B/ux2" --batch <新批次>`。三个场景均通过，独立 MySQL 容器已回收。见[结果摘录](ux-checks.txt)和[截图索引](ux-screenshots.tsv)。首次新增的筛选测试误点隐藏输入区，改为点击可见选择框后重跑，保留折叠恢复和请求次数断言。

| 场景与批次 | 实际结果 |
| --- | --- |
| `wp03` · `ux-check3` | 27 项目录筛选无额外请求。退出确认后定位产生 0 次写入，回来重新预览，2 次预览只发 1 次 PUT。跨模块纠错只发 1 次 DELETE。HTTP 与实库确认仅余两项仓库权限，误授和解除各 1 条权限审计。员工仅可修改北京，上海写入和整树读取均 403。 |
| `browser` · `wp03-ux-wp01-2` | WP01 双范围、组织和仓库办理通过。WP02 真实重复授予、跨标签登出、动态撤权及存储故障通过。 |
| `r03` · `wp03-ux-r03-2` | 授权冲突、审计、回滚、受保护角色、勾选及文字确认、取消和重新办理通过。 |

**证据边界**　提交中的锁定通过暂缓发送并原样放行真实 PUT 观察。101 项目录、部分资格缩减、迟到响应和错形回执含受控测试。未用这些响应证明实库终态。修复前的对比批次 `ux-before` 使用首轮 `$B/final` 的 38 份前端文件，另取 17 张同场景基线图。修复后三批分别取 19、43、16 张截图，连同基线共索引 95 张。仅在本机 `.local/evidence/wp03/ux-comparison/index.html` 提供 11 组对照，已在 Chrome 核对每组尺寸、单图与双图切换和窄屏布局。原图和页面均受限且未纳入 Git。技术复验不代替负责人的体验评价。

---

**以下为首轮实施与验证记录。**

仓库筛选下可以发现并纠正跨模块误配。实测反例角色共绑定 3 项，当前显示 2 项，另有 1 项在商品管理。点一次「查看全部已配置」，核对后解除 `product:update`，再返回原筛选。HTTP 回读与 MySQL 均只剩 `warehouse:read`、`warehouse:update`。误授与解除各有一条权限审计。合法角色未受影响。

员工实际办理也已核对。配置「查看全部、仅维护北京」后，员工看得到北京和上海两个仓库，只能修改北京。两个组织同名且路径相同，经办人凭编码选中正确归属。此次技术验证未发现阻塞项。负责人对实际易用性的评价及 GPT 复核仍待完成。

[操作指南](../../administration.md#核对角色权限) · [架构和披露边界](../../architecture.md#wp03-权限配置与组织选择) · [验证结果摘录](checks.txt) · [截图索引](screenshots.tsv) · [变更文件及摘要](changes.sha256)

## 范围、基线与分级

按已批准的融合方案、16 章任务书及最终补充要求实施。开工时以下三个工程的工作树和暂存区均干净，交付时分支和 HEAD 不变。仅 L3 有本轮未暂存改动。[现行记录](../../status.md#授权与复核)确认 WP01、R01、R02 及 WP02 已正式关闭。

| 工程 | 实际分支及修订 | 本轮用途 |
| --- | --- | --- |
| platform-reference-app | `dev@87dac056ddc316735b2a39ca730e7d2b9bbe08f7` | L3 前后端、测试、工程记录与证据 |
| platform-parent | `prod-L2-20261202@bfaadedc5781f84e75eb7d3f5547235bbf9aa88e` | 只读核对现行源码、公共契约、构建输出及安装制品 |
| platform-sql-exporter | `main@ee07b0213952f2952e5a71569e8bee13fa86f13f` | 沿用导出工具，结果仅写入隔离批次 |

按工作区及 [L3 规范](../../../AGENTS.md#分级验证与退出)，核对实际链接的 Engineering Assets 1.2.0，采用工程验证 EV01–EV04、Java 和 Shell 适用规则。局部交互初判 V2，整体自开工按 L3 V3 准备。复核完整差异后**终判 V3**。D07 向原本无组织目录权的合格经办人新增有限父子关系披露，P05 影响授权确认、身份变化和回执处理，必须验证实际消费、授权负例、并发、故障和业务终态。此次没有阶段发布或组合交付，不进入 V4。

## 实际建设及决策

| 建设项 | 决策和结果 | 修改位置 |
| --- | --- | --- |
| P01 权限目录 | **D01** 用户、角色、权限、组织、商品、仓库依次为 7、6、3、2、4、5 项。查询、业务操作、系统管理合计 6、11、10 项。未知编码归「其他权限」。先校验分页及唯一性，再按名称、编码或模块本地查找。全局策略分别检查操作资格和对应可变标志。 | [permissionDirectory.ts](../../../web/src/api/permissionDirectory.ts)、[Permissions.vue](../../../web/src/views/admin/Permissions.vue) |
| P02 统一配置 | **D02、D04** 以字符串 ID 合并角色绑定和获准目录。提供「已配置及可添加」「仅已配置」「全部获准目录」。另设不受当前筛选限制的全绑定清单，保留原条件和办理位置。停用绑定仍可见，受保护角色只读。缺查询入口、仓库范围或建档条件时提示核对，支持定位查询权限，无自动补权。 | [RolePermissions.vue](../../../web/src/views/admin/RolePermissions.vue)、[rolePermissions.ts](../../../web/src/api/rolePermissions.ts) |
| P03 职责与摘要 | **D03** 复用 `description`。在个人分配中一次只展开一个角色，按需读取完整绑定并展示状态。角色资料、权限目录、角色绑定、个人分配分别按原规则鉴权。无明细资格时仍可按本人合法资格办理个人分配。 | [Assignments.vue](../../../web/src/views/admin/Assignments.vue)、[RoleSummary.vue](../../../web/src/views/admin/RoleSummary.vue)、Roles.vue |
| P04 组织选择 | **D07** 支持多根、非叶节点、默认父节点、移动排除及路径和编码搜索。仓库只用专用候选，区分原归属失效、读取失败和新选失效。 | [OrganizationSelect.vue](../../../web/src/views/admin/OrganizationSelect.vue)、Organizations.vue、Warehouses.vue、[catalog.ts](../../../web/src/api/catalog.ts)、WarehouseDtos.java、WarehouseOrganizations.java |
| P05 续办和结果 | **D05、D06** 用可信 RoleView 的 ID 提供自愿续办，重新核对目标。每次只提交一项。保留强制预览、原辅助提示及 NONE、NOTICE、CHECK、TEXT 确认。普通解除沿用原接口。区分未发出、可信拒绝、实际成功、无变化、确认冲突、未知和成功后刷新失败。未知不自动重试，安全停访优先。 | [Roles.vue](../../../web/src/views/admin/Roles.vue)、[GrantDialog.vue](../../../web/src/views/admin/GrantDialog.vue)、useAdministration.ts、角色与个人两处分配入口 |
| 验证与文档 | **D08** 按 A01–A10 直接验证业务结果。沿用用户入口、原授权服务、事务、审计、身份及回执校验。 | [t05.py](../../../ops/verification/t05.py)、[WP03 浏览器脚本](../../../web/tests/wp03-browser.mjs)、原 T04/T05 浏览器回归、Java 及前端单测、架构、管理指南、[状态](../../status.md)与[路线](../../roadmap.md) |

[文件清单](changes.sha256)列出相对 L3 工程根的 19 份修改、8 份新增文件，不含本证据目录。未改 L0–L2、导出器、共享规范、版本、依赖、SQL、权限动作和授权端点。未增加批量授权、自动补权、角色继承或全员有效权限分析。

### D07 接口与兼容性

`GET /api/admin/warehouses/organizations` 保留原创建资格和携带 `warehouseId` 的逐仓维护资格。[仓库专用 DTO](../../../server/src/main/java/com/platform/reference/warehouse/WarehouseDtos.java)精确返回 `id`、`code`、`name`、`parentId`。根显式返回 null，非根只引用同批已入选父节点。ID 全程为正 Long 十进制字符串。通用 Choice 不变。

[有效候选生成](../../../server/src/main/java/com/platform/reference/warehouse/WarehouseOrganizations.java)沿用按层遍历及有效祖先过滤。实库测试由独立管理员读取树作为对照，逐项比较经办人响应的字段、集合、顺序和父链。经办人无权读取完整树，仓库页面也没有发出该请求。只读详情不读写入候选。没有新增描述、岗位、任职、无效组织或批外父节点。

旧客户端解码逻辑可忽略新增字段，新客户端遇旧三字段响应会拒绝该批并提示重读。混版方向通过解码测试核对，实际浏览器验证使用配套版本。交付与回退应配套切换前后端，避免新前端连接旧服务。没有数据迁移。

## A01–A10 验收结果

下表均为本轮技术验证。真实场景使用生产前端、实际服务和隔离 MySQL。标有「受控」的场景只证明指定条件下的前端或解码行为，授权和持久化结果另用真实 HTTP 与数据库核对。逐项输出见[结果摘录](checks.txt)。

| 项目 | 结果与核对依据 |
| --- | --- |
| A01 目录 | **通过**。真实 20+7 项，分组无重漏，第二页的名称、大小写编码与模块都能查到，输入不再发请求。受控测试覆盖未知编码、缺页、重号、总数变化、100 项取 5 页、101 项只取指定页。模拟总数 101 时，首屏真实候选仍能预览、添加、解除并回读。见 [目录单测](../../../web/tests/permissionDirectory.test.mjs)及 `a01-directory.png`。 |
| A02 误授 | **通过**。`wp03-keeper` 恰好两项。`wp03-mixed` 多授商品修改，再全局停用该功能以检查停用绑定。按仓库模块、`WAREHOUSE:` 和「仅已配置」筛选，看到 3 / 2 / 1。展开、单次 DELETE、回读、恢复三项筛选及全局功能。实库核对角色关系与增删审计。依次见 `a02-hidden-product.png`、`a02-all-bindings.png`、`a02-restored-filter.png`。 |
| A03 状态与风险 | **通过**。普通、停用及受保护角色、敏感可分配项、停用绑定、额外保护、自授与核心权限限制均有核对。系统角色只读且未请求候选目录。六项查询逐一停用直调均为 403，库中仍全部启用。取消和错误短语未写入。见 r03 的 `core.png`、`risk.png`、`text.png`。 |
| A04 读取边界 | **通过**。真实员工直调目录、角色权限、个人分配和组织树均返回 403。受控缩减资格时未发无权请求，摘要不可读仍能真实授予及撤销空角色。切目标的迟到摘要未覆盖新内容，403 撤权清除旧数据，503 停访。关系不明不报零，目录异常保留已核实绑定。跨标签登出清除确认。 |
| A05 角色与续办 | **通过**。真实回执原 ID 续办，未自动授权。空角色、缺办理资格、职责与实际绑定分开、摘要按需读取、其他角色仍提供查询均已核对。受控错配回执不续办，真实创建后注入刷新 503 未重复提交，库中只有实际成功的角色。见 `a05-personal-summary.png`。 |
| A06 单项提交 | **通过**。个人角色和角色权限的 PUT、DELETE 首次均为 true，重复均为 false，分别只有一次有效写入及审计。两会话将成员从 2 增至 3，原 TEXT 提交返回 409，重新预览、清空旧答案，重新确认后成功。受控预览残缺不提交，字符串 false 判未知，断网不自动重放。真实绑定后注入回读 503，库中仅一项绑定和一条成功审计。见 r03 的 `changed.png`、`bound.png`。 |
| A07 组织选择 | **通过**。真实新增顶级和下级、预选父节点、移动到合法非叶节点并重读。名称、编码、完整路径均可检索，排除自身、后代和失效分支。两项「华北分公司 / 配送部」按编码区分，提交原字符串 ID。见 `a07-moved.png`、`a07-same-path.png`。 |
| A08 仓库边界 | **通过**。建档与具体仓库编辑的无组织读取权经办人均按 D07 取得候选，只读、缺资格及越界请求被拒。停用仓库原失效归属可保留但不能直接启用。真实停用新选组织后保留地址并要求重选。受控大 ID、旧响应、重复、自引用、缺父、环、64 层和 4096 节点边界见 [Java 测试](../../../server/src/test/java/com/platform/reference/warehouse/WarehouseOrganizationsTest.java)及[前端测试](../../../web/tests/catalog.test.mjs)。 |
| A09 成果保护 | **通过**。真实双范围、集中建档、其他来源、解除、风险确认、身份切换、动态撤权、可信拒绝和存储 503 定向回归。另用受控响应覆盖提交后代理拒绝、未知和保存后读故障。两进程同一仓库授权竞争仅一项成功，另一项 409。见 `e05-overlapping-roles.png`、`e06-uncertain.png`。 |
| A10 实际办理 | **通过**。创建、续办、配置两项、分配员工、设置 ALL / SPECIFIED 并以员工登录。实库仅北京可维护，地址更新为「东门收货区」，归属 `WP03BEIJING`，上海保持原值。员工实际动作仅仓库查询和修改，无商品修改、新仓或启停资格。上海写入、新建仓库和启停直调均为 403。390 × 844 下键盘展开并核对两项。见 `a10-scope.png`、`a10-two-warehouses.png`、`a10-selected.png`、`a10-narrow.png`。 |

[截图索引](screenshots.tsv)记录 71 张原件的批次、文件名、长度和 SHA-256。原件按项目规则仅存于 L3 私有 `.local/evidence/` 下。WP03 使用 `wp03/flow-verified`（12 张），两组现有脚本沿用 `wp01/wp03-wp01-final`（43 张）和 `wp01/wp03-r03-final`（16 张）。已查看跨模块纠错、窄屏、同名组织、个人摘要、解除和确认冲突等代表性截图。仅记录自动办理和截图复核，未代签人工体验。

## 同批制品及验证环境

1. 对照 [WP02 平台输入清单](../wp02/platform-inputs.sha256)重算现行平台源码，469 项一致。负责人安装的 41 份 POM（含 BOM）与源码一致，28 个平台 JAR 与提供方本次构建目录一致。核见 `ErrorCategory`、`SafeExceptionDetails` 和 Auth、User、Organization、Permission、Audit 的 LogTools 实现。此前旧制品问题在本批未复现，无需重新安装。
2. 使用独立可写的本地仓库副本离线构建。逐文件确认[隔离制品](platform.sha256)均与实际安装内容相符，文件独立，未覆盖负责人仓库。两份独立 L3 构建输入与工作树核对，服务与工具的 90 份 Java、配置、脚本等输入分别一致。Spring Boot 3.5.16、Java 编译目标 17，独立导入 `platform-bom:0.2.0-SNAPSHOT`。
3. 两套有效 POM 均管理 28 项平台依赖，[实际依赖树](server-dependencies.txt)相同。两个 Boot 包均按预期包含 20 个平台 JAR，逐个字节与隔离仓库一致，5 份导出 SQL 与同批 Starter 原件一致。详见 [JDK 17](consumed-17.sha256)、[JDK 21](consumed-21.sha256) 和 [开户工具及最终前端](applications.sha256)。检查 L3 对 Capability 的导入均经公开 API。内存副本分别添加 File API 和本机配置夹具后，包核验均拒绝。
4. Maven 3.8.3，JDK 17.0.1 / Azul 21.0.6 分别执行完整服务测试 53 项、开户工具 15 项、工具黑盒 11 项，均通过。另在 JDK 21 同批服务隔离工程实跑 MySqlConnectionIT 和 CredentialFailureIT 各 1 项。HTTP、浏览器和实库验证使用上述 JDK 21 服务及工具，未把双 JDK 构建表述为两轮浏览器验证。
5. Node 22.16.0、pnpm 10.20.0。64 项自动化测试通过，两套 vue-tsc 检查及 Vite 7.3.8 生产构建成功。Playwright 1.62.1 驱动本机 Chrome 159.0.8154.59。Python 3.12、Docker 29.9.3、隔离 MySQL 8.4.13。各批使用独占临时库、回环服务和一次性身份，结束已回收容器，未访问个人实践库或生产库。

## 执行命令与复验说明

以下为本轮关键命令，使用变量代替机器私有路径。以 `umask 077` 建独占临时目录 `$B`，`$B/repo` 是已核对的独立 Maven 副本。按 N=17、21 分别切换 JAVA_HOME 和 PATH，在 `$B/app$N` 内执行。两份副本包含 L3 服务、开户工具、SQL 及导出配置，保留工具所需的同批密钥脚本相对位置，未带入个人配置。

```sh
mvn -B -o "-Dmaven.repo.local=$B/repo" -f server/pom.xml clean verify \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$B/effective$N.xml" \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree "-DoutputFile=$B/tree$N.txt"
mvn -B -o "-Dmaven.repo.local=$B/repo" -f bootstrap-tool/pom.xml clean verify
python3 -B -m unittest discover -s bootstrap-tool/tests -v
```

从 L3 工程根调用原导出器，核验两个服务包，前端在 `web` 内构建到新的外置目录。未覆盖日常构建目录。

```sh
../platform-sql-exporter/export-sql.sh "$B/app21/sql/export.properties" -- -o "-Dmaven.repo.local=$B/repo"
D="$B/app21/target/delivery/baseline"
for N in 17 21
do
  python3 -B ops/verification/t03_artifacts.py "$B/repo" \
    "$B/app$N/server/target/reference-server-0.1.0-SNAPSHOT.jar" 0.2.0-SNAPSHOT --with-permission --delivery "$D"
done
(
  cd web || exit 1
  fnm exec --using=22.16.0 corepack pnpm test
  fnm exec --using=22.16.0 corepack pnpm typecheck
  fnm exec --using=22.16.0 corepack pnpm build --outDir "$B/final"
)
```

在 L3 根目录用 JDK 21、Node 22 和本机 Chrome 运行。由环境提供 `PLAYWRIGHT_MODULE` 和 `BROWSER_EXECUTABLE`。以下批次名标识本轮原件，复验时使用新名称。首轮 r03 另传 `--it-repo "$B/repo"`，两项独立实库 IT 已通过，随后浏览器定位失败。只采纳该轮的两项 IT，浏览器结果全部取自下列成功批次。

```sh
J="$B/app21/server/target/reference-server-0.1.0-SNAPSHOT.jar"
T="$B/app21/bootstrap-tool/target/bootstrap-tool.jar"
python3 -Bu ops/verification/t05.py business "$D" "$J" "$T"
python3 -Bu ops/verification/t05.py r03 "$D" "$J" "$T" --dist "$B/final" --batch wp03-r03-final
python3 -Bu ops/verification/t05.py browser "$D" "$J" "$T" --dist "$B/final" --batch wp03-wp01-final
python3 -Bu ops/verification/t05.py wp03 "$D" "$J" "$T" --dist "$B/final" --batch flow-verified
```

## 修复、限制与停止位置

- 实测修复了抽屉未注册、响应式对象比较导致个人解除未发送、授权目标名称重复等问题。补齐隔离副本所需的 SQL 和工具脚本，调整原浏览器脚本等待实际分页完成，保留原风险、取消、冲突、授权及审计断言。最终三组浏览器使用同一份生产前端。
- 早期受控路由在关闭页面时中断，Playwright 将一次性测试身份的请求头写入私有临时诊断。已脱敏该段、等待路由结束，并将 WP03 验证子进程输出限制为指定阶段和核对结果。相关隔离服务和容器已回收。复查临时运行日志和随仓证据未检出该类凭据。
- 分页读取没有事务级快照。超过 100 项停止全目录聚合，只允许按页查看候选和核对完整绑定。角色描述、配置摘要和关联提示不能证明员工全部有效资格。并发冲突只按现有受保护请求判定，无统一角色版本。
- Vite 提示主 JS 文件经最小化后、gzip 前的体积 638.46 kB，超过默认 500 kB 告警线。构建成功，未修改告警阈值。未开展无关的拆包优化、全浏览器适配、L2 全量独立客户验证、WP02 全历史专项或无关中间件测试。历史记录只用于基线比对，不计作本轮通过。
- 开工和交付均未改变 Git 暂存区或修订。未发布、部署、启动后续任务或重开已关闭专项。工作区根目录的融合设计仍供本次复核，原规划仍有效，既有压缩包归属未确认，均保留原位。**本轮已具备技术退出条件，停止在负责人及 GPT 成果复核节点。**
