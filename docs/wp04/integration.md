# WP04 数据字典接入与基础管理 · 技术接入设计

2026-12-28　负责人集中评审稿　｜　[PRD 与文字原型](PRD-数据字典.md)　[联动原型](prototype.html)　[决策](#负责人决策)　[验收场景](#验收场景)

**本稿保留初评基线。** 涉及字典项删除、同码复用、已生效批复及平台缺口的旧方案，以[负责人后续决定](../status.md#wp04-独立设计)和下方[接入更新](#安装与升级)为准。L3 仍负责页面、岗位授权、业务数据与初始化，尚未装配 Settings。

**设计复审，未授权实施。** 旧稿的恢复、留码及额外查权方案不得作为实施依据。WP04 专项另行修订和评审。库存依赖 [E 已关闭](../../库存专项需求/技术设计/inventory-dependencies.md#负责人决策)。

## 负责人决策

| 请谁决定，最迟何时 | 推荐选择 | 其他选择及影响 |
| --- | --- | --- |
| D1 业务负责人，设计定稿前 | 确认[两方向及五组候选码名](PRD-数据字典.md#候选原因)、顺序、同类名称和容量限制、普通新增生效范围。建议允许专用项同义改名，库存按来源与批准事实[区分选项](#盘点单上的原因选择)。新增按钮各归所在栏 | 锁定专用名减少歧义，限制客户用词。分仓或逐项授权会改变整类读取的前提。通用字典只显示维护人填写的说明 |
| D2 应用及安全负责人，设计定稿前 | 删除与停用分权已确认。建议查看、维护、删除三个管理动作，明确首次获权岗位。查看加删除可查本类已删除项并恢复为停用。历史按原单和原因授权 | 如恢复必须由另一岗位控制，再单列恢复权。多一套授权、撤权与测试。不能让维护权隐含删除权 |
| D3 应用及安全负责人，设计定稿前确认审计与接入边界 | 显式选装 `capability-settings-starter`，沿用单实例协调。删除记录必须保留。建议删除与恢复同事务追加 Audit，普通维护沿用更新元数据和提交后事件 | 若每次改名也要证明前后内容，扩大同事务审计，增加前值读取及失败验证。库存必记成功审计不变。多写者先解决[并发条件](#并发与生效时点) |
| D4 平台与业务负责人，恢复规则在设计定稿前，平台方案及建设授权在实施批准前 | **建议 L2 在原项上逻辑删除**，保留同域同父原码与 ID。允许受权恢复到停用，单独启用。既有批复核实后续办。新增能力随获批版本交付并验证 | 只保留停用不能满足删除。永久不可恢复会卡住唯一专用码。若不批平台变更，删除部分受阻，缩减或分期须另批。与已关闭的安装问题分开 |
| E 平台与交付负责人，原节点为实施批准前 | [GAP-L2-INSTALL](#安装与升级) 已于 2026-12-28 经[负责人确认关闭](../status.md#sql-安装与升级交付)。老客户从未装过的模块直接取同批完整 SQL | 既有或部分安装按实际差异处理。仅做新装不足以关闭 WP04。客户权限增量及恢复仍随实际版本验证 |

后定事项包括客户实际目录规模、增量文件名和摘要、生产人员名单、具体交付窗口、浏览器与真实数据库证据。T06 按 WP04 实际交付再决定具体库存动作码、仓范围、批复及流水字段和审计范围。File 留在 T06。T07 负责真实组合复验和其他系统参数。未决事项不授予实施、迁移或平台改动权限。

## 现状与证据

原独立设计核对应用 `dev@00e17c21eb74`、平台 `prod-L2-20261202@508eb3a058ae` 及各自已有差异。沿用[现行基线](../status.md#现行制品基线)、[总纲](../../../platform-parent/docs/governance/project-charter.md)、[公共契约](../../../platform-parent/docs/architecture/public-contracts.md#settings-业务参数与数据字典)、[接入指南](../../../platform-parent/docs/guides/l2/settings.md)和[库存 E1–E6](../../库存专项需求/技术设计/inventory-dependencies.md#现状与证据边界)。SQL 交付修订及其批次见 [E7 联合验证](../evidence/sql-delivery/README.md)。跨仓链接仅供核对，客户工程按对应交付版本消费 API。本轮复核应用 `d6b488b`、平台 `33b10ba` 及既有工作区差异。比对 S06 隔离仓 JDK 17 的 Settings API、Starter 与 C01 摘要一致。用 `javap` 核对该 API 的管理方法与动作枚举，结论同当前源码。该制品仅用于核对契约，应用仍未装配 Settings。

| 能力 | 现有实现及证据 | 复用判断、限制与缺口 |
| --- | --- | --- |
| 制品与装配 | Boot 3.5.16、Java 17 编译、BOM `0.2.0-SNAPSHOT`。[服务 POM](../../server/pom.xml)、[S06 包内清单](../evidence/f019-s4/jvm/s06/embedded.tsv)和[导出项](../../sql/export.properties)只有 User、Auth、Permission、Organization、Audit 五种 L2 | L3 尚未选装 Settings。静态比对 S06 的 JDK 17、21 隔离仓共 4 份 Settings API/Starter 与 [C01 摘要](../../../platform-parent/docs/governance/archive/f019-s4/artifacts.tsv)相符。两包内 V1 与当时源码 SHA-256 同为 `fd574c50ba513732702c7a610bd71d257e9b796b2085d3fbbb6c2bcd1b674bfd`。2026-12-28 SQL 专项仅改原编号 V1 文件头，当批原件见[专项摘要](../evidence/sql-delivery/README.md)。最新交付方式见[安装与升级](#安装与升级)，各批制品不得混用 |
| 分类、项与版本 | [管理服务][manage]、[实现][impl]、[存储][store]和[项映射][items]。分类和项各有版本。项分页只有域与父条件，没有删除过滤 | 现有读写可复用。无删除服务、动作或存储状态。停用仍在管理页。删除/恢复见 D4，不能用前端过滤替代 |
| 业务使用与历史 | [查询契约][query]、[读取实现][reads]、[关联查询][lookup]。`getOptions` 同次取有效码和名。`findDictionaryItem` 是需独立授权的当前资料读取，不能还原旧名 | WP04 仅为选用和新提交读取有效项。历史从获权的业务记录取得。保留平台原有公共能力，应用不接入额外解析 |
| 身份、权限与记录 | [授权请求][authreq]、[授权执行][access]、[现有 Permission 接线][authz]、[仓库 Audit 接线][audit] | 接 L3 唯一 Settings 授权 SPI。平台没有盘点单、仓库、批准人或「本单可找回」语义。现有 Audit 只接仓库范围变更 |
| 已验证范围 | [T12 C10](../../../platform-parent/docs/governance/archive/milestones.md) 是 2026-12-04 无 IAM 独立客户、MySQL 8.4.13 的单能力结论。[原用例](../../../platform-parent/tools/settings/customer/src/main/java/example/settings/)含有效项边界、并发、同源回滚。L3 [WP01](../evidence/wp01/README.md) 和 [S4](../evidence/f019-s4/README.md) 有仓范围、授权和撤权证据 | 沿用接线与用例思路。SQL 专项另验增装，尚未验证新权限目录、L3 Settings、实际并发顺序、库存或客户性能 |
| 业务事实 | [定稿入口](../evidence/inventory-baseline/README.md)中的梳理 v0.6、PRD v0.2 及两种评审稿要求区分普通盘盈、原亏找回、未扣解冻及更正。[库存演示](../../库存专项需求/库存台账联动原型/库存台账交互原型.html)的 `adjustForm` 用中文名称判断专用项 | 文字业务语义与示例数量可用。名称判断仅适合当次演示。现有商品、仓库及人员管理的主数据和固定动作不迁入字典，口径见 [PRD](PRD-数据字典.md#哪些可以改) |

## 调用边界

```mermaid
flowchart LR
    UI["L3 管理页 / 业务表单"] --> Gate["L3 同步入口与在线身份"]
    Gate --> M["字典管理服务"]
    Gate --> B["受权消费示例 / 后续 T06"]
    M --> S["L2 Settings 管理与查询"]
    B -->|"选用和新提交"| S
    S --> D[("Settings 所有的三张表")]
    S -. "授权回调" .-> P["L3 Settings 授权策略"]
    P --> I["L2 Permission 和账户资格"]
    B --> R[("T06 批复与流水快照")]
    B -. "T06 必记成功事件" .-> A["L2 Audit"]
    M -. "建议删除和恢复同事务留痕" .-> A
    L1["L1 身份上下文、分页、事务接线"] --> Gate
    L1 --> S
    L0["L0 模型、错误与身份契约"] --> L1
```

箭头表示运行调用或提供支撑。L3 通过公开 SPI 实现授权，L2 无应用源码依赖。沿用模块化单体，业务与平台各管自己的数据。浏览器只调 L3 同源接口。服务在现有应用内增加字典 Controller、应用服务和授权实现，管理读写直接用 Settings，无本地持久层。库存服务按实际单据决定用途，直接调用查询 API，不走管理 HTTP、不造通用字典代理。

- **管理页**　沿用 [AccessContextController](../../server/src/main/java/com/platform/reference/administration/AccessContextController.java) 的 `GET /api/auth/access-context` 和[受控导航](../../web/src/api/access.ts)。建议 `DictionaryManagement` 为系统管理子项，顺序 70。同步[固定路由](../../web/src/router/modules/home.ts)、[权限目录分组](../../web/src/api/permissionDirectory.ts)与按钮。仿 [AdminList](../../web/src/views/admin/AdminList.vue) 和 [Products](../../web/src/views/admin/Products.vue) 的 Element Plus 列表、状态文字、弹窗和反馈。建议把新增分类放左栏标题旁，新增项紧邻右栏当前分类，窄屏上下排列。原全页按钮容易混淆归属，移位不增加动作或请求。说明取 description，空显示「—」。禁止按编码生成用途、业务接入或引用数量标签。原型的角色切换、演示条件、重置均不进入产品。
- **装配**　正常业务显式选装，保持 `platform.capability.settings.enabled=true`、`tenant-enabled=false`，一个非路由主数据源、同源 SpringManaged MyBatis 工厂、分页与拦截器、唯一 JDBC 管理器及其 `settingsTransactionManager` 同实例别名。提供唯一可信 `OperatorContext` 与 `SettingsAuthorizationExtService`。对照[运行接线][runtime]与[应用配置](../../server/src/main/resources/application.yml)。无租户 SPI、替代实现和新增中间件。非 Web [首次开户](../../server/src/main/java/com/platform/reference/iam/bootstrap/BootstrapCommand.java) 需加入关闭 Settings 的设置，核对实际生效，不能扩大开户权限。
- **选装代价**　需要交付三张表、授权策略、迁移与启动验证。已有 BOM 和组件治理可复用，避免让每个客户另写管理、版本、隔离和有效性查询。没有该需求的客户应成组裁去管理入口、消费者、Starter、授权、导出及部署选择。运行中缺失已选能力应明确拒绝开通。

## 权限与真实资源

### 管理动作与业务授权

[现有动作](../../server/src/main/java/com/platform/reference/iam/authorization/ManagementPermissions.java)分 7 项查询、11 项业务写、10 项核心动作。[策略加载](../../server/src/main/java/com/platform/reference/iam/authorization/PermissionPolicies.java)核对数量和全集。建议 `dictionary:read` 入 QUERIES，`dictionary:manage`、`dictionary:item:delete` 入 BUSINESS_WRITES（STATUS_MUTABLE 同集合），写动作强制敏感。若无其他变化，8 + 13 + 10 = 31，仍在[权限目录](../architecture.md#wp03-权限配置与组织选择)的 100 项浏览器汇总范围内。目录、策略、前后端和部署同步核对。建议仅给获批角色必要绑定，删除显式分配，维护人员不自动取得，写权默认不可委派。按既有策略和 [grant-v1](../administration.md#授权办理与查证)核对保护范围、敏感动作和受影响账户。

| 入口及当前资格 | L3 判定 | Settings 实际授权对象 |
| --- | --- | --- |
| 管理菜单、列表和详情 | `dictionary:read`。无读权不出菜单，直达也拒绝。无相应写权不展示其按钮 | `DICTIONARY_MANAGE_READ`。分类页无资源字段，需可查 GLOBAL 全目录含总数。项页带实际分类码和 `dictionaryId`，须可查该类全部日常项和计数。已删除视图另判 |
| 新增、编辑、启停分类 | 同时有读、维护。必须获准管理目标类型 | `DICTIONARY_CREATE` 按新类型码。详情及 `DICTIONARY_UPDATE / DICTIONARY_ENABLE / DICTIONARY_DISABLE` 按实际类型码和 `resourceId=类型 ID`，`dictionaryId` 为空 |
| 新增、编辑、排序、启停项 | 同时有读、维护。核真实父。保留码限制仅对已接入的库存分类生效 | `ITEM_CREATE` 带实际类型码、父 ID 与拟建项码。详情按管理读。`ITEM_UPDATE / ITEM_ENABLE / ITEM_DISABLE` 带实际父 ID、类型码、项码和 `resourceId=项 ID` |
| 删除项、查已删除、恢复（平台候选） | 同时有读、独立删除。不能代为停用或直接恢复启用。无删除权不得得知已删除列表、计数或详情 | 建议 `ITEM_DELETE / ITEM_DELETED_READ / ITEM_RESTORE`。列表限实际域和父、含同范围总数。变更还须核实际项码与 ID。未知动作拒绝，不能借管理读或历史解析放行 |
| 业务选用、保存、提交 | 先查本人的当前动作和真实单据、仓范围、状态及方向。获准查看该类原因才可取选项。保存批复、记账分别查各自资格 | `DICTIONARY_OPTIONS` 指定完整类型码，`itemCode` 为空。业务仅允许已接入类型。管理服务为核验自己获准维护的整类可内部取选项，不提供任意编码的公开查询 |
| 查历史原单、批复、流水 | 按当前历史动作、仓、单据、原因类型与项授权。先限记录和统计，再决定是否显示受限字段 | 按存档码在 L3 执行等价的历史原因授权。同一页相同授权范围复用结果。快照无 Settings 调用，不因无法新选而拒绝合法历史。查历史不授维护、删除或办理权 |

**落实方式。** 先由 [ManagementRequestFilter][filter] 协调，在线校验令牌后建立可信上下文。SPI 校验正主体与当前人一致、`JWT`、空租户、执行域和资源域均 GLOBAL、动作与请求字段组合正确。已知管理页的空目标是全域授权，其他需要真实目标却未解析出码的请求拒绝，不能拿空码放宽范围或泄露存在性。默认拒绝参数、跨域、作业和未知动作。`false/null` 为拒绝，权威源故障抛出由 L2 转 `SETTINGS_AUTHORITY_FAILURE`。别在 SPI 里用抛错的 `requireAction` 表示普通无权。

- 管理读可用现有 `has`。同一回调需两项时，建议按 [现有菜单做法](../../server/src/main/java/com/platform/reference/administration/AccessContextController.java) 一次取得本人的 `effectivePermissions` 判断集合，验证与逐项判定完全等价。写动作仍按真实资源在 SPI 决定，不在 Controller、服务和 SPI 三处重复查相同动作。创建和修改的客户规则在有权上下文内检查，越权不返回业务明细。`canManage` 另要求系统角色，若选专员维护则不能误用。
- SPI 没有仓库、单号和批复。**业务入口核实具体资源，SPI 核实主体可读整个类型及该用途。** 例如 T06 获准的盘盈查看/办理资格可映射盘盈选项，仍须先过东仓 PD-018 的实际检查。管理员能在维护时核对完整选项，不能据此走盘点单。历史只看受权的业务事实。无历史原因权则不返回原因名称、编码等受限字段，主体或授权源不明确即拒绝。当前应用无库存授权，WP04 生产默认拒绝未接入业务。
- WP04 实施验证用隔离环境中的**受权业务示例**。沿用真实在线身份和 Permission 资格，测试装配限定示例业务动作、实际可见资源和这两类码，设置无管理权经办人、只查历史人及越界人。以明确归属的样例单和内存中已知旧值断言可见性，提交路径走同一过滤器及事务，回滚另用真实管理写验证。样例身份、权限映射、测试控制器和故障开关不得进入生产包。无需库存表、生产演示账号、通用下拉或第二个 SPI。

## 管理接口与存储

以下是 L3 候选契约，沿用 [商品 Controller](../../server/src/main/java/com/platform/reference/product/ProductController.java)、[管理请求解码](../../web/src/api/administration.ts)和 [L1 Web](../../../platform-parent/docs/guides/l1/web.md)。根路径 `D = /api/admin/dictionaries`，`I = D/{dictionaryId}/items`。ID 为正整数的十进制字符串，版本为正整数且在前端安全范围内，服务端使用 long。路径确定资源，禁止传入操作者、租户、维护人、权限、用途、未知属性和重复参数。成功返回 HTTP 200 和 `ApiResult`。均禁止浏览器持久缓存。

| 页面操作 | 分类 / 项 | 请求与返回 | 对应公开方法 |
| --- | --- | --- | --- |
| 进入页面、切类、清空、翻页和查找 | GET D / GET I | 只接 `pageNumber,pageSize`，从 1 起。`PageResult{request,totalItems,items}`。行含 id、code、name、description、enabled、version，项增 dictionaryId、sortOrder | `pageDictionaries(DictionaryQuery, PageRequest)` 或 `pageItems(DictionaryItemQuery, PageRequest)` |
| 指定单条刷新、解决编辑冲突 | GET D/{id} / GET I/{id} | 返回对应当前行。正常打开编辑用本页行及版本，避免再读一次 | `getDictionary` 或 `getItem` |
| 新增 | POST D / POST I | code、name、description，项增 sortOrder。默认启用。返回 id、version | `createDictionary` 或 `createItem` |
| 编辑资料或改顺序 | PUT D/{id} / PUT I/{id} | version、name、description，项增 sortOrder。整份提交可改字段，不接受编码、父 ID 或开关变更 | `updateDictionary` 或 `updateItem` |
| 切换开关 | PUT D/{id}/status / PUT I/{id}/status | version、enabled 目标值，不取反。写成功均返回 id、version | `setDictionaryEnabled` 或 `setItemEnabled` |
| 逻辑删除、恢复（D4 候选） | PUT I/{id}/deleted | `{ "version": 3, "deleted": true }` 删除。`false` 仅恢复到停用。返回 `id, version, deleted, enabled=false`。动作按目标拆分授权 | 拟增 `deleteItem / restoreItem`，没有分类删除入口 |
| 查看已删除项（D4 候选） | GET I/deleted | pageNumber、pageSize，同父、仅删除态、按顺序和 ID 分页，返回项、版本及同范围总数 | 拟增 `pageDeletedItems`，无权限不请求、不返回该范围 |

新增样例，`41` 为演示分类 ID。新增、编辑和启用项还带页面看到的 `seenParentEnabled`，用于辨别管理员原以为暂不可选、实际保存即生效的情况，不用它判定权利或真实状态。停用项只收目标值和项版本。

```http
POST /api/admin/dictionaries/41/items
Content-Type: application/json

{"code":"PACK_SURPLUS","name":"拆包清点多出","description":null,"sortOrder":15,"seenParentEnabled":true}
```

```json
{"code":"0","message":"success","data":{"id":"511","version":1},"traceId":"example-01"}
```

输入遵循 [公开命令][commands]。分类码 `[a-z][a-z0-9._-]{0,119}`，项码 `[A-Za-z0-9][A-Za-z0-9._-]{0,79}`。精确区分大小写，名称按 Unicode 码点计，说明空值传 null，拒绝无效代理字符，L3 拒绝首尾空白。顺序为有符号 32 位整数，前端默认 10。库内编码比较按 V1 二进制排序规则，页面查找忽略英文字母大小写不影响唯一性。

### 复用现有三张表

原设计对应的 [Settings V0 基线](../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/resources/db/platform/settings/upgrade/V0__baseline.sql) 尚无逻辑删除位。当前最终版见[安装与升级](#安装与升级)。共用 `id BIGINT`、`scope_id BIGINT`（GLOBAL 存 0）、稳定编码、启用标志、正版本和创建/最后修改人及时间。名称最长 120，说明可空、最长 500。字段按公开 DTO 输出，内部创建和更新元数据不在 `DictionaryType/DictionaryItem` 中，页面不能承诺显示最后操作者。

| 所有者及表 | 可依赖的约束、查询用途 | 不新增的内容 |
| --- | --- | --- |
| Settings · `settings_dictionary` | `(scope_id,code)` 唯一，`(scope_id,id)` 唯一，支持按域和编码定位及按 ID 排序 | 方向由两个稳定类型码决定，免方向列和映射表 |
| Settings · `settings_dictionary_item` | 同域父外键，`(scope_id,dictionary_id,code)` 唯一。`(scope_id,dictionary_id,enabled,sort_order,id)` 服务有效列表 | D4 建议仅此表增删除标记，保留唯一键。复用顺序和版本，不存累计找回或历史副本。管理页不限定 enabled，可能另做排序，不能承诺覆盖索引 |
| Settings · `settings_parameter` | Starter 校验所需的第三张表，业务参数独立授权 | 本轮不开参数菜单或动作。不能自行裁掉表 |
| L3 · 既有 `reference_permission_policy` 与后续 T06 自有业务记录 | 权限目录和绑定归 Permission，客户策略归 L3。T06 保存 typeCode、reasonCode、reasonName、固定性质及适用的原亏引用 | WP04 无新增 L3 表或列。旧单解释靠必要的业务快照，无外键指向 L2。不得跨能力联表、写表或引用内部 Mapper |

### 管理写入

1. 同步写入口取得协调后，L3 在同源事务内一次调用对应管理写。L2 先限定域、父项关系与真实编码，并执行授权。新建依靠唯一键，项新增复用父分类锁定读，修改锁定目标行，以页面版本比对，实际变化条件更新并回读。初版版本为 1，有变化递增，当前版本无变化保留原版本和审计，过期即使内容相同也冲突。父开关不会逐项改写。无需 L3 再锁 Settings 行、循环改子项或加独立幂等表。
2. **仅补平台不能表达的限制。** 对新增、编辑和启用项，按实际父 ID 通过 `getDictionary` 核对父类型和是否启用。若开关与 `seenParentEnabled` 不同，提示重新核对生效范围，保留草稿。确认父开关只更新这一项所见值，不能顺带换掉子项原版本，否则会覆盖他人编辑。项自身版本不含父状态。普通的父改名不使所有子项编辑失效。仅对接入的两类库存原因按授权返回的真实项码及父码执行保留码和专用名称检查，不以客户自报的项码决定用途。读到异常或不一致要抛出并让外层回滚。停用作为收缩操作允许单独执行。
3. 新增启用项、修改启用项资料、重新启用项或恢复分类，都可能改变有效列表。父启用时在同一事务内对受影响的一个分类调用一次 `getOptions`，检查容量和同一列表完全相同的显示名。重复名会让仓管员无法分辨两个编码，第 1,001 个则会令整类不可取。冲突或故障整笔回滚，提示具体原因。父停用期间允许整理，恢复前按事务内恢复后的结果检查，失败仍停用。无需读取全部停用行。关闭开关不依赖有效列表，旧数据超限仍能逐步修复。当前版本没有变更时跳过。建议所有可维护分类遵循同一容量及重名规则，随 D1 确认。
4. 普通维护仅在真实变化时登记 [BusinessEvents.afterCommit](../../server/src/main/java/com/platform/reference/administration/BusinessEvents.java)，仅含模块、动作和 ID。`create_by/create_time、update_by/update_time` 为 L2 维护元数据，平台内部写日志不能证明外层已提交。若 D3 要求普通维护也逐次留痕，改为在同一写事务取受权前值、比较返回值，调用 `AuditRecorderService` 追加最小必要差异、稳定目标和可信操作人。复用唯一 [Audit SPI][audit]，只准活动事务内本次准确的 APPEND，失败则回滚。不得另开独立提交或放开 LIST/READ。权限变更沿用原专门审计，不挪用库存事件。

### 字典项逻辑删除与恢复

**缺口已核实，以下为 D4 方案，未获平台建设授权。** [指南](../../../platform-parent/docs/guides/l2/settings.md#字典用于表单选择和历史展示)、[管理接口][manage]和[动作枚举][actions]均无删除。[项表][sql]的 `enabled` 只接受 0 和 1。现有[分页与更新][items]会列出停用项，也能再次启用。只用停用无法区分「暂不可选」和「从日常管理移除」。前端藏行会造成计数、翻页和其他调用方不一致。另建 L3 删除清单还要补齐跨表分页、防止旁路启用和客户升级同步，不能满足所有入口。**不改分类生命周期，不查跨业务引用，不越权读写 L2 表。**

1. **L2 管项和状态。** 候选只在 `settings_dictionary_item` 增一个默认 0 的 `deleted` 标记（0/1，删除必为停用），保留原行、同域父约束和原唯一码。原数据均为未删除，不能把原停用项迁成已删除。类型没有该字段。禁止拿说明、顺序或特殊名称存状态。不预建新索引，先验证父下分页、有效项和删除项分布。不改分类、其他项或客户业务记录。
2. **最小接口。** 建议给管理能力增加上表三个明确动作，可用扩展子接口，保留原接口、查询方法和既有 DTO，旧自定义实现不被强迫新增抽象方法。两次写都收 `scope, dictionaryId, itemId, expectedVersion`，返回实际父、项 ID、项码、版本和目标状态，供 L3 留痕。查询按域、父与页返回原项摘要。复用原 SPI 字段，新增动作须复核旧枚举分支、客户授权白名单和替换实现。缺支持时明确不开放依赖该能力的版本，禁止降级成停用。
3. **事务与冲突。** 先按[现有同步顺序](#并发与生效时点)取得协调和可信身份。L2 在同源 REQUIRED 内核域、真实父、项和授权，复用项行锁与预期版本，仅 `未删除且项自身停用 → 已删除且停用` 或反向恢复，条件更新恰一行，版本加一、维护修改人和时间。分类停用不能代替项停用。旧版本、并发启用或重复操作不得二次成功。普通编辑、启停也校验未删除，删除项不可直接复活。恢复不查整类有效列表，另行启用才走容量和重名核对。
4. **读写一致。** 日常分页和计数在同一查询范围排除删除项，普通详情按缺失处理，独立受权视图只读已删除项。有效选项与 `isItemAvailable` 都不能命中，父类重启也不例外。其他消费者的历史解析仍按原独立授权返回保留的原项（自身停用），不作为有效性或可恢复资格证明。WP04 的旧单不依赖这个方法。新组合涉及管理读范围变化，须在公共契约明确并复验。
5. **删除记录。** 恢复会覆盖行上最后修改人和时间。为保留每次删除，建议 L3 在同一个事务通过[既有 Audit](../../../platform-parent/docs/guides/l2/audit.md#商品调价与事务)追加删除、恢复成功事实，含可信人和时间、域、父与项 ID、稳定编码、动作、前后版本和状态。扩展现有[唯一审计策略][audit]，只允许本请求的准确 APPEND，写入失败整笔回滚，不开放通用审计查询。留存遵循批准的保全要求。前端「已删除项」只查当前删除态，并非审计流水。平台不依赖客户 Audit，不新增事件表或独立回执。
6. **交付与回退。** L2 负责配套 API、Starter、结构检查、完整 SQL 和旧版本适用增量。核对[启动检查][schema]对附加列的处理。旧程序可能接受有默认值的新列，却仍能列出删除项或尝试修改。切换前停旧写者，禁止混用不理解删除的旧读写端、替换服务或跨实例写。上线前在副本验证，回退按同一恢复点处理。已产生删除或恢复时先保全新数据和审计，不直接回滚旧程序或丢弃标记。

可跨客户复用字典项的逻辑删除、原项恢复和授权规则，其他客户可免写屏蔽表和分页补偿。代价是一次公共接口与数据升级、旧客户兼容复验。若放弃恢复也要区分停用与删除，且仍须能处理唯一专用码误删。禁止删除专用项或只允许未使用项删除都会缩减已确认范围，不能当作默认替代。
### 失败与继续办理

[现有 Advice](../../server/src/main/java/com/platform/reference/administration/AdministrationWebAdvice.java)按包和路径限制输入，[前端反馈](../../web/src/api/feedback.ts)按端点和错误白名单处理。新增管理包必须纳入范围或放在当前覆盖的管理子包。显式补齐 [Settings 错误][errors] 到 HTTP 和页面的对应关系。下表保留完整前缀 `SETTINGS_` 的后半段，`REFERENCE_` 为 L3 候选码。可公开消息和追踪号进响应，禁止透出内部异常和请求原文。

| 情形 | 候选响应或结果 | 页面及恢复 |
| --- | --- | --- |
| 认证失效、无权、域不符 | 401 由现有认证处理。403 ACCESS_DENIED / INVALID_SCOPE / INELIGIBLE | 收回按钮及无权数据，刷新权限或联系授权人。写结果仍不明确时先查证 |
| 输入不合规、保留码误用 | 400 INVALID_INPUT 或业务校验 | 逐字段标出格式、名称、用途错误，保留有权输入 |
| 重码、旧版本、父状态变化、重名 | 409 CODE_CONFLICT / VERSION_CONFLICT，或 `REFERENCE_PARENT_CHANGED / REFERENCE_OPTION_NAME_CONFLICT` | 新增按原分类和码核对。编辑重新取真实对象作对照，明确重载后才可基于新版本提交。不能悄悄替换版本重试 |
| 资源缺失或已从日常目录移除 | 获准解析后 404 DICTIONARY_NOT_FOUND / ITEM_NOT_FOUND。授权无法成立先拒绝 | 管理页刷新父类，业务缺类通知管理员核初始化。普通查询不泄露删除细节。删除态不符或仍启用，D4 建议 409，刷新原项或已删除视图 |
| 父停、空集、超限 | 409 DICTIONARY_DISABLED，成功 `[]`，409 OPTIONS_LIMIT_EXCEEDED | 分别提示整类停用、没有有效原因、超过上限。业务禁止提交，维护仍走分页。空集也可能来自业务过滤，应提示缺哪个用途 |
| 已选项停用、删除或改名 | 提交 409 `REFERENCE_REASON_UNAVAILABLE / REFERENCE_REASON_RENAMED` | 只在仍有权且同码有效时提示新名，不可用时不泄露隐藏名称。保留原输入。未登记批复可重新选择，已保存批复只能核实原码续办 |
| 授权源或存储异常 | 503 AUTHORITY_FAILURE / STORAGE_FAILURE。已知失败和结果未知分别处理 | 读取可重试，不返回空列表掩盖故障。超时、断网、提交异常、响应缺损均不能断言回滚。写按钮防连击，无自动重发 |

例如已选原因仍有权读取且仅名称变化，提交接口可返回以下 409。只对已知端点、状态、业务码和字段类型同时匹配的响应显示当前名称，按纯文本渲染。名称取自本次读取，不另发一次查名请求。用户点「重新读取原因」才刷新可选列表，再提交仍重核。

```json
{"code":"REFERENCE_REASON_RENAMED","message":"原因已改名，本次未办理。","data":{"reasonCode":"COUNT_GAIN","currentName":"复点确认多出"},"traceId":"example-02"}
```

写入查回以当前权限为前提。分类按类型码查，项按父类与项码查，已有 ID 查详情核版本、值与状态。删除和恢复还需有权人核两种列表及留存事件，日常列表查无不能当成成功。版本相同、跳号、值已相同或暂未查到都不能单独证明这次请求归属或已回滚。原请求仍在途时，先等待并重查，仍不明交运维按追踪号及已提交记录核实。同码新增至多成功一次，跨人同版本两次实际变更只允许一次。禁止自动换码或提版本再次发送。库存按 [D03 原单查回](../../库存专项需求/技术设计/inventory-operations.md#d03-单次提交与原单查回)，先核已有办理结果，已有成功不以现在的名称再做一笔。

## 并发与生效时点

```mermaid
sequenceDiagram
    participant U as 李青
    participant C as L3 同步业务入口
    participant M as 管理员
    participant S as L2 Settings
    participant A as L2 Audit
    participant B as 业务主库
    U->>C: 打开有权的盘点单
    C->>S: getOptions 按核实方向取一次
    S-->>C: 启用的 code、name、sortOrder
    C-->>U: 按实际用途提供选项
    M->>C: 同一实例提交改名、停用或删除
    C->>S: 维护事务，核版本、权限和结果
    opt 项删除或恢复（待批准）
        C->>A: 同事务追加该项变更，失败则回滚
        A->>B: 写入本次删除或恢复记录
    end
    C->>B: 成功后提交，再释放写协调
    U->>C: 提交项码和页面所见名称
    C->>C: 先取得写协调，再认证、开始事务、核实际资格和批复
    C->>S: 在本次事务重读一次有效列表
    alt 缺失、不可用或名称不同
        C->>B: 撤销本次写入，保留已存事实
        C-->>U: 明确提示，尚未登记可重选，已有批复须按原码续办
    else 同码同名且业务约束满足
        C->>B: 用服务端名称写批复或记账，必要绑定、审计同事务
        C-->>U: 提交后返回原业务编号和结果
    end
```

1. 有 Authorization 头的同步请求在 Bearer 在线认证前进入同一公平读写锁，GET/HEAD/OPTIONS 共享，其他方法排他。事务、业务授权及读视图均在取得协调后开始，提交或回滚完成后才释放。已进入的记账先完成，管理变更随后才生效，旧名快照仍正确。维护先提交，后入的记账看到新值。不能在只读请求里写，不能跨线程延后生效，运维或初始化也须同一入口或停写独占。
2. 该条件只覆盖本实例受控写者。资格检查受真实权威源和事务可见性限制，不承诺任意外部撤权瞬时打断在途事务。不得把同步锁当数据库全局锁。多实例、直连写、异步、读副本或缩小现有协调窗口前，先证明共用顺序。不成立时停止开放相关提交。按 [G2](../../库存专项需求/技术设计/inventory-dependencies.md#平台缺口与商业复用) 重评最小 L2 能力，候选为同源活动事务按域、类型、项授权并按父后子锁定当前有效码名至提交，管理同序。避免破坏既有消费者。仅多读一次无法阻止读后停用，外部身份源仍需另决撤权语义。
3. 本轮不改变授权规则。`COST-10/11` 仍由原待办承接。库存按 C9 的锁与业务防重先复核真实仓品、盘点、有效原亏和批复等，在**每个实际生效点**重读一次原因。分开保存和记账各一次，合办共用一次。公开接口未返回选项版本，改名再改回且码、当前名称及业务含义都相同可办理。不承诺发现期间所有短暂开关变化。要求对任何中间变更都报错将需要不同契约。

### 盘点单上的原因选择

[库存原型](../../库存专项需求/库存台账联动原型/库存台账交互原型.html)的 `pdRe / pdReOk` 在复点时按当时账面算差额，`adjustForm / apply` 在登记批复时看有效来源、批准数和已存批复。[文字评审稿](../../库存专项需求/库存台账交互评审/库存台账交互原型-评审稿.md#找回盘点入口)还保留「原来未关联，后来确认是找回」入口。不能把同一方向的数量档位做成不同原因组。

| 方案 | 适合什么情况 | 限制与结论 |
| --- | --- | --- |
| 一律展示全部有效盘盈原因，选找回再关联 | 未关联的普通盘点有多种可能，能在登记时补选真实来源 | 无有效原亏仍给找回、已有找回批复还让换普通项，会导致误选或提交被拒。仅在尚未确定性质且存在有效候选时给两种选择 |
| 一律预先分普通与找回，分别筛选 | 已从原亏发起、来源和核准性质已确定时，直接显示专用项和原单 | 普通盘点后来确认找回时，如果必须重开盘点或增加分类步骤，会丢失原操作入口 |
| **推荐随原单事实呈现** | [PRD 选法](PRD-数据字典.md#找回和历史查阅)。方向来自剩余差额，普通盘点尚待辨认时允许选专用项后必选原亏，已知性质或已存批复就收窄 | 复用来源候选与既有批复，无新增业务状态。须区分「可关联」与「已确认」，候选非空不自动当找回。无合格来源时不能把已知找回改记普通 |

复点试算只读当时账面。原型的批准量来自样例，正式录入仍按原件校验。PD-009 在 20 件时复点 19，正常发出 5 后当前 15，仍只调短缺 1。PD-018 两次批复分别核 2 件和 1 件，不能把「多出 3 件」直接当作一个批准数。示例单提供「原盘亏带入」和「普通盘点」两个起点，保存批复后不能切换来源。正式业务根据单据和批复判定，不增操作步骤。[库存推演](../../库存专项需求/技术设计/inventory-review.md)

### 独立消费与后续交接

沿用 [Q5、C9 候选](../../库存专项需求/技术设计/inventory-operations.md)。未来 `GET /api/inventory/counts/918/reasons` 由服务端按真实资源取类型。WP04 用前述受权示例验证同一 Java 调用 `getOptions(SettingsScope.GLOBAL, "inventory.adjust.gain")`。下面只展示普通盘点尚未关联、已有合格候选时的选项和选定找回后的请求片段，未定义额外的生产端点。

```json
{
  "options": [
    {"code":"COUNT_GAIN","name":"清点盘盈","kind":"普通盘盈"},
    {"code":"LOSS_RECOVERY","name":"原盘亏物料找回","kind":"找回","requiresSource":true}
  ],
  "submitExample": {
    "reasonCode":"LOSS_RECOVERY","seenName":"原盘亏物料找回",
    "sourceCountId":"912","approvedQty":"2"
  }
}
```

- 按真实类型精确匹配唯一项码，用 `seenName` 比对所见，不信任客户端名称、类别、原亏归属或上限。取服务端返回值写快照。批复原件、批准人、时间和依据沿库存规则留存。批复既存，记账时核同码、真实来源和批准内容。仅改称呼须明确看过新名再提交。暂时不可用不抹去批复和冻结。
- 已入账的原亏用原调整事实识别。实际找回需同仓品、有效来源和批准余量，不能只凭盘点号或把专用项改名绕过。统计按真实关联和记账性质，不按中文名称或字典顺序。未记账解冻、更正不借用普通原因代办。T06 负责数量、版本、业务幂等、凭据及必记审计同事务。
- 保存批复后原项停用或删除，原单仍待处理。通知主管和管理员，由有权人核对已删除视图、恢复原项到停用，再独立启用。仍停用的分类需复核后另启。主管核实批准仍适用，办理人按原码、当前有效名称、原亏和实际余量再提交。无法恢复或原批复不适用则留据重核，另批也不能绕过找回专用项，未解决前保留跟进与限制。
- 历史只读已授权的批复、流水及真实关联，按各自生效点标注。缺快照交主管核原件，禁止以当前字典填空。查阅不因改名、停用、删除或字典读取故障而丢单。历史资源授权仍须成立。

## 查询与实际成本

**管理与业务两条路径。** 管理查询只有 `scope` 或 `scope + dictionaryId`，不能伪传 keyword 和 enabled。页面初始各取 20，用户主动查找才按[PRD 的批次](PRD-数据字典.md#管理员查找和维护)筛选。已取得该范围完整数据且仍是当前页面结果时可就地过滤，否则按 100 条一批读取，用当前响应的 totalItems 标清范围。遵守实际 Web 和 MyBatis 的较小页限，若上限调低，用真实批长连续编号。结果无跨页一致快照，切类或改筛选取消旧请求，迟到响应不能覆盖新分类。保存后按返回码和版本反馈，刷新受影响页，移出时标明如何按码查找，不能靠遍历全库跳转。

业务使用完整的 `getOptions`。同域父表左连启用子项，按 `sort_order,id` 升序取最多 1,001 行探测。1,000 项合法，第 1,001 项使本次整体失败。不能用 20 条管理页代替业务列表。只在核全类权限后按业务事实筛可选用途。页面选项可检索，提交重新判定，跨请求不缓存。

| 场景 | Settings 公共服务调用 | 按默认实现推算的 Settings 表 SQL | 哪些工作不能混算 |
| --- | --- | --- | --- |
| 管理初屏，两张非空列表 | 类页、所选类项页各 1 次 | 常规 count 和取页各一对，项页先取父，约 2 + 3 = 5 条 | 空页、实际分页插件可能改变条数。切类只查一次项页，不按每类查子项或计数 |
| 启用分类下新增项 | 核父、createItem、核有效列表各 1 次 | 父详情 1 + 平台读父和插入 2 + 有效列表 1，约 4 条 | 表单回显可用结果，列表刷新另计。平台对真实父的核对不可用页面值代替 |
| 改启用项名称，确有变化 | 核父、updateItem、核有效列表各 1 次 | 1 +（读父、锁项、更新、锁定回读）4 + 1，约 6 条 | 无变化跳过更新、回读和有效列表。若选逐次审计，前值和审计成本另计 |
| 单次开单与合办 | 打开和提交各 1 次 `getOptions` | 各 1 条关联查询。分开保存后再记账多 1 次提交读取 | 不逐项调可用性，也不在提交时再查历史。列表大小仍影响传输与内存 |
| 删除或恢复（D4 候选） | 各 1 次管理写，另有 1 次 Audit 追加 | 尚无实现，不报 SQL 条数 | 已删除视图按需读取。删除与恢复不逐单检查引用，也不重读有效项 |
| 历史已有快照 | 列表和详情均 0 次 | 0 条 Settings SQL | T06 原单、本页摘要和业务授权仍需核算 |

依据 [分页与更新源码][store]、[管理实现][impl]和[选项查询][lookup]。**以上均为路径估算。** 以新增项为例，外部一次 POST 经在线会话、L1 身份、L3 服务、三个 Settings 调用及各自的授权判定，检查通过才提交。服务次数、策略回调数、权限底层 SQL 和总 SQL 分别记录。三次回调用途为管理读、写实际父与项、内部核结果，不能直接假设每次查权为一条 SQL。先复用同次返回值，再用实施证据判断能否合并。不可按行查权，不能因已看过菜单跳过提交授权。

单实例写请求串行，慢查询也可能延长维护、撤权等待。Hikari 当前取连接超时 1,000 ms、校验超时 500 ms，均非操作时限。核代表性目录、1,000 项、慢读与撤权交错下的 SQL、锁等待、连接占用及实际响应。无实测吞吐或时延承诺。未发现需要额外缓存、分布式锁或连接池调整的依据。

## 安装与升级

**SD01 与 SQL02 接入更新。** [Settings V2](../../../platform-parent/docs/guides/l2/settings.md#停用与删除字典项)保留独立 `ITEM_DELETE`、先停项后删除、终态不恢复、同码新建使用新 ID。新增项在原分类读取时加锁。初评中的恢复和永久留码方案已被取代。对新选用核当前项的 ID、码、名称和有效性，已生效且仍有效的批复按原快照续办，执行时核当前业务条件与权限。平台[整改结果](../../../platform-parent/docs/governance/archive/sd01/rectify/README.md)待负责人复核，实际组合及业务接入仍待验证。

### 支持边界

[平台交付规则](../../../global-specification/engineering/sql-management.md#提取与执行)允许已有 MySQL 8.4 库首次引入 Settings 时直接使用 [Starter 原件][sql]。GAP-L2-INSTALL 源于原先的适用范围限制。[SQL 专项](../evidence/sql-delivery/README.md)已验证同一份原件在空库和带数据的库得到相同结构。未把 Settings 加入参考应用，也未建 WP04 的权限和原因。

| 客户起点 | 实施时交付和核对 | 例外与恢复 |
| --- | --- | --- |
| 全新安装 | 按[参考流程](../t04-deployment.md)更新为六个模块。核同批 BOM、POM、包内依赖及导出摘要。`install` 提取的所选模块最终版 → L3 完整结构 → 首次开户 → 获批 DBA 执行配套初始化。仅加三张 Settings 表时共 30 张。开户显式关闭 Settings 等无关能力，核后锁开户账号、收临时权 | 当前 [V002](../../sql/initialization/V002__init_system_permissions.sql) 只有 28 项。新版本若采纳 D2，初始化、角色、委派与敏感策略及服务全集一起适配至 31 项。错版或缺件停止，部分 DDL 不重放 |
| 老客户首次增加 | 参考应用用已完成 UX-R3 的五模块版本作升级样本，早期版本按[原分段说明](../../sql/upgrade/README.md)处理。客户以自己的交付及实际库为准。已核清其余模块版本后，停写排空、备份，以 `upgrade --baseline 成功清单 --add settings` 取新增模块完整 SQL 及已有模块实际增量，另配运行授权和本次客户增量，不建其他表、不开户、不跑原 V001/V002 | 核实从未安装、依赖满足、无同名对象。曾装、来源不清、部分失败或定制冲突时先查明差异。中断核对已生效 DDL，按一致备份恢复或前向修复 |
| 已有 Settings | 核版本、现有分类和业务权限，仅交付适用增量。V0 依次执行 `V1__dictionary_item_delete.sql` 与 `V2__allow_logical_delete.sql`，V1 只执行 V2。核旧行、原停用项和已删历史保留。无结构变化不交付建表 SQL | 保留客户改名、停用、历史及原授权。冲突交业务负责人处理，不能覆盖客户设置 |

### GAP-L2-INSTALL 的最小交付约定

1. **限定获权对象。** 依[Permission 部署边界](../../../platform-parent/docs/guides/l2/permission.md)核部署主体、实际获批角色及受影响人员。若 D2 获批，参考应用存量只补三项定义、对应策略和获批的必要绑定。用稳定码及准确作用域，保留写锁、同一事务、必要审计，确保目标唯一且写入数符合预期，首错回滚。不按角色名猜 ID，不自动扩大普通角色或覆盖撤权。普通委派走 grant-v1。
2. **核接线与运行。** 依 [Settings 指南](../../../platform-parent/docs/guides/l2/settings.md)仅追加三表 SELECT、INSERT、UPDATE，逻辑删除不要求 DELETE 权限。启动只读核验，`spring.sql.init.mode=never`。用实际组合更新检查清单，保留原登记表列权和拒绝用例。[原首用 SQL](../../sql/upgrade/UXR3__review_grant_labels.sql)校验五模块 27 表，不能套到新组合。检验 SPI 缺失或重复、未完授权仍可查办、业务使用和历史权限。
3. **用两条路径对照。** 核目标结构、约束、配置、初始项和权限。逐项比对原账号、策略、授权、仓范围、业务数据与审计。旧程序按 28 项核验，禁止改了目录直接切回。放行前失败按同一恢复点恢复应用、授权、配置和数据库后复验。已有新写入则先保全数据、核实后续变更再恢复。WP04 收口前须用实际组合演练。

### 原因初始化

交付人员在限定窗口内使用经授权的正常管理入口。按 [候选清单](PRD-数据字典.md#候选原因) 先核整份类型和项，按稳定码精确匹配，核到分页末尾，固定上限不得当作查无。D4 需有权人员连同已删除项核对，避免误将保留码当作缺项。不为部署人员普授删除权。不需要启动任务、发布脚本直填 Settings 表或另建初始化登记表。

- 新库先建父再建项。两类五项全缺时，若清单获准，对应 2 + 5 次管理创建，分次提交。按实际返回的父 ID 建子，检查顺序和生效范围。使用授权结果核两方向和找回专用项。整体验清前不开业务。
- 同码同内容跳过。已有同码异义、手工改名、排序差异、停用、删除、已有自定义项或保留名冲突均保留原值，列出差异交业务负责人确认。已确认应保留的客户定制记入交付记录，不反复要求还原模板。缺失项须证实未建才补。已删除项不可自动重建、恢复或改码，专用项缺失须先处理，不能开放找回。
- 中断后核已成功项和未明请求，重查同码后只续缺口。并发抢建由唯一键拒绝，复查内容和用途，不吞冲突。不得自动启用或自动更新客户已有项。后续新增模板原因也走受控差异核对。升级不改写已有业务记录里的名称快照。

## 方案取舍与风险

### 去掉这一步会怎样

| 基线要求 | 更简单的候选及具体缺口 | 推荐及新增代价 | 对一线、复用和延期的判断 |
| --- | --- | --- | --- |
| 客户能维护普通原因，还能正确追溯找回 | 代码写死五项导致每客户改词发版。一个分类按名称判断，改「原亏补回」就可能当普通盘盈 | 两个类型、一个专用码，库存表单按真实原亏校验。增加一次性配置，两类内容各自维护 | 同等业务范围，前线不填方向。审批、来源与数量仍在 L3，L0–L2 不接受库存专属分支 |
| 新选必须有效，旧单按原义解释 | `isItemAvailable` 只有布尔值，分两次取值存在时点差。只存码会让旧单随改名变 | 每个生效点一次完整有效读取，服务端留当时名称。成本随类大小和真实记录增长 | 一次即可判断资格与名称。无需全量字典变更历史、备用表或缓存。仅有布尔需求的其他业务仍可用单项方法 |
| 管理员不误发、不互相覆盖 | 单靠项版本不能识别父停用期间整理后被人先启用。仅靠码唯一不能挡住同名两项、超量令整类失效 | 比对所见父开关，必要时同事务核一个有效列表。必要读写成本见上。无需级联开关、数百次更新或审批流 | 同名和超量在维护端阻止，避免把核对转给每个仓管员。低频含义争议由主管确认，库存按既有性质与来源校验 |
| 分类与项可找全 | 只过滤当前页会漏项。全库一次拉完增加耗时和越权风险 | 普通分页，主动查找分批，管理大目录需多点一次或多次继续。业务选项必须完整 | 当前规模是待核假设。若实证高频跨批或要一次查全，先评估 L2 新增可选的名称/码/状态分页，按域和真实父授权并返回匹配总数。保留旧签名，增加索引、契约和兼容测试，暂缓 |
| 防重和恢复 | 只禁用按钮挡不住两个窗口。为每次维护建受理记录又增加第二事务、权限及处置成本 | 设置唯一键、版本、显式目标和原对象查回。不能提供跨人逐请求归因，疑难时查证 | 未确认逐请求办理史的业务价值，不扩展 grant-v1。若客户确需逐次证据，评估 D3。库存仍按自身 D03 |
| 客户持续增装 | 重建整库会连带迁移 IAM 和历史，另写一套同构脚本还要同步维护 | 首次加装直接取该模块完整原件，客户只写实际差异。存量升级仍需核基线、授权和恢复 | Settings 与 File 已共用交付方式。无需 L1 迁移平台、额外增装程序或兼容矩阵 |

手填任意原因、让管理员代办或省略存量升级都会损失业务能力。L0、L1 及模块增装方式沿用。L2 只建议补 D4，不为分类增加删除、通用引用追踪、版本回放、独立回执或额外缓存。

| 风险性质 | 触发与影响 | 保障、剩余问题与最迟节点 |
| --- | --- | --- |
| 阻塞完整范围 | 当前 Settings 不能区分停用和删除，专用项误删可能卡住在途批复 | D4 待业务与平台决定。接口、兼容、审计及增量验证通过前，不能交付删除和恢复，也不能宣布完整 WP04 可用 |
| 交付方式已验证，应用组合待证 | 套用旧版固定表数、权限全集或漏关开户能力，会导致核验失败或误授权 | 交付方式见 E。核准客户起点，WP04 收口前验证两个入口、权限迁移及恢复 |
| 有条件可行，边界变更会推翻 | 同类仅部分项可见或多入口写，可能泄露或使用旧值 | D2/D3 必须确认完整类型可读与单实例顺序。失去条件前重评 G2，不得宣称无条件成立 |
| 高影响，有成熟处理 | 误把改名当找回依据、撤权、并发修改、重复写、审计失败 | 码与事实分开、核对版本、唯一约束、同源回滚和实际资源授权。WP04 验证下表，库存真实记账由 T06 复核。后果严重不等于实现困难 |
| 局部实现及使用成本 | 批次检索、长名称、排序并列、迟到响应以及连接等待 | 先验小目录和容量边界，查无与未查全分开。实施期核真实参数，按结果调整。无依据不新增搜索服务 |

## 验收场景

下表为后续可观察的判据，承接 [V-A、V-B、V-E](../../库存专项需求/技术设计/inventory-dependencies.md#最小验证清单)。**没有执行工程验收。** 「本轮」列只说明查到的现状或静态样例。原型中的权限、两人操作和故障都由本地状态模拟。

| 视角与前置 | 操作 → 接口、授权及数据 | 通过标准与恢复 | 本轮 / 后续 |
| --- | --- | --- | --- |
| 管理员有查看和维护权，分类或项跨页 | 查找、清空、切类，分页读后按码新增分类和项，修改说明及顺序，尝试改码和换父 | 同值按 ID，编码和父不可改。新分类不自动进业务。名称与编码不夹说明，空说明为「—」，无自动用途标签。101 条时第一批无匹配可继续找到末条。迟到结果不串类 | 本地增改、顺序、筛选。跨批和 API 待验 |
| 已有盘盈类，普通项与专用项同在 | 新增 PACK_SURPLUS，模拟仓管员选用。尝试保留码变体、专用原名、重名 | 新增后普通可选，错误拒绝且原项无损。改专用名后仍要实际来源，不能把普通项伪作找回 | 本地已试主要交互，实库与资源伪报待验 |
| 管理员甲乙同取版本 1 | 甲改资料，乙保存旧版、双击、同码抢建、同版本无变化、模拟丢响应 | 真变化一次、版本 2。陈旧拒绝，即使新内容相同。无变化版本不增。保留草稿核最新，未知先查原码。检查数据库行和审计 | 本地模拟冲突和重码。并发、丢响应及提交待验 |
| 子项一开一关，管理员整理分类 | 停父，停用期间维护，再恢复。另试编辑子项期间父先恢复 | 停父不逐项写，恢复后只出现自身启用项。父状态与所见不同须核对。若恢复后重名或越限则整笔回滚，仍可整理 | 本地已试父子保留、恢复分类和改项同时发生。实库交错与回滚待验 |
| 受权经办人无管理权，另有只读、越界和撤权身份 | 读管理及总数、选用、查历史、提交，篡改父 ID、主体、范围和方向。分别撤去动作及仓范围再试 | 能选不能据此记账。查看、写入和历史分别拒绝，无跨域泄露或越权写。来源故障与无权不同。原单交有权同事续办 | 原型分权。WP04 用隔离真实身份，T06 查真实单据 |
| 有效项 0/1/1,000/1,001，分类缺失或停用 | 对管理分页和整类业务读取分别验证，含直接用获准夹具预置超限及从 1,000 再新增 | 有效千条全可选，超限整体失败。维护增至超限回滚，存量超限可停用修复。空、缺、停、授权与故障有各自提示 | 本地模拟空缺超限及故障。真实边界待验 |
| 仓管员已选原因或已保存批复 | 管理先改名、停项、删项、停类或过账先提交。分别验证组合保存和分开办理，在提交后段注入失败 | 先后顺序可证，不得用已失效的旧名继续办理。失败保留数量、依据、原批复和责任。重选不覆盖原批复，查证不重复记账。已写数据与必记审计同退 | 本地重选和恢复。WP04 查事务时序，T06 实证记账 |
| 分类为空、项自身启用或停用，分别有维护权、删除权 | 尝试删分类。停父后尝试删仍启用的项。维护人停项，删除人取消再确认删除已使用项。改父 ID、跨域、旧版本、并发启用、临时撤权 | 分类无删除入口和能力。停父不代停项。维护者无权删除，删除者无权启停。仅本域本父停用项成功一次，日常列表、计数、详情和选用同步排除。普通账户不能查删除清单 | 本地模拟分权和列表。真实 API、并发、清单总数待 D4 |
| PD-018 已保存找回批复，专用项随后被删 | 试普通项替代、重建原码、按原批复过账。恢复为停用、另行启用，重核来源与量。对删除和恢复分别注入 Audit 失败 | 同码不可复建。拒绝替代，待调整与原据保留。仅恢复仍不可选，再启用后原项 ID 与码不变。删除与恢复各留一次记录，失败状态和审计同退 | 恢复为建议。样例演示续办，真实留痕、事务和 T06 原单待验 |
| 同一普通性质不同批准数，有或没有可关联的原亏 | 复点试填空、0、相符、正负差，另按批准 1 件与 2 件读选项。普通盘点核实找回时选专用码后关联，缺来源试提交。原亏发起时核预填 | 试算不写账，数量不筛选原因。无有效原亏不得选找回，未关联不写。无权限的原亏不得展示。明确普通项不带来源 | 本地已试差额、同性质不同数量、原亏带入、后选关联、缺来源拒绝和盘亏。真实来源与范围待 T06 |
| 历史人有原单权限 | PD-006 原因改名、停用或删除后查列表和详情，停掉字典读取，另撤历史原因权或仓权限 | 旧名、编码和关联不动，批复和记账两次名称可辨。无原因权不露名称与码，无仓权拒绝。Settings 调用为零 | 本地旧名和权限。实际查询、真实记录待 T06、T07 |
| 东仓原亏 3，另批找回 2、普通盘盈 1 | 先保存找回批复，改专用名，核同码记账后再普通入账。重用同一批复分项，另试无源、错仓品、超过余量、未扣账 | 17 → 19 → 20，原亏 3、找回 2、余 1、普通 1、实际增加 3。两端只计一次。错误不写，未扣只重核解除相应限制 | 本地走通两笔数量、拒绝复用 P-018-A。来源、锁、上限与统计待 T06 实证 |
| 客户部署人员有同批独立制品 | 按新库和已批准旧库副本分别验证，缺或重复 SPI、误装开户能力、错结构、权限残缺、部分 DDL/DML、初始化中断、保留码和新旧程序混用 | 必要条件不满足时拒绝启动或切换。备份可恢复，旧数据和原授权可对账，原停用、已删除、客户自定义及原授权不被覆盖。两路径终态相容，开户不扩大权限 | 已验模块原件和存量数据保护。WP04 实际应用、权限、初始化与恢复待验 |

**实施先后。** D1–D4 待确认。平台另获授权后先验证 D4 的同域约束、删除与恢复、消费者兼容和结构升级。L3 另获实施授权后，先核获准交付原件、同批实际消费、启动和升级副本。再接 SPI、权限策略、真实事务和失败路径，接管理页和初始化，完成受权示例、真实浏览器和新旧路径的组合证据。按实际授权和差异重新作 EV 分级，涉及共享授权与升级不能沿用本轮文档等级。对照交付清单提交负责人验收收口。WP04 交接版本、码表、有效性与错误语义、权限、部署约束和验证结果后，才可定稿库存详细设计。T07 按实际单据复验，不替代开放前验证。

### 本轮核对范围

原设计与本轮修订的实测范围、浏览器版本和样例分见[截图索引](../evidence/wp04/README.md)。本轮按 V1 核对契约、静态原型、文档与库存基线。模拟不证明 API、真实授权、审计或数据库行为。未连接服务，未执行构建、数据库操作、部署、压力测试、独立 PoC 或正式验收。

[manage]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/service/DictionaryManagementService.java
[impl]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/service/DefaultDictionaryManagementServiceImpl.java
[store]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/store/DictionaryStore.java
[query]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/service/SettingsQueryService.java
[reads]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/service/DictionaryReads.java
[lookup]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/mapper/SettingsDictionaryLookupMapper.java
[authreq]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/dto/SettingsAuthorizationRequest.java
[access]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/service/SettingsAccess.java
[runtime]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/configuration/SettingsRuntimeConfiguration.java
[authz]: ../../server/src/main/java/com/platform/reference/iam/authorization/ManagementAuthorization.java
[audit]: ../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseAuditAuthorizationExtServiceImpl.java
[filter]: ../../server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java
[commands]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/command/
[errors]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/error/SettingsErrorCode.java
[sql]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/resources/db/platform/settings/settings_latest_V2.sql
[actions]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/enums/SettingsAction.java
[items]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/mapper/SettingsDictionaryItemMapper.java
[schema]: ../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/store/SettingsSchemaValidator.java
