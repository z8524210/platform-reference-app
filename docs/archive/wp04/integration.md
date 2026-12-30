# WP04 数据字典接入与基础管理 · 技术接入设计（历史归档）

> **历史稿 · 2026-12-30 已取消**　仅供追溯。文中的待决事项、实施建议与库存依赖已失效。见[归档入口](README.md)与[当前路线](../../roadmap.md#库存建设顺序)。

2026-12-30　设计修订稿，待负责人评审　｜　[PRD 与文字原型](PRD-数据字典.md)　[联动原型](prototype.html)　[决策](#负责人决策)　[验收场景](#验收场景)

**结论。** 在单企业、单同步实例、同一权威主库的条件下，现有 Settings 已能支撑字典管理、终态删除和新选校验。L3 接入页面、权限、初始化和业务消费即可。未存选择按当前项核实，仍有效的批复和旧单按原快照解释。无需再建平台删除接口、第二套字典或恢复流程。参考应用仍是五模块，未开始 WP04 工程实施。

## 负责人决策

[负责人已决定](../../status.md#wp04-已取消)的 D4 由 SD01 实现。分类无删除操作，项须单独停用再独立授权删除，已用也可删，终态不可恢复。同码可再建，使用新 ID。[库存依赖 E](../../../库存专项需求/技术设计/inventory-dependencies.md#负责人决策)的存量增装路径已明确，GAP-L2-INSTALL 已关闭。两项不再作为待决条件。

| 待确认事项与最迟节点 | 推荐方案 | 若改选，影响是什么 |
| --- | --- | --- |
| D1 业务负责人 · 设计定稿前 | 确认[两类五个候选码名和顺序](PRD-数据字典.md#候选原因)。企业共用。普通项启用即按业务范围可选，找回允许同义改名，按[业务来源](#盘点单上的原因选择)呈现。重名时补编码，固定性质另标 | 若企业不能靠名称和编码区分，可只限制**对应业务**的可选项重名。若需分仓词表、逐项准入或锁定专用名，须明确真实范围和责任，不能只在页面隐藏 |
| D2 应用与安全负责人 · 设计定稿前 | 查看、维护、删除三动作。维护或删除均搭配查看。新装建议只对首账户的系统管理员角色明列三项。两项写权强制敏感，初始不可委派。管理及业务各按整类授权，原单和历史另核 | 若需专员日常维护，按现行治理另配查看和维护，删除仍须明授。若某岗位只准读类内部分选项，现有全类查询不适用，先重评授权与查询粒度 |
| D3 应用与安全负责人 · 设计定稿前确认留痕深度，实施批准前确认选装与部署条件 | 删除记录由不可再编辑的原行、最后修改人和时间提供。普通维护沿用元数据和提交后日志。选装同批 Settings，保持受控同步入口 | 若需逐次独立审计或证明变更前后值，另选同事务 Audit，补充受权事件、必要前值和失败回滚验证。新增写入口或部署实例须先解决[一致性条件](#并发与生效时点) |

可提交设计及实施准备评审。上述选择未确认前不据此开放入口、配置权限或执行初始化。真实人员名单、交付时间、制品摘要和客户目录量级按交付批次核准。库存动作、仓范围、批复字段、凭据、必记成功审计及真实记账由 T06 接续。T07 按实际记录做组合验证。

## 现状与证据

本轮核对应用 `dev@e7aeba7`、平台 `prod-L2-20261202@98ebad3`、共用规范 `fddf031` 和开工时工作树，按[总纲](../../../../platform-parent/docs/governance/project-charter.md)、[公共契约](../../../../platform-parent/docs/architecture/public-contracts.md#settings-业务参数与数据字典)和[共用规范索引](../../../../global-specification/README.md)划分职责。当前使用本机 TD 1.2.2 修订 `TD-20261229-02`。跨仓链接用于核实，独立客户使用对应交付资料及公开服务。

| 能力 | 已有实现及依据 | 本次可复用到哪里 |
| --- | --- | --- |
| 制品与装配 | [服务 POM](../../../server/pom.xml)、[应用装配](../../status.md#现行制品基线)及[导出配置](../../../sql/export.properties)。Boot 3.5.16，Java 17 编译，BOM `0.2.0-SNAPSHOT` | SD01 复核批次两套实际应用 JAR 均仅含 User、Auth、Permission、Organization、Audit 五种 L2 Starter。Settings、File 未装配。跨批次不能仅靠 Maven 坐标认定同版 |
| 分类、字典项与版本 | [公共管理接口][manage]、[默认实现][impl]、[存储][store]、[项映射][items]。项有独立删除动作，限定域、父、版本和停用状态 | 直接复用。日常列表、详情、计数、编辑、启停均排除删除行。L3 不再二次过滤，也不增加恢复权或新表 |
| 选项与按码读取 | [查询契约][query]、[读取实现][reads]、[关联查询][lookup]。[DictionaryOption][option] 已有 `itemId` | `getOptions` 一次取得有效 ID、码、名和顺序。`isItemAvailable` 只回答当前码可否用。`findDictionaryItem` 取该码当前未删行，可含停用项，同码重建后可能是新行。两者都不能解释旧单 |
| 身份和记录 | [动作枚举][actions]、[授权请求][authreq]、[执行][access]、[现有 Permission 接线][authz]和[仓库 Audit 接线][audit] | L3 实现唯一授权 SPI，将真实动作和资源接到当前资格。平台没有盘点、仓范围和核准语义。现有应用 Audit 只接仓库范围变更 |
| 专项已有证据 | [SD01 删除与兼容](../../../../platform-parent/docs/governance/archive/sd01/README.md)、[整改与收口][sd]、[实测节选][verified]、[SQL02](../../../../platform-parent/docs/governance/archive/sql02/README.md) | 原批 Settings 独立客户、真实 MySQL、V2 双路径、跨版与增装提供平台依据。原 [T12 C10](../../../../platform-parent/docs/governance/archive/milestones.md)及[应用授权](../../evidence/wp01/README.md)只覆盖各自批次。仍需本应用六模块、真实新增权限和客户升级联验 |
| 库存业务 | [定稿入口](../../evidence/inventory-baseline/README.md)、[库存消费清单](../../../库存专项需求/技术设计/inventory-dependencies.md#调整原因与批复快照)和[已确认决定](../../status.md#wp04-已取消) | 沿用复点、原亏关联、普通盘盈、分笔批复和查回规则。库存演示用中文选项判断找回，仅取业务含义和数量作为样例。实际看稳定标识与原始事实 |

静态比对 SD01 整改复核批次 JDK 17 / 21 隔离仓的 `iam-candidate.json`、4 份 Settings API 与 Starter、2 份应用包。API 摘要分别以 `687454352f37`、`0a2b1901d6a4` 开头，Starter 为 `5f3d03a0740f`、`a05b2035bc4a`。两份 Starter 中的最终版及三份升级路径原件与当前源码逐字节一致。见[本次复核边界](#本轮核对范围)。

## 调用边界

```mermaid
flowchart LR
    UI["L3 管理页 / 业务表单"] --> Gate["L3 同步入口与在线身份"]
    Gate --> M["字典管理服务"]
    Gate --> B["受权消费示例 / 后续 T06"]
    M --> S["L2 Settings 管理与查询"]
    B -->|"仅新选和登记时"| S
    S --> D[("Settings 所有的三张表")]
    S -. "授权回调" .-> P["L3 Settings 授权策略"]
    P --> I["L2 Permission 和账户资格"]
    B --> R[("客户业务快照 · T06 实际落库")]
    B -. "T06 必记成功事实" .-> A["L2 Audit"]
    L1["L1 身份上下文、分页、事务接线"] --> Gate
    L1 --> S
    L0["L0 模型、错误与身份契约"] --> L1
```

箭头表示运行调用或提供支撑。L3 通过公开 SPI 实现授权，L2 无应用源码依赖。沿用模块化单体，业务与平台各管自己的数据。浏览器只调 L3 同源接口。服务在现有应用内增加字典 Controller、应用服务和授权实现，管理读写直接用 Settings，无本地持久层。库存服务按实际单据决定用途，直接调用查询 API，不走管理 HTTP、不造通用字典代理。

- **管理页**　沿用 [AccessContextController](../../../server/src/main/java/com/platform/reference/administration/AccessContextController.java) 的 `GET /api/auth/access-context` 和[受控导航](../../../web/src/api/access.ts)。建议 `DictionaryManagement` 为系统管理子项，顺序 70。同步[固定路由](../../../web/src/router/modules/home.ts)、[权限目录分组](../../../web/src/api/permissionDirectory.ts)与按钮。仿 [AdminList](../../../web/src/views/admin/AdminList.vue) 和 [Products](../../../web/src/views/admin/Products.vue) 的 Element Plus 列表、状态文字、弹窗和反馈。建议把新增分类放左栏标题旁，新增项紧邻右栏当前分类，窄屏上下排列。原全页按钮容易混淆归属，移位不增加动作或请求。说明取 description，空显示「—」。禁止按编码生成用途、业务接入或引用数量标签。原型的角色切换、演示条件、重置均不进入产品。
- **装配**　正常业务显式选装，保持 `platform.capability.settings.enabled=true`、`tenant-enabled=false`，一个非路由主数据源、同源 SpringManaged MyBatis 工厂、分页与拦截器、唯一 JDBC 管理器及其 `settingsTransactionManager` 同实例别名。提供唯一可信 `OperatorContext` 与 `SettingsAuthorizationExtService`。对照[运行接线][runtime]与[应用配置](../../../server/src/main/resources/application.yml)。无租户 SPI、替代实现和新增中间件。非 Web [首次开户](../../../server/src/main/java/com/platform/reference/iam/bootstrap/BootstrapCommand.java) 需加入关闭 Settings 的设置，核对实际生效，不能扩大开户权限。
- **选装代价**　需要交付三张表、授权策略、迁移与启动验证。已有 BOM 和组件治理可复用，避免让每个客户另写管理、版本、隔离和有效性查询。没有该需求的客户应成组裁去管理入口、消费者、Starter、授权、导出及部署选择。运行中缺失已选能力应明确拒绝开通。

## 权限与真实资源

### 管理动作与业务授权

[现有动作](../../../server/src/main/java/com/platform/reference/iam/authorization/ManagementPermissions.java)分 7 项查询、11 项业务写、10 项核心动作。[策略加载](../../../server/src/main/java/com/platform/reference/iam/authorization/PermissionPolicies.java)核对数量和全集。建议 `dictionary:read` 入 QUERIES，`dictionary:manage`、`dictionary:item:delete` 入 BUSINESS_WRITES（STATUS_MUTABLE 同集合），写动作强制敏感。若无其他变化，8 + 13 + 10 = 31，仍在[权限目录](../../architecture.md#wp03-权限配置与组织选择)的 100 项浏览器汇总范围内。目录、策略、前后端和部署同步核对。建议仅给获批角色必要绑定，删除显式分配，维护人员不自动取得，写权默认不可委派。新库按 [V002](../../../sql/initialization/V002__init_system_permissions.sql) 的首账户与全局 `system-admin` 准确绑定，不由角色名称推断权限。已有客户须先核准目标角色和受影响的现有成员，不能把新库建议套给存量账户。普通角色若需写权，按现行资格、策略和 [grant-v1](../../administration.md#授权办理与查证)核对保护范围、敏感动作和受影响账户。

| 入口及当前资格 | L3 判定 | Settings 实际授权对象 |
| --- | --- | --- |
| 菜单、管理列表和详情 | `dictionary:read`。无权不出真实菜单，直达也拒绝。无写权不显示对应按钮 | `DICTIONARY_MANAGE_READ`。分类分页无资源字段，授权 GLOBAL 全部日常分类与总数。项分页有实际分类码和 `dictionaryId`，含该类全部日常项和计数。详情带实际码与 ID |
| 新增、编辑、启停分类 | 查看＋维护 | `DICTIONARY_CREATE` 核新分类码。`DICTIONARY_UPDATE / DICTIONARY_ENABLE / DICTIONARY_DISABLE` 核实际码和 `resourceId=分类 ID`，`dictionaryId` 为空 |
| 新增、编辑、排序、启停项 | 查看＋维护，核真实父 | `ITEM_CREATE` 含分类码、父 ID 与拟建项码。`ITEM_UPDATE / ITEM_ENABLE / ITEM_DISABLE` 另有实际项码和 `resourceId=项 ID` |
| 删除项 | 查看＋独立删除，不能代为停用 | `ITEM_DELETE` 含真实分类码、`dictionaryId=父 ID`、实际项码和 `resourceId=项 ID`。不能用业务选用、历史、维护或只读权限替代 |
| 业务选用、登记新批复、合办 | 先核该动作、原单、仓范围、方向及来源。选用不授予登记或记账权，合办须两步均有权 | `DICTIONARY_OPTIONS` 指定完整分类码，`itemCode` 为空。仅允许已接入用途。另允许有权维护者内部核整类有效容量，不开放任意码查询 |
| 按已存批复过账 | 重新核当前办理资格、原单及仓范围、批复有效性、来源与数量。不得靠读取选项或已有批复取得记账权 | 不调用 Settings。执行有权读取的原单事实，不要求当前还能选原码 |
| 查原单、批复、流水 | 先按当前查阅资格、仓库和单据范围限制记录及总数。按存档原因授权显示对应字段，同范围复用权限结果 | 不调用 Settings。`DICTIONARY_HISTORY` 是按码读当前资料的独立动作，不能代替业务查阅权。若按项授权，以当前主体对存档原项 ID 核权，不能套新项授权 |

**落实方式。** 先由 [ManagementRequestFilter][filter] 协调，在线校验令牌后建立可信上下文。SPI 核对正数主体 ID 与当前用户一致、`JWT`、空租户、执行域和资源域均 GLOBAL、动作与请求字段组合正确。已知管理页的空目标是全域授权，其他需要真实目标却未解析出码的请求拒绝，不能拿空码放宽范围或泄露存在性。默认拒绝参数、跨域、作业和未知动作。`false/null` 为拒绝，权威源故障抛出由 L2 转 `SETTINGS_AUTHORITY_FAILURE`。别在 SPI 里用抛错的 `requireAction` 表示普通无权。

- 管理读可用现有 `has`。同一回调需两项时按[菜单做法](../../../server/src/main/java/com/platform/reference/administration/AccessContextController.java)一次取得当前人的 `effectivePermissions` 判断集合，验证与逐项判定等价。`canManage` 还要求系统角色，若选专员维护则不适用。管理写让 Settings 按实际对象回调，不在 Controller、应用服务、SPI 重复做三遍同一资格读取。不同调用与生效点仍须授权。
- SPI 没有仓库、单号和批复。**业务入口核实具体资源，SPI 核实主体可读整个类型及该用途。** 例如 T06 获准的盘盈查看/办理资格可映射盘盈选项，仍须先过东仓 PD-018 的实际检查。管理员能在维护时核对完整选项，不能据此走盘点单。历史只看受权的业务事实。无历史原因权则不返回原因名称、编码等受限字段，主体或授权源不明确即拒绝。当前应用无库存授权，WP04 生产默认拒绝未接入业务。
- WP04 实施验证用隔离环境中的**受权业务示例**。沿用真实在线身份和 Permission 资格，测试装配限定示例业务动作、实际可见资源和这两类码，设置无管理权经办人、只查历史人及越界人。以明确归属的样例单和内存中已知旧值断言可见性，提交路径走同一过滤器及事务，回滚另用真实管理写验证。样例身份、权限映射、测试控制器和故障开关不得进入生产包。无需库存表、生产演示账号、通用下拉或第二个 SPI。

## 管理接口与存储

下表为 L3 候选接口。沿用[商品 Controller](../../../server/src/main/java/com/platform/reference/product/ProductController.java)、[管理请求解码](../../../web/src/api/administration.ts)和 [L1 Web](../../../../platform-parent/docs/guides/l1/web.md)。`D = /api/admin/dictionaries`，`I = D/{dictionaryId}/items`。ID 和 long 版本经浏览器用正十进制字符串无损传输，服务端核范围。路径确定对象，拒绝额外主体、租户、权限、用途、未知属性和重复参数。成功返回 HTTP 200 和 `ApiResult`。不持久缓存。

| 页面操作 | 分类 / 项 | 请求与返回 | 对应公开方法 |
| --- | --- | --- | --- |
| 进入页面、切类、清空、翻页和查找 | GET D / GET I | 只接 `pageNumber,pageSize`，从 1 起。`PageResult{request,totalItems,items}`。行含 id、code、name、description、enabled、version，项增 dictionaryId、sortOrder | `pageDictionaries(DictionaryQuery, PageRequest)` 或 `pageItems(DictionaryItemQuery, PageRequest)` |
| 指定单条刷新、解决编辑冲突 | GET D/{id} / GET I/{id} | 返回对应当前行。正常打开编辑用本页行及版本，避免再读一次 | `getDictionary` 或 `getItem` |
| 新增 | POST D / POST I | code、name、description，项增 sortOrder。默认启用。返回 id、version | `createDictionary` 或 `createItem` |
| 编辑资料或改顺序 | PUT D/{id} / PUT I/{id} | version、name、description，项增 sortOrder。整份提交可改字段，不接受编码、父 ID 或开关变更 | `updateDictionary` 或 `updateItem` |
| 切换开关 | PUT D/{id}/status / PUT I/{id}/status | version、enabled 目标值，不取反。写成功均返回 id、version | `setDictionaryEnabled` 或 `setItemEnabled` |
| 删除已停用项 | POST I/{id}/delete | 仅 `version`。成功只回原项 ID 和操作结果。单向命令不接受状态开关，不可用编码寻址 | `deleteItem(scope,dictionaryId,id,version)` 返回 void，无恢复、删除列表或分类删除入口 |

新增示例。对新增、启用和编辑可用项，页面附带 `seenParentEnabled`，用于判断当前发布范围是否与页面所见一致，不能替代真实父状态或授权。停用只收目标和版本。

```http
POST /api/admin/dictionaries/41/items
Content-Type: application/json

{"code":"PACK_SURPLUS","name":"拆包清点多出","description":null,"sortOrder":15,"seenParentEnabled":true}
```

```json
{"code":"0","message":"success","data":{"id":"511","version":"1"},"traceId":"example-01"}
```

删除示例。已停用项 11 的所见版本为 2。成功只说明按这一编号提交完成，不虚构后台回读或公开删除审计资料。

```http
POST /api/admin/dictionaries/41/items/11/delete
Content-Type: application/json

{"version":"2"}
```

```json
{"code":"0","message":"success","data":{"id":"11","deleted":true},"traceId":"example-delete"}
```

输入遵循[公开命令][commands]。分类码 `[a-z][a-z0-9._-]{0,119}`，项码 `[A-Za-z0-9][A-Za-z0-9._-]{0,79}`。按 V2 的编码列排序规则 `utf8mb4_0900_bin` 精确区分大小写，页面查找可忽略英文大小写。名称按 Unicode 码点计，空说明写 null，按平台约束核合法字符，L3 拒绝首尾空白。顺序用有符号 32 位整数，页面默认 10。

### 复用现有三张表

按当前 [Settings V2 原件][sql]和[逻辑删除规范](../../../../global-specification/development/logical-deletion.md)。三表共用 `id BIGINT`、`scope_id BIGINT`（GLOBAL 存 0）、稳定编码、启用标志、正版本、创建和最后修改人及时间、`deleted TINYINT NOT NULL DEFAULT 0`。名称上限 120，说明可空、最多 500。普通读写默认排除删除行。公开 DTO 不含操作者及时间，管理页不承诺展示这些字段。

| 所有者及表 | 可依赖的约束、查询用途 | 不新增的内容 |
| --- | --- | --- |
| Settings · `settings_dictionary` | `(scope_id,code)` 唯一，`(scope_id,id)` 唯一，域内按 ID 排序 | 无分类删除操作。普通标记不加固定禁删或取值 CHECK。若已有删除分类按缺失处理，不改子项 |
| Settings · `settings_dictionary_item` | 复合外键保证父子同域。`active_code = IF(deleted=0,code,NULL)` 为生成列，`(scope_id,dictionary_id,active_code)` 唯一。保留删除必须停用的一致性约束 | 停用仍占码，删除行不占码。`(scope_id,dictionary_id,enabled,sort_order,id)` 支持有效列表。管理页不限定启用，不能保证免排序。不增删除索引 |
| Settings · `settings_parameter` | Starter 启动核对的第三张表，业务参数另授权 | 本轮不开放参数菜单及读写，不自行裁表或增加标记取值限制 |
| L3 · 既有 `reference_permission_policy` 和后续 T06 业务记录 | 目录和绑定归 Permission，策略归 L3。批复留存原因标识、当时名称、性质和适用的原亏引用，流水按不可变批复 ID 追溯 | WP04 不增业务表或列。跨模块只用稳定标识和公开契约，不建指向 Settings 的物理外键，不跨能力联表或写平台表 |

### 管理写入

1. 同步入口协调后在同源事务内调用管理写。L2 在真实域、父和项上检查授权。版本从 1 起。编辑和启停锁目标、比所见版本，真实变更才条件更新、递增和回读。当前版本无变化保留原值、版本和修改信息。旧版即使内容相同也拒绝。停分类不逐项写。
2. **父开关和项版本分别解决不同问题。** 甲在停用分类下整理，乙已先启用该类，甲保存会立即发布。对有变化且结果启用的新增、编辑、启用项，在外层提交前用 `getDictionary` 取父状态，比 `seenParentEnabled`。不同则回滚，保留输入让管理员确认生效范围，不提升其所见项版本。无变化、操作后仍停用、停用或删除不需要这次补读。不能信任客户端自报的分类码。
3. **控制能否完整读取。** 启用分类下新增项、重新启用项或重新启用分类，可能让 `getOptions` 整类超限。只有这些有效集合可能扩大的写入，在同一事务用真实父码取一次有效列表。第 1,001 项或读取失败整笔回滚，原状态不动。父停用期间可整理。改名、排序、说明不增加有效项数，不为此扫描全类。停用和删除始终能用于整理超限目录。允许同名，按 [D1](#负责人决策) 区分，普通字典不接库存禁词表。
4. 有实际变化才用 [BusinessEvents.afterCommit](../../../server/src/main/java/com/platform/reference/administration/BusinessEvents.java) 记模块、动作和 ID。L2 写方法日志可能早于外层提交，不当作成功证据。接线时核实 `settingsTransactionManager` 和应用事务确实指向同一资源，失败抛出回滚，不能吞异常后返回失败对象却提交原写。

### 字典项删除与同码新建

- **删除。** [默认管理服务][impl] 在 REQUIRED 中读真实父、锁定同域同父的未删项，按 `ITEM_DELETE` 授权。核旧版本，仍启用报 `SETTINGS_ITEM_ENABLED`。父停用不算项停用。[更新][items]限定域、父、项、未删、自身停用和版本，恰一行才成功。置 `deleted=1`、版本加一，同时记录可信修改人和时间，提交才释放编码。回滚同时撤销删除与编码释放。不查库存引用，不额外授权物理 DELETE。
- **再建。** 在同域同父调用普通 `createItem`，得到不同的 ID 和初始版本。此前真实并发同码重建出现过死锁，L2 复用本来就要做的父查询，按分类 `FOR UPDATE` 串行同类新增。唯一键裁决重码。无需 L3 再查码、锁表、建编码占用表或依靠前端查重。旧 ID 的编辑、删除、重试不能击中新行，应用不按编码重定向。
- **记录。** 字典项删除是终态，删除行的 `update_by/update_time` 及 ID、域、父和原码仍在。同码再次删除会留下另一行。该证据能说明谁何时删了哪条，不能证明每次改名的前后值或按请求归因。D3 若需要更强证据，复用[唯一 Audit SPI][audit]，只允许当前事务该对象的精确 APPEND，必要前值通过受权服务取得，记录稳定 ID、动作、主体与所需差异，失败整笔回滚。不开通通用审计读或删项浏览。授权治理和库存必记审计不随此取舍减少。
- **兼容。** 旧三参构造仍可用，但 `itemId=null`，不满足本业务。严格校验消费者需复核记录相等性、哈希、序列化和 Java 21 记录模式。替代管理实现可能沿用默认方法抛 `UnsupportedOperationException`，替代查询可能不返回 ID。实施时验实际 Bean 行为，不满足不开放对应组合，不能以停用代删或以编码当 ID。其他客户若只按码解读旧单，再启用编码复用前须核实原始资料、迁移可证实的快照或先隔离受影响消费。不能用今天的同码行回填过去。
### 失败与继续办理

[现有 Advice](../../../server/src/main/java/com/platform/reference/administration/AdministrationWebAdvice.java)按包和路径限制输入，[前端反馈](../../../web/src/api/feedback.ts)按端点和错误白名单处理。新增管理包必须纳入范围或放在当前覆盖的管理子包。显式补齐 [Settings 错误][errors] 到 HTTP 和页面的对应关系。下表保留完整前缀 `SETTINGS_` 的后半段，`REFERENCE_` 为 L3 候选码。可公开消息和追踪号进响应，禁止透出内部异常和请求原文。

| 情形 | 候选响应或结果 | 页面及恢复 |
| --- | --- | --- |
| 认证失效、无权、域不符 | 401 由现有认证处理。403 ACCESS_DENIED / INVALID_SCOPE / INELIGIBLE | 收回按钮及无权数据，刷新权限或联系授权人。写结果仍不明确时先查证 |
| 输入不合规、保留码误用 | 400 INVALID_INPUT 或业务校验 | 逐字段标出格式、名称、用途错误，保留有权输入 |
| 重码、旧版、父状态变化、删除启用项 | 409 CODE_CONFLICT / VERSION_CONFLICT / ITEM_ENABLED 或 `REFERENCE_PARENT_CHANGED` | 重码先查该分类，停用仍占码。旧版保留输入对照最新，明确重载后才允许新版本编辑。父开关变化只确认生效范围。仍启用的项先单独停用 |
| 目标缺失或已被移除 | 已获权时 404 DICTIONARY_NOT_FOUND / ITEM_NOT_FOUND。无法授权先拒绝 | 当前实现可能在缺码时先回调 SPI，不能承诺每次都报 404。刷新父和原项，不能按同码新记录继续旧操作，不能泄露删除细节 |
| 父停、无项、超限 | 409 DICTIONARY_DISABLED，成功 `[]`，409 OPTIONS_LIMIT_EXCEEDED | 分别说明停类、有效项为空或超限，管理分页仍可用。业务过滤后无适用项单独提示。缺专用项不得把找回改为普通盘盈 |
| 尚未登记，项停用、删除、被替换或改名 | 409 `REFERENCE_REASON_UNAVAILABLE / REFERENCE_REASON_REPLACED / REFERENCE_REASON_RENAMED` | 先查 ID 和码，再比名称。更换编号须重选，即使同名。仅同一项仍有权读取时提示新名。保留有权查看的数量、依据和来源。已生效批复不走这条路径 |
| 授权源或存储异常 | 503 AUTHORITY_FAILURE / STORAGE_FAILURE。已知失败和结果未知分别处理 | 读取可重试，不返回空列表掩盖故障。超时、断网、提交异常、响应缺损均不能断言回滚。写按钮防连击，无自动重发 |

例如已选原因仍有权读取且仅名称变化，提交接口可返回以下 409。只对已知端点、状态、业务码和字段类型同时匹配的响应显示当前名称，按纯文本渲染。名称取自本次读取，不另发一次查名请求。用户点「重新读取原因」才刷新可选列表，再提交仍重核。

```json
{"code":"REFERENCE_REASON_RENAMED","message":"原因已改名，本次未办理。","data":{"reasonCode":"COUNT_GAIN","currentName":"复点确认多出"},"traceId":"example-02"}
```

**结果不明。** 当前授权下，分类按码和编号查，项按父和原 ID 核版本、内容及状态。新增未拿到 ID 时按分类和码查，不能凭同码认定请求归属。删除超时后原项不可见、查到同码新项、再次收到 403/404 都不能证明原请求成功或回滚。先等在途结果并刷新，仍不明由有权运维据追踪信息和已提交记录按原 ID 核实，证据不足保留未明，不自动重放、换码或提升版本。登记批复及记账按 [D03 原单查回](../../../库存专项需求/技术设计/inventory-operations.md#d03-单次提交与原单查回)，确认既有成功先返回有权结果，不因今天的字典变化重办。

## 并发与生效时点

```mermaid
sequenceDiagram
    participant U as 经办人
    participant C as L3 同步入口
    participant M as 管理员
    participant S as Settings
    participant B as 业务主库
    U->>C: 打开还未登记批复的原单
    C->>S: 通过实际授权后按方向取 getOptions
    S-->>C: itemId、code、name、sortOrder
    C-->>U: 按原单来源呈现
    M->>C: 改名、停用或删除再建
    C->>S: 按授权和版本处理每次维护
    C-->>M: 各次提交后返回
    U->>C: 登记、合办或执行已有批复
    C->>C: 取得写协调，在线认证，开事务，核单据及当前资格
    C->>B: 先核防重和原单进度，按需锁定及复核
    alt 新登记或合办
        C->>S: 按真实分类重读一次有效列表
        alt 项已换、已改名或不可选
            C-->>U: 回滚，原单不变，保留有权输入
        else 身份、名称和业务条件均通过
            C->>B: 写入服务端确认的批复快照，合办同时记账
        end
    else 原单仍指向有效批复
        C->>B: 按原快照与当前余量记账，不读 Settings
    end
    Note over C,B: 成功路径完成必要凭据绑定及必记审计，全部提交后才返回
```

1. [ManagementRequestFilter][filter] 在 Bearer 认证前协调携带 Authorization 的同步请求。GET、HEAD、OPTIONS 共享，写请求排他。先取得协调，再认证、开事务并建立读视图，提交或回滚后才释放。字典维护先提交，新登记看新值。登记先提交，随后改名不改变已生效批复。维护中间一度停用、随后同一 ID 和码名重新有效，当前业务条件仍满足时允许办理。不追溯每次临时开关。
2. 普通查询服从所处事务的读视图，不持锁到客户提交。仅靠清缓存或再读一次挡不住其他写者。在此方案下，维护和业务必须经同一同步入口，初始化和运维须同样协调或停写独占。外部撤权不保证中断已生效操作。多实例、异步、主从读、旁路写或缩短现有窗口前，先证明新的生效顺序，不能证明就暂不开放受影响写入。备选见[库存 G2](../../../库存专项需求/技术设计/inventory-dependencies.md#平台缺口与商业复用)。本次不加库存锁到 Settings，也不改变 COST-10/11、grant-v1。
3. 时序图表示后续接入。重复办理先按原结果及当前权限判断。真实写入前 T06 核版本、仓品、来源、批复引用、数量及余量。必要凭据绑定、必记成功审计和库存业务同事务，任一失败回滚。已存批复执行失败，保留原批复和原限制。合办失败，批复也不生效。

### 盘点单上的原因选择

[库存原型](../../../库存专项需求/库存台账联动原型/库存台账交互原型.html)的 `pdRe / pdReOk` 在复点时按当时账面算差额，`adjustForm / apply` 在登记批复时看有效来源、批准数和已存批复。[文字评审稿](../../../库存专项需求/库存台账交互评审/库存台账交互原型-评审稿.md#找回盘点入口)还保留「原来未关联，后来确认是找回」入口。不能把同一方向的数量档位做成不同原因组。

| 方案 | 适合什么情况 | 限制与结论 |
| --- | --- | --- |
| 一律展示全部有效盘盈原因，选找回再关联 | 未关联的普通盘点有多种可能，能在登记时补选真实来源 | 无有效原亏仍给找回、已有找回批复还让换普通项，会导致误选或提交被拒。仅在尚未确定性质且存在有效候选时给两种选择 |
| 一律预先分普通与找回，分别筛选 | 已从原亏发起、来源和核准性质已确定时，直接显示专用项和原单 | 普通盘点后来确认找回时，如果必须重开盘点或增加分类步骤，会丢失原操作入口 |
| **推荐随原单事实呈现** | [PRD 选法](PRD-数据字典.md#找回和历史查阅)。方向来自剩余差额，普通盘点尚待辨认时允许选专用项后必选原亏，已知性质或已存批复就收窄 | 复用来源候选与既有批复，无新增业务状态。须区分「可关联」与「已确认」，候选非空不自动当找回。无合格来源时不能把已知找回改记普通 |

复点试算只读当时账面。原型的批准量来自样例，正式录入仍按原件校验。PD-009 在 20 件时复点 19，正常发出 5 后当前 15，仍只调短缺 1。PD-018 两次批复分别核 2 件和 1 件，不能把「多出 3 件」直接当作一个批准数。示例单提供「原盘亏带入」和「普通盘点」两个起点，保存批复后不能切换来源。正式业务根据单据和批复判定，不增操作步骤。[库存推演](../../../库存专项需求/技术设计/inventory-review.md)

### 独立消费与后续交接

沿用 [Q5、C9 候选](../../../库存专项需求/技术设计/inventory-operations.md#办理与查询入口)。以下展示 T06 调用方需要的部分字段，省略外层协议、原件、提交键和其他必填项。WP04 用独立受权样例验证同一调用边界，不先建生产库存端点、表或审批流程。

**新选。** `GET /api/inventory/counts/918/reasons` 在核实单据、动作和范围后按余差定向，调用 `getOptions(SettingsScope.GLOBAL, "inventory.adjust.gain")`。普通盘点尚未关联且能关联有效原亏时，业务侧的响应示例如下。编号 12 为示例原项，标签按业务性质显示，选项按返回顺序排列。

```json
{"options":[
  {"itemId":"11","code":"COUNT_GAIN","name":"清点盘盈","kind":"普通盘盈"},
  {"itemId":"12","code":"LOSS_RECOVERY","name":"原盘亏物料找回","kind":"找回","requiresSource":true},
  {"itemId":"13","code":"OTHER_GAIN","name":"其他已核准盘盈","kind":"普通盘盈"}
]}
```

**登记或合办。** `POST /api/inventory/counts/918/adjustments`，按真实单据推导分类，不接受浏览器指定方向、性质、授权或上限。已从原亏带入的单据也传所见标识。

```json
{"mode":"REGISTER","itemId":"12","reasonCode":"LOSS_RECOVERY","seenName":"原盘亏物料找回",
 "sourceCountId":"912","approvedQty":"2","basis":"P-018-A"}
```

在同次有效读取中核 ID、精确项码和所见名称，取**服务端**确认值写入不可变批复。缺 ID 或替代实现不满足契约时明确阻断。排序或说明变化不使选择失效。以分类码与项码识别找回，再核实同仓品、已扣的真实原亏及各上限。未扣账解冻、更正不走这个分支。只存批复时库存和流水不变。合办建议 `REGISTER_AND_POST`，校验一次并在同一业务事务内写入批复和记账事实。

**执行已存批复。** 同一路径只传本次模式、原批复 ID、所见版本等原单条件，不接收替换原因、数量和来源的字段。

```json
{"mode":"POST_APPROVED","approvalId":"718","countVersion":"6","balanceVersion":"9"}
```

服务端按盘点的当前引用装载本单批复，核仍有效、分项未用、授权和业务条件满足才入账。实际调整记录保留批复 ID、记账人时、数量和真实来源。通过不可变引用取同一份原因快照。历史列表按本页批量读取，不能逐单调用 Settings。缺失旧名转核原件，不补写当前名称。未获权的字段、来源跳转与统计要分别控制。

**交接。** WP04 证明上述调用、错误和受权示例。T06 根据获批接口定稿仓范围、原件、版本、防重及核准事实、既有批复和流水间的存储关系。T07 验证真实单据组合。三阶段都不按同码新行解释旧单。

## 查询与实际成本

**管理与业务两条路径。** 管理查询只有 `scope` 或 `scope + dictionaryId`，不能伪传 keyword 和 enabled。页面初始各取 20，用户主动查找才按[PRD 的批次](PRD-数据字典.md#管理员查找和维护)筛选。已取得该范围完整数据且仍是当前页面结果时可就地过滤，否则按 100 条一批读取，用当前响应的 totalItems 标清范围。遵守实际 Web 和 MyBatis 的较小页限，若上限调低，用真实批长连续编号。结果无跨页一致快照，切类或改筛选取消旧请求，迟到响应不能覆盖新分类。保存后按返回码和版本反馈，刷新受影响页，移出时标明如何按码查找，不能靠遍历全库跳转。

业务使用完整的 `getOptions`。同域父表左连启用子项，按 `sort_order,id` 升序取最多 1,001 行探测。1,000 项合法，第 1,001 项使本次整体失败。不能用 20 条管理页代替业务列表。只在核全类权限后按业务事实筛可选用途。页面选项可检索，提交重新判定，跨请求不缓存。

| 场景 | Settings 公共调用 | 默认路径的 Settings SQL 估算 | 限制和可省项 |
| --- | --- | --- | --- |
| 打开管理页，两表有数据 | 两次分页 | 约 5，分类 count 与取页，项页读父、count 与取页 | 空页或插件可能改变条数。切类只请求该类，不逐类查子项 |
| 启用分类下新增项 | `createItem`、父详情、整类有效读取各一次 | 约 4，锁父＋插入＋核父开关＋容量读取 | 复用原分类锁定读，不先查同码。若父停用、确认仅在整理，则省最后一次 |
| 编辑启用项，确有变化 | `updateItem`、父详情 | 约 5，读父、锁项、更新、回读、核父开关 | 同版无变化只读父与项，不查容量。若须另验启用名称唯一则增加一次有效集读取 |
| 删除停用项 | 一次 `deleteItem` | 约 3，真实父＋锁项＋条件更新 | 不查引用、有效列表和删除详情。D3 另选独立 Audit 才有相应代价 |
| 展开新选择、提交登记或合办 | 每次各一次 `getOptions` | 每次 1 条关联查询 | 打开和提交各取一次。把可用性和名称拆开查既无 ID 保证又多查一次 |
| 执行已存有效批复、查回成功结果、查历史 | 0 次 | 0 条 | 前提是原业务记录和当前权限均可核。仍有库存、资格及必要审计开销 |

以上仅按[存储实现][store]、[管理服务][impl]、[选项查询][lookup]推算。全链路成本需另行实测，条数不作验收指标。一次新增 POST 经在线认证、L3 事务、上述三次 Settings 调用，各自回调管理写、读实际父、核有效集的权限。父状态未在 `DictionaryItem` 中返回，L3 不能借用内部 Mapper 或把策略回调当作取数通道。保留这次补读，避免把停用分类下整理的内容意外发布。单独记录认证、授权源、连接、业务写入、日志或 Audit、列表刷新与锁等待，不能把服务次数等同于 SQL 数量。

单实例写请求串行，慢查询也可能延长维护、撤权等待。Hikari 当前取连接超时 1,000 ms、校验超时 500 ms，均非操作时限。核代表性目录、1,000 项、慢读与撤权交错下的 SQL、锁等待、连接占用及实际响应。无实测吞吐或时延承诺。未发现需要额外缓存、分布式锁或连接池调整的依据。

## 安装与升级

### 支持边界

以 [SQL02 现行规范](../../../../global-specification/engineering/sql-management.md#提取与执行)、[客户部署说明](../../getting-started.md#客户这次要执行什么)和[工具参数](../../../../platform-sql-exporter/README.md#快速使用)为准。实施时要先在真实应用选装并更新模块选择，才能按客户 POM 提取。`full` 供归档，`install` 只取最终版，`upgrade` 按成功清单取增量和已确认的新模块。`settings_latest_V2.sql` 与 `upgrade/V0__baseline.sql` 加 V1、V2 是同一终态的两条路径，不能串行全跑。SQL 版本与 Maven 坐标独立。[原增装验证](../../evidence/sql-delivery/README.md)保留当时基线，当前资源看[SD01 V2 证据][verified]。

| 客户起点 | 实施时交付和核对 | 例外与恢复 |
| --- | --- | --- |
| 全新安装 | 按[参考流程](../../t04-deployment.md)更新为六个模块。核同批 BOM、POM、包内依赖及导出摘要。`install` 提取的所选模块最终版 → L3 完整结构 → 首次开户 → 获批 DBA 执行配套初始化。仅加三张 Settings 表时共 30 张。开户显式关闭 Settings 等无关能力，核后锁开户账号、收临时权 | 当前 [V002](../../../sql/initialization/V002__init_system_permissions.sql) 只有 28 项。新版本若采纳 D2，初始化、角色、委派与敏感策略及服务全集一起适配至 31 项。错版或缺件停止，部分 DDL 不重放 |
| 老客户首次增加 | 参考应用用已完成 UX-R3 的五模块版本作升级样本，早期版本按[原分段说明](../../../sql/upgrade/README.md)处理。客户以自己的交付及实际库为准。已核清其余模块版本后，停写排空、备份，以 `upgrade --baseline 成功清单 --add settings` 取新增模块完整 SQL 及已有模块实际增量，另配运行授权和本次客户增量，不建其他表、不开户、不跑原 V001/V002 | 核实从未安装、依赖满足、无同名对象。曾装、来源不清、部分失败或定制冲突时先查明差异。中断核对已生效 DDL，按一致备份恢复或前向修复 |
| 已有 Settings 或裁剪后重新接入 | 按已装版本取[增量原件][upgrade]。V0 依次取 `V1__dictionary_item_delete.sql`、`V2__allow_logical_delete.sql`，V1 仅 V2，V2 无本模块增量。暂未引用但保留表时保留成功清单记录 | 不用缺失记录推断从未安装。核旧交付、真实结构和残留数据，旧平铺脚本及中间研发库按[原件和实际差异](../../../../platform-parent/docs/guides/l2/development.md#sd01-研发基线升级)确认。保留停用、删除、历史、定制及授权 |

### 客户权限、切换与恢复

1. **限定获权对象。** 依[Permission 部署边界](../../../../platform-parent/docs/guides/l2/permission.md)核部署主体、实际获批角色及受影响人员。若 D2 获批，参考应用存量只补三项定义、对应策略和获批的必要绑定。用稳定码及准确作用域，保留写锁、同一事务、必要审计，确保目标唯一且写入数符合预期，首错回滚。不按角色名猜 ID，不自动扩大普通角色或覆盖撤权。普通委派走 grant-v1。
2. **核接线与运行。** 依 [Settings 指南](../../../../platform-parent/docs/guides/l2/settings.md)仅追加三表 SELECT、INSERT、UPDATE，逻辑删除不要求 DELETE 权限。[启动结构检查][schema]只读核验，`spring.sql.init.mode=never`。用实际组合更新检查清单，保留原登记表列权和拒绝用例。[原首用 SQL](../../../sql/upgrade/UXR3__review_grant_labels.sql)校验五模块 27 表，不能套到新组合。检验 SPI 缺失或重复、未完授权仍可查办、业务使用和历史权限。
3. **核成功与恢复。** 对比两条安装路径，核结构、开户隔离、初始项、原账户、策略、授权、仓范围、数据与审计。停旧版，禁止混用不理解删除的读写端或按旧 28 项全集运行。工具的 `db-version.properties` 只是目标，安装升级和验证均成功才另存为本客户成功基线，保留历史包和执行记录。失败不得提升清单。部分 DDL 可能已生效，先核实际对象与授权。按同一恢复点恢复应用、配置、授权和库，或有依据地修复未完成部分。已有新写入先保全并核对。WP04 收口前用实际新装和存量副本分别演练。

### 原因初始化

由指定管理员在受控窗口使用正常授权管理入口。核[候选清单](PRD-数据字典.md#候选原因)，按真实域、父和稳定码精确比，核至分页末尾。无启动自动灌数、直写 Settings 的 L3 数据脚本或初始化登记表。

- **新客户。** 确认全新且五项获批才先建两个分类，再按返回父 ID 建五项，共 7 次普通创建。分别提交，留已成功 ID 与结果，最后以受权示例核两方向、顺序和找回用法，验证前不开放消费。
- **存量。** 同码同内容跳过，但先核交付记录和 ID，不能把客户同码重建当成旧项。手工改名、调序、停用、自建、删除或同码异义均保留，交负责人核实。日常查无只证明当前不可见。结合原始交付和维护依据，确认需补才创建，不能自动重建或启用。无法确定时停在该差异，专用项缺失只挡新找回登记，不阻断有效旧批复。
- **中断。** 核对已提交的父、子和未决请求，查明后只续未完成部分。同码冲突核对内容，不能吞错。初始设置的进度以客户交付记录为准，模块版本清单不表示字典项已维护。

## 方案取舍与风险

### 去掉这一步会怎样

| 基线要求 | 更简单的候选及具体缺口 | 推荐及新增代价 | 对一线、复用和延期的判断 |
| --- | --- | --- | --- |
| 客户能维护普通原因，还能正确追溯找回 | 代码写死五项导致每客户改词发版。一个分类按名称判断，改「原亏补回」就可能当普通盘盈 | 两个类型、一个专用码，库存表单按真实原亏校验。增加一次性配置，两类内容各自维护 | 同等业务范围，前线不填方向。审批、来源与数量仍在 L3，L0–L2 不接受库存专属分支 |
| 新选和既有批复 | 只比码名会接受被替换的旧表单。反过来每次过账都查当前字典，会让正确的已批业务被误删卡住 | 新选一次核 ID、码、名称。保存批复后沿不可变引用读取，既有业务不查 Settings | 比旧稿分人办理少一次整类读取和授权，不再抄两份可能冲突的原因。需保存真实项 ID 和原始含义 |
| 管理授权与删除记录 | 只停用达不到移出日常列表和释放编码的目标。额外恢复状态又要处理重建冲突和历史覆盖 | 复用停用、删除和新增。移除恢复指令、已删除视图和永久占码。无需查询引用，也不增加恢复授权、分页或审计 | 客户若不开放删除，可省略相应入口。误删后新业务需另建，原批复无需人工补救，不增加查询治理 |
| 防误发布和超限 | 仅有项版本不能发现父先启用。放任第 1,001 个有效项会使所有人读不到该类 | 必要时核父和容量。明确名称只用于展示，取消通用同名、相似码和专用词禁令。排序或改说明不扫有效列表 | 近义和同名可能造成误选，D1 由实际岗位试用确认，确有歧义时在消费业务处理。分类不级联更新 |
| 分类与项可找全 | 只过滤当前页会漏项。全库一次拉完增加耗时和越权风险 | 普通分页，主动查找分批，管理大目录需多点一次或多次继续。业务选项必须完整 | 当前规模是待核假设。若实证高频跨批或要一次查全，先评估 L2 新增可选的名称/码/状态分页，按域和真实父授权并返回匹配总数。保留旧签名，增加索引、契约和兼容测试，暂缓 |
| 防重和恢复 | 只禁用按钮挡不住两个窗口。为每次维护建受理记录又增加第二事务、权限及处置成本 | 设置唯一键、版本、显式目标和原对象查回。不能提供跨人逐请求归因，疑难时查证 | 未确认逐请求办理史的业务价值，不扩展 grant-v1。若客户确需逐次证据，评估 D3。库存仍按自身 D03 |
| 客户持续增装 | 重建整库会连带迁移 IAM 和历史，另写一套同构脚本还要同步维护 | 首次加装直接取该模块完整原件，客户只写实际差异。存量升级仍需核基线、授权和恢复 | Settings 与 File 已共用交付方式。无需 L1 迁移平台、额外增装程序或兼容矩阵 |

手填任意原因、以停用代删除或让管理员代办库存都会损失业务能力。当前无须新增 L0 契约、L1 机制或 L2 接口。跨实例字典一致性、超大目录下按范围检索仅在实际条件改变时重评。无通用缓存、恢复流程、历史解释服务或额外审批。

| 风险性质 | 触发与影响 | 保障、剩余问题与最迟节点 |
| --- | --- | --- |
| 真实兼容风险 | 旧消费者仅存编码、无 ID 选项或服务未支持删除 | 先按[兼容要求](#字典项删除与同码新建)核实实际消费者和数据。客户切换前解决受影响业务，不能把新行当旧行。D4 已有平台实现 |
| 交付方式已验证，应用组合待证 | 套用旧版固定表数、权限全集或漏关开户能力，会导致核验失败或误授权 | 交付方式见 E。核准客户起点，WP04 收口前验证两个入口、权限迁移及恢复 |
| 有条件可行，边界变更会推翻 | 同类仅部分项可见或多入口写，可能泄露或使用旧值 | D2/D3 必须确认完整类型可读与单实例顺序。失去条件前重评 G2，不得宣称无条件成立 |
| 高影响，有成熟处理 | 误把改名当找回依据、撤权、并发修改、重复写、审计失败 | 码与事实分开、核对版本、唯一约束、同源回滚和实际资源授权。WP04 验证下表，库存真实记账由 T06 复核。后果严重不等于实现困难 |
| 局部实现及使用成本 | 批次检索、长名称、排序并列、迟到响应以及连接等待 | 先验小目录和容量边界，查无与未查全分开。实施期核真实参数，按结果调整。无依据不新增搜索服务 |

## 验收场景

承接库存 [V-A、V-B、V-E](../../../库存专项需求/技术设计/inventory-dependencies.md#最小验证清单)。下列是实施后判据。原型证据见[本轮核对范围](#本轮核对范围)，没有以模拟代替工程验收。

| 岗位和前提 | 页面操作、接口和数据 | 可观察通过标准与失败处理 | 最迟验证 |
| --- | --- | --- | --- |
| 管理员有查看和维护权，目录跨页 | 切类、查找、清空、翻页、增改说明及顺序。首批 100 条无匹配，第 101 条匹配。模拟切类后旧响应迟到 | 不漏末条、不串类。空说明显示「—」，无推断用途。分类和项不能改码或换父，编辑未改也不增版本 | WP04 |
| 两人同取版本 1 | 甲改说明，乙带旧版提交。再试同码抢建、重复点击、取消删除、断网丢响应、旧 ID 重试 | 真变更一次、版本 2。旧版拒绝且输入可对照。并发新增仅一条未删记录。查回区分未明和已知失败，不误改同码新行 | WP04 |
| 父下两项一开一关 | 停父、维护、启父。另试编辑期间他人先启父。传假父和假版本 | 子开关不变，只有原启用项重现。发布范围冲突回滚，核对后仍保留原项版本。假父不得写 | WP04 |
| 查看、维护、删除分别配置，类别可为空 | 停父删启用项、维护人删、删除人停、撤权后再删。先停项，删除人确认删除已用项。交错启用、删项及撤销外层事务 | 分类无删除入口。越权、未停或过期拒绝。成功后日常页、总数、详情、业务选项排除该行。原行修改人与时间可证。回滚后原项和编码占用均在。选用独立 Audit 时另注入失败 | WP04 |
| 同码新建及旧客户 | 停用未删抢码、删除重建两次、旧 ID 再删。替代实现缺 ID、未实现删除、严格旧序列化 | 停用占码，删除释放，每次新 ID，旧删不影响新项。缺兼容能力不得开放相关组合。不得拿新记录解释旧账 | WP04 和客户交付前 |
| 无管理权的经办人、只读、越界或撤权人员 | 受权业务样例读选项、直访管理及总数、提交、访问历史，篡改主体、方向、父 ID、单据和范围，模拟权威故障 | 能选不授记账、跨仓、管理或查历史权。权威故障不当成空选项。无权限不露字段。恢复后有权人员沿原单继续 | WP04 样例，T06 真实仓单 |
| 0、1、1,000、1,001 个有效项 | 管理分页和受权有效读取，另试停类、缺类、无适用项、读取故障、启类或新增越限 | 千项全返，第 1,001 项整体拒绝。增加时失败回滚，可停项整理。故障、空、缺、停有不同反馈，禁止截断或备用值 | WP04 |
| 登记前后分别改字典 | 改名、停项、停类、删除后同码同名新建，交错登记和维护。再试只改顺序。提交后段故障 | 新选 ID 或码名变更须重选，保存其余有权输入。顺序不致失效。旧批复直接用快照，字典故障不挡续办和历史。失败按保存或合办边界回滚 | WP04 实证读写顺序，T06 实际事务 |
| 主管复点、仓管员两种起点 | 试空、0、账实相符、多出或短缺。同性质不同量。普通盘点选找回后漏关联，原亏带入时改专用项名称 | 差额按当时账面算，数量不筛选原因。找回必须核合法来源，同名普通项不能改变性质，已知找回不能用普通码替代 | WP04 选项，T06 数量与来源 |
| 东仓 PD-018 已存 P-018-A | 先存 2 件，删专用项，交接执行。另试撤权、原亏更正、错仓品、超余量、重复用批据、文件或必记审计失败。另批 P-018-B 普通盘盈 1 | 合法时 17 → 19 → 20，原亏 3、找回 2、余 1、普通 1，实际增加 3。限制条件不成立拒绝，失败不耗用。原单进度和实际找回只算一笔 | T06，T07 组合复查 |
| 查阅人有原单权限 | 同码重建后查历史，模拟字典不可用。撤去历史原因权和仓权限 | 旧名、原 ID、原码与关联均可按原始记录核实。无权字段收回，无仓权拒绝。无 Settings 查询 | WP04 示例，T06、T07 实际记录 |
| 交付人员持同批制品及成功清单 | 新装、首次增装、已有库升级。试缺或重复 SPI、误开开户能力、授权残缺、部分执行、初始化中断、定制与删项冲突 | 不符合条件不放行。原账号、授权、定制和审计不丢失。未擅自复建，恢复有据，失败不提升成功清单 | WP04 收口前 |

**实施顺序。** D1–D3 确认并获实施授权后，先验六模块制品、开户隔离、升级副本和授权目录，再验 SPI、事务可见性和回滚。接管理页与初始化，用隔离受权样例和真实浏览器取证。按实际工程差异重定验证范围。负责人验收收口后，把实际版本、码表、权限、配置、错误和证据交 T06。T07 复验真实组合，不能替代正式入口开放前的检查。

### 本轮核对范围

初判与终判按 EV01–EV04 的 V1 局部设计材料处理。核对本次变更、文档引用、源码与制品契约，真实浏览器操作独立 HTML，见[截图和逐步观察](README.md)。权限、并发和业务数据均为模拟。历史工程证据限原版本、本次未构建或操作数据库，不证明 WP04 已接入、已经通过真实授权、安装、审计或库存事务验收。

[manage]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/service/DictionaryManagementService.java
[impl]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/service/DefaultDictionaryManagementServiceImpl.java
[store]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/store/DictionaryStore.java
[query]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/service/SettingsQueryService.java
[reads]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/service/DictionaryReads.java
[lookup]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/mapper/SettingsDictionaryLookupMapper.java
[authreq]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/dto/SettingsAuthorizationRequest.java
[access]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/service/SettingsAccess.java
[runtime]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/configuration/SettingsRuntimeConfiguration.java
[authz]: ../../../server/src/main/java/com/platform/reference/iam/authorization/ManagementAuthorization.java
[audit]: ../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseAuditAuthorizationExtServiceImpl.java
[filter]: ../../../server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java
[commands]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/command/
[errors]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/error/SettingsErrorCode.java
[sql]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/resources/db/platform/settings/settings_latest_V2.sql
[actions]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/enums/SettingsAction.java
[items]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/mapper/SettingsDictionaryItemMapper.java
[schema]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/java/com/platform/capability/settings/internal/persistence/store/SettingsSchemaValidator.java
[option]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-api/src/main/java/com/platform/capability/settings/api/dto/DictionaryOption.java
[upgrade]: ../../../../platform-parent/platform-capability/capability-settings/capability-settings-starter/src/main/resources/db/platform/settings/upgrade/
[sd]: ../../../../platform-parent/docs/governance/archive/sd01/rectify/README.md#负责人收口决定
[verified]: ../../../../platform-parent/docs/governance/archive/sd01/rectify/review-results.txt
