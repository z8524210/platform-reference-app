# L3-T06 · 权限、接入与交付详细设计

[详设主稿及 A–G](inventory-detail.md) · [办理接口](inventory-actions.md) · [存储与并发](inventory-data.md) · [平台能力边界](inventory-dependencies.md#能力复用)

以下按单企业、GLOBAL、非租户、单同步实例的候选组合说明。凡列出新增权限、SPI 分支、文件选装与运行身份，均须按 A–D 确认后才能实施。引用源码用于核实默认实现，客户只消费对应版本公开服务、配置和 SPI。

## 现有接线与改动位置

| 当前事实与源码 | 库存需要的变化 | 必须保持 |
| --- | --- | --- |
| [应用 POM](../../server/pom.xml) 是 Boot 3.5.16、Java 17 编译、BOM 0.2.0-SNAPSHOT，实际五个 L2 模块。[导出项](../../sql/export.properties)相同 | 对应阶段显式选装 File，单独核版本、传递依赖、许可、实际包、导出物与运行卷 | 不改 BOM 归属。客户端不依赖平台源码，库存不装 Settings |
| [登录与资源链](../../server/src/main/java/com/platform/reference/iam/auth/AuthWebConfiguration.java) 在受控入口通过 Auth 在线认证，[请求过滤器](../../server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java) 在 Bearer 前协调有 Authorization 的同步请求 | 保持既有认证链，新增路径不在公开名单。统一从可信 OperatorContext 取 JWT、正主体 ID 和空租户 | GET/HEAD/OPTIONS 共享，写请求持排他到同步返回。不能把请求头的 userId、假角色或页面许可当实际用户。跨进程、异步及 DBA 写不在该保证内 |
| [动作集合](../../server/src/main/java/com/platform/reference/iam/authorization/ManagementPermissions.java) 和[策略](../../server/src/main/java/com/platform/reference/iam/authorization/PermissionPolicies.java)对查询、普通业务写和核心动作核全集 | 权限码、业务入口、导航、按钮、分配与受保护对象判断、目录说明和部署权限同版核验 | grant-v1 保持已有授权治理与停用逻辑，不复用其登记/封存协议来办理库存。未知或不完整策略拒绝 |
| [主档扫描](../../server/src/main/java/com/platform/reference/administration/CatalogPersistenceConfiguration.java)、[资料口径](../../server/src/main/java/com/platform/reference/administration/CatalogInput.java)、[管理异常处理](../../server/src/main/java/com/platform/reference/administration/AdministrationWebAdvice.java) | 新包的 Servlet 条件、Mapper 扫描、XML、DTO 入参和响应错误适配显式登记。库存路径有独立查询参数集，避免把管理路径参数校验机械套给库存 | 复用 L1 接口、分页、追踪、异常分级。T05 状态修改保留原处理，只加库存阻断分支 |
| [平台公共契约](../../../platform-parent/docs/architecture/public-contracts.md)、[原仓库审计](../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseAuditAuthorizationExtServiceImpl.java) | 接入精确单目标人员核验、现有 Audit 授权分派以及 File 专属作用域 | 审计列表和独立的通用文件管理不提前开放。禁止读取或更新 L2 内部表 |

## 动作与仓库范围

**A 的推荐条件。** `R(w)` 表示当前人有 `inventory:read` 且 w 在个人查看范围。`W(w,a)` 表示 R(w)、个人维护范围包含 w 且具备动作 a。本人签收是按本人实际分派和本人记录授权的独立入口，不隐含 R 或 W。所有业务判断均在真实仓、真实行和事实归属上生效。查回已停用主档对应的历史仍须当前查阅资格。

以下动作均以 `inventory:` 开头，后缀为建议值。按能否分别授权确定粒度，不按按钮数增项。

| 后缀 | 使用处与最低条件 | 为什么单列 |
| --- | --- | --- |
| `read` | Q1、Q2、Q3、库存仓品候选及领料/收货的可见摘要，均限 R | 管仓库地址不代表能看余额。按真实范围先过滤总数 |
| `mine` | Q4 本人原签、自己结束和本人本次结果。能看到的待签还要当前签收资格 | 本人历史与当前可签分开。撤销一项不凭历史打开另一项 |
| `team` | 与本人当前分派或原签有真实关联、具有 mine，才给原单相关商品的累计和余量 | 能知道下次带什么，不给其他领料人的明细，也不能借此查全仓 |
| `evidence:read` | 受权原单、位置及领域查阅条件同时成立才给附件名、清单、数量、流 | 有库存读权不当然可看照片，原上传人也无永久读权 |
| `opening`、`receive`、`return` | 各自 W。期初、收货及供方答复、生产退料和续处置 | 验收与退料占额的来源不同。收货不能改期初或凭退货改账 |
| `issue` | W。C3、C4、停签、改派、恢复、通知和直接取消资格 | 无撤回权的人仍可核实后停、换、恢复。取消须另有真实确认依据 |
| `sign` | mine＋本人在线、所选 CK 仍分派给本人、逐行仍可签。本人只结束同样核权 | 不要求资料维护权限，不允许代签。恢复由仓管处理 |
| `withdraw`、`withdraw-signed` | 两者独立按 W 授予，分别处理普通未签和核实已签未交。合办取消核放弃依据 | 一个入口按实际对象选权。第二项只允许与该次撤回同步的交接更正 |
| `count`、`review` | W。前者开始、初盘、取消和交班并核本人责任。后者复点、暂停/放行、重核及主管结案 | 主管无需有初盘资格。未获权的主管只能按可见范围定位原单并联系仓管 |
| `register`、`adjust` | W。分别登记已有批准和实际执行。合办两项均须满足 | 核准属于企业，登记人不自动取得记账能力 |
| `correct`、`resolve` | W。核准更正、补记与现场争议裁决分开。既改账又裁决需两项，裁决不能直接修改交接数 | 提出待核、保管交班依原动作。只有主管核查职责才可解除争议。裁决也不能代替本人签名 |

候选共 4 个查询、13 个业务写，若范围不变，原目录 7 查询＋11 业务写＋10 核心将成为 11＋24＋10＝45，未超 [WP03](../../docs/architecture.md#wp03-权限配置与组织选择) 当前浏览器汇总容量。查询动作由策略决定附加敏感性，凭据和班组信息建议附加保护。写动作按现行规则强制敏感，启停资格按实际 BUSINESS_WRITES 集合。不得为简化领料开户降低保护。授予签收权后，普通账号也可能进入敏感对象保护范围，须核管理员能否继续维护、停启和收权。新增权限的可分配策略和人选须另批，不向原全仓角色批量补权。

**不增跨业务办结权限。** C11 以原责任动作和实际对象核权。原行暂存、发货台交接由持有相应仓和职责的人续记。原签本人可核本人结果，不能借此调配库存或裁决争议。补件人须有实际补件义务和对应办理资格。若企业的补件职责确实与原业务完全分离，再单列授权评估，不能先给补件人整个仓管写权。C13 仍按 T05 的产品/仓库状态动作和仓库写范围核对，不能强制资料管理员持有查库存的资格。

### 样例岗位反查

| 当前身份和范围 | 能办的原型场景 | 反向用例 |
| --- | --- | --- |
| 李青，东/西仓，已授收发、初盘、普通撤回和调整相关动作 | 东仓出库、停签换人、撤未签余货、获批记账 | 已签但未交不能用普通撤回，交有专权的陈明。即使本人开单也不能代王强签 |
| 周敏，东/西查、仅东仓维护 | 两仓看进度，东仓按授权收发与初盘。撤回属职责但未授时，点入口提示“暂无权限，请先联系管理员” | 单授撤回后仍不能在西仓撤。无调整动作不能替别人记亏。纯资料同事不展示库存入口 |
| 陈明，主管，按样例授予范围和相应调查、复核、调整及撤回权 | 查未完成、复点、两种撤回、争议查证。无收货或出库权时是“查看送货单”“查看原单” | 无隐含代签、补初盘或目录管理权。没有核准依据不能更正 |
| 王强、赵杰，仅本人 | 王强原签 6，转人后赵杰只签 4。王强按另授 team 看相关商品进度 | 不给对方原签、仓库余额、全单人员或凭据。撤销 sign 后不再签。撤销 mine 后也不能看本人历史 |

**前端职责提示。** 以服务端返回的实际能力和业务场景决定是否显示。纯读者只给查看。具有本仓出库办理职责时，可在有可撤余量的实际 CK 提供“办理撤回”，无对应资格只给联系管理员提示。无权看到来源时连入口也不返回。主管、仓管等名称不参与判断。若同一权限组合对应不同岗位且无法判断职责，先按最小可展示范围，需业务负责人确认映射，不新增岗位推断系统。

**FD01 落点。** [WarehouseScopeStore.checkedVersion](../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeStore.java) 在 lock=true 时先按 subject_id FOR SHARE，再读取主行、指定集合和未删仓，校验模式、数量、版本和包含关系。复用完整性检查及[仓库 SQL](../../server/src/main/resources/mapper/ReferenceWarehouseMapper.xml)的 accessible / maintainable 思路，不能只传一个 scopeVersion 作许可。按下列逻辑判定，同义 SQL 可内联到仓品、业务列表、写入选源或锁定查询中。

```text
同一主体且 s.version = 已核版本 > 0
可见 = s.read_mode = ALL
       或 (s.read_mode = SPECIFIED 且实际仓在该主体明细)
维护 = s.write_mode = ALL
       或 (s.write_mode = SPECIFIED 且同一主体仓明细 can_write = 1)
办理 = 当前读动作且可见且维护且当前办理动作且实际状态允许
```

指定范围内停用仓历史可读，写时另核主档未删、已启用。操作者自己和明确接手人的范围不可混用。多个身份按 ID 同序锁。未知模式、失联条目、明细不完整、无主行或 NONE 都不产生许可。范围和动作变更按[现有约束](../../docs/architecture.md#wp01-仓库授权与成功审计)重新核，禁止用资料 ALL 或组织任职代替新动作授权。

**可能推翻 A 的最小反例。** 周敏须维护东、西两仓资料，也要在东仓调账。若其资料维护为 ALL，再给 adjust，按上述交集西仓也会被允许。仅藏西仓按钮、按角色名称排除和给库存复用第二个用户账号都不能解决。此类企业不能按 A 直接启用。最少另行确定受影响的库存读或调整范围、默认拒绝、授权人及撤销时序，核存量和未来仓后再定是否建独立范围。当前不实施也不把它当成新平台模块。

## 受限核人和身份衔接

**现状。** [User 管理实现](../../../platform-parent/platform-capability/capability-user/capability-user-starter/src/main/java/com/platform/capability/user/internal/service/DefaultUserManagementServiceImpl.java)按 ID 先核目标再取账户。按用户名先查真实行，非本人再以真实 ID 回调 READ。本人分支可能不进 READ。现行 [ManagementAuthorization](../../server/src/main/java/com/platform/reference/iam/authorization/ManagementAuthorization.java) 对别人要求 user:read。目录搜索和 `userSummaries` 即便只给已知 ID，也要目录全域权。`accountEligibilities` 还需 LIST。不能为做一次出库把这些权限授给仓管。

[Permission 默认资格服务](../../../platform-parent/platform-capability/capability-permission/capability-permission-starter/src/main/java/com/platform/capability/permission/internal/service/DefaultPermissionEligibilityServiceImpl.java)的 hasPermission 只判调用人。读取其他人有效权限时，GLOBAL 下以 `READ_EFFECTIVE` 在目标资格读取前后**各回调一次**。[策略入口](../../../platform-parent/platform-capability/capability-permission/capability-permission-starter/src/main/java/com/platform/capability/permission/internal/service/PermissionAccess.java)还会查操作者资格。现有应用管理策略没有为库存放行这一支。是否接受这种按真实目标的窄读，由 B 决定。

**建议的最小改法。** 使用现有 [AuthWebConfiguration](../../server/src/main/java/com/platform/reference/iam/auth/AuthWebConfiguration.java) 中的用户和权限回调。无新账号服务、共享查询接口、目录批读权或永久缓存。授权策略对业务请求只信任已核实的一次同步调用。建议在应用既有授权包内用一个受限调用方法绑定所需的内部事实，沿 [ConfiguredPermissions](../../server/src/main/java/com/platform/reference/iam/authorization/ConfiguredPermissions.java) 的作用域隔离方式实现。只存本次调用必需的数据，不能开放一个通用“跳过鉴权”开关。

| 顺序 | 实际调用 | 必须守住什么 |
| --- | --- | --- |
| 1 定位 | Q5 核人带固定用途 SIGNER、COUNTER 或业务接手 HANDOFF，实际来源或首次仓品上下文，一个明确 username 或 personId | 仓管只在本人可办理的真实仓和动作下查。目的由业务白名单确定，不能请求任意权限码、前缀搜索、批量枚举或读取密码及通讯录 |
| 2 核账号 | `UserManagementService.findById` 或 `findByUsername` | 只允许本次受控方法内的 READ。按 ID 预绑定唯一目标。按用户名时 SPI 看不到输入名，须绑定本次唯一解析的目标，返回后核真实 ID 和按平台规则规范化的账号。失败不退回通用用户管理接口。本人也执行仓与用途检查 |
| 3 核资格 | `effectivePermissions(GLOBAL, targetId)`，签收人仅判断 mine 与 sign，初盘接手人判断 read 与 count 并核目标本人对实际仓的维护范围。其他接手按来源确定当前所需的 W，不允许浏览器指定授权对象的动作 | 两次 READ_EFFECTIVE 均匹配操作人、空租户、GLOBAL、唯一目标 ID、无 roleId/permissionId/roleCode、空影响集合。不向前端返回有效权限集合。不从策略回调再次递归查权限。目标等于本人时仍以所需业务资格判，不强求一定触发跨人回调 |
| 4 投影与重核 | Q5 返回 `{id,username,nickname}`，页面核实实际到场人、代领依据。提交时以 ID 再取在用账号和当前资格 | 在同一请求内，核验用途、主体、目标与时点一致时，复用结果处理多行，不复用上一预览。无权、无此人、停用或无资格都不能选，外部给不泄露具体状态的提示。权威源异常单列“暂不能核实，未办理” |
| 5 本人确认 | 王强以自己账号提交 C5，核本人签收权、分配、未清及版本 | 不用仓管预览替代本人认证。停用、改派或撤销权限后，旧表单不执行。保留获权仓管核实、停签和另行改派的路径 |

交班只记录实物保管人姓名时不查账号。确实指定下一位系统经办人时才核其相应资格。对方之后撤权，待办仍在有权仓管或主管的相关事项中，不能按 owner_id 过滤成无人可见。接手不继承原人权限。

每次调用在 finally 清空，禁止嵌套扩大授权、线程转移、复用前一次决定或改写请求中的真实主体。按用户名解析时的**剩余风险**是获准人员逐个猜测已知账号，需核企业是否接受该披露范围。若只允许可信原据上的 ID，则不开放用户名分支，不能让用户手填数据库 ID。没有可用来源则先解决 B，不能以假名、同名昵称或共享账号替代。

## 文件与补件

[File 公共服务](../../../platform-parent/platform-capability/capability-file/capability-file-api/src/main/java/com/platform/capability/file/api/service/)保留文件，业务单据保留来源与补件责任。企业纸据编号和本人电子签收本身不要求占用文件。非必要且未选择的附件不发请求。一旦作为本次必需或已选凭据，任一件失败整笔回滚。

| 场景 | 服务端确定的唯一位置示例 | 访问规则 |
| --- | --- | --- |
| 首次领料批准原件 | `inventory_origin / originId / basis` | 保存一次，续领沿原单核实。新依据续期挂对应的 RENEW 实际行，不能覆盖上一版依据 |
| 本批实际交接、验收或退料 | `inventory_batch / batchId / document` 或 `inventory_return / returnId / handoff` | 核本次目标仓、真实原单、用途和对应版本。不能把某一批的影像当原单所有批次的凭据 |
| 签收影像 | `inventory_fulfillment / 签收组首行ID / signature` | 正式电子签收在本人 SIGN 行。实际签收组使用同一处绑定。只有能看完整位置的人可查该位置的清单和总数 |
| 已交后补件 | `inventory_follow_up / 本次补件办理行ID / attachment` | 该行关联实际原件或签收行。沿原单显示补传结果，每次办理有不同位置，不能用旧绑定核销新义务 |
| 调整、撤回与更正凭据 | `inventory_approval / approvalId / basis`，撤回或更正按实际履行组或 count_record 的核准依据位置 | 先由业务确认该单、该次动作、关联行和附件用途。不同可见范围分位置，不用一个大附件集合再逐张删去不应显示的内容 |

位置是 `FileBusinessReference(businessType,businessId,businessField)` 的三项，规范十进制 ID，均由服务端构造，严格匹配。允许同位置多件，单件不得正式绑定到第二位置。不复制文件元数据、物理路径或存储标识到 L3。按单独位置查本次补件，不靠列表顺序判断归属，不增一张 L3 文件映射表。

### 上传、绑定和读取

1. **预传。** 同源 multipart 只接一件文件、获准用途及可验证的仓/单上下文。客户端不提交内部路径和操作者。核真实权限后结束短读，确保无活动事务、无事务同步，调用 `upload(new UploadFileCommand(GLOBAL,purpose,originalName,contentType,declaredSize),stream)` 并由调用方关流。用途按白名单生成，例如 `inv.issue.w3`，已有单时可带其受权定位。UPLOAD 回调只有用途等事实，不能声称已核尚未存在的正式目标。回用户临时 ID、净化后的名称、状态和到期时间，丢响应不能认定已绑。
2. **正式绑定。** 先按原单和位置核权，在库存写事务内取得真实目标，按文件 ID 稳定顺序调用 `bind(new BindFileCommand(GLOBAL,fileId,position))`。在唯一的 `FileAuthorizationExtService` 用本次业务预期和[真实回调](../../../platform-parent/platform-capability/capability-file/capability-file-api/src/main/java/com/platform/capability/file/api/dto/FileAuthorizationRequest.java)比对 JWT、主体、GLOBAL、上传人、场景、仓、文件 ID、状态、实际目的和完整 target。不得依赖外层事务看不到的独立读快照来查新单。禁止只比 owner 或只比业务类型。
3. **核实结果。** [默认绑定](../../../platform-parent/platform-capability/capability-file/capability-file-starter/src/main/java/com/platform/capability/file/internal/service/DefaultFileManagementServiceImpl.java)加入同主库 REQUIRED，锁文件，临时件须未到期。平台对已 ACTIVE 的相同位置可幂等。业务只允许本次合法目标，不能用已绑定件冒充新增。核返回 ID、ACTIVE 与完整引用。任何一件异常、位置冲突、授权或 Audit 失败，库存事务整体失败。文件先前独立的上传仍在原生命周期内，可核未过期、未绑定且仍属本人的临时件再由人确认。不能把预传成功解释成业务成功。
4. **下载。** 沿具体原单先核完整位置和当前查阅资格。单个位置的列表用 `findByBusiness` 按页取。[LIST](../../../platform-parent/platform-capability/capability-file/capability-file-starter/src/main/java/com/platform/capability/file/internal/service/DefaultFileQueryServiceImpl.java) 回调里匹配的是 `query.reference()`，不会逐件回调兜底。若整位置不能获权，不发起该页查询。只读元数据才用 get。下载直接在无事务、无同步的边界用 open，DOWNLOAD 按实际 asset.reference 和本次获权位置核对，无须惯例式先 get 一遍。调用方关闭 FileContent，流失败不提供半份成功。已下载的内容无法事后收回。
5. **补件。** 交付后企业额外要求暂时存不上，先沿 C11 记交接、原件去向和补件责任，再上传。C11 在同一事务新增指向原业务的补件办理行，按新行 ID 绑定并结清。未成功仍待补，不反向取消有效原签和交货。若登记义务本身也未知，查原单及现场，保留原件直至核实。未授权给签收本人的附件不因 mine 或 team 而出现。
6. **错误。** FILE_EXPIRED 提示重传，BIND_CONFLICT 先核归属和上次业务，NOT_ACCESSIBLE 与缺失对外一致。过大 413、格式不支持 415、内容不符 422、繁忙或存储暂不可用 503。文件尚在流式读取或结果未知时未必能返回完整错误包，不能自动改名、删对象、重绑或把已选件移出提交。

### 文件运行条件与成本

- [File 指南](../../../platform-parent/docs/guides/l2/file.md#安装)和[运行校验](../../../platform-parent/platform-capability/capability-file/capability-file-starter/src/main/java/com/platform/capability/file/internal/configuration/FileRuntimeConfiguration.java)要求单一固定主库、同源 JDBC 管理器、Spring 管理的会话工厂、正确的分页拦截器、可信身份及唯一策略。正常模式确认 `platform.capability.file.enabled=true`、`tenant-enabled=false`、稳定的 storage-code 与真实 local.root-directory。开户工具若解析到 File，须显式关能力并验实际生效，不能使首次开户依赖业务卷和库存 SPI。
- D 建议从实际照片与扫描件出发，仅评估 jpg、jpeg、png、pdf。先用企业原件尺寸和手机样本核能否通过，不能只校验扩展名。平台默认单件 20 MiB、4 个上传名额、临时有效期 24 小时、上传处理超时 2 分钟，非本业务验收指标。平台对像素、格式和 PDF 结构另有边界，见[格式校验](../../../platform-parent/docs/guides/l2/file.md#格式与业务规则)。代理、Servlet、客户超时和暂存空间逐层对齐。默认在途原始暂存上界 80 MiB，另计 multipart、解析、持久发布和异常遗留。
- 按[私有存储契约](../../../platform-parent/docs/guides/l2/file.md#存储实例与部署)分开可信暂存与持久根，验证 0700、POSIX、硬链接、同步落盘、实例锁和物理身份。Web 静态目录禁止存且不直连用户路径。旧对象必须能沿旧存储编码恢复。重建空卷或仅恢复 MySQL 均不能放行。
- D 另需落实**谁做维护**。建议首版由受控运维在独占窗口用专用非 Web 身份和同版公共服务执行，不新增在线管理页面、开放 API 或自动调度平台。真实授权账号和职责由部署方指定，不使用固定管理员或借用浏览器 JWT。非 Web 身份接线按 [L1 上下文指南](../../../platform-parent/docs/guides/l1/mybatis.md)核对，不和客户端并行占用同一私有根。若企业要求不停机日常维护，需先确认同进程受信任务入口和锁边界，不能默认再起一个持卷实例。
- [维护服务](../../../platform-parent/platform-capability/capability-file/capability-file-api/src/main/java/com/platform/capability/file/api/service/FileMaintenanceService.java)在无外层事务时按域分别调用 reconcilePendingUploads、expireTemporaryFiles、purgeDeletedFiles，limit 为 1–100、afterId 从 0 开始。核准全域候选扫描与逐文件处理两次授权，单项按实际存储和状态处理，不能用用户下载权代替。记录 examined、completed、skipped、pendingReview、failed 和 nextAfterId，空批结束，之后从零复查失败。已有有效存储回执的 PENDING_UPLOAD 由平台核实推进。结果未知保留人工核查，禁止猜测删除。物理清理失败按原实例续办，库存不自动删除正式凭据。
- 当前同步写窗口可能覆盖上传解析和下载流，长请求会拖延撤权和后续业务。先在本应用测实际持锁边界、文件上限和超时，按实证处理。不能因传输慢就绕开现有认证/协调。若验证无法满足客户撤权时限，收窄允许的传输场景或改造协调均须重新评审，不能按已达标交付。

## 成功审计与失败边界

[Audit API](../../../platform-parent/docs/guides/l2/audit.md#商品调价与事务) 已有同主库 REQUIRED。现行仓库范围变更仅授权 `warehouse / scope.change / user`。拟在同一个 SPI 按精确事件分支，保留旧路径与拒绝用例。不要增加第二个 Audit 授权 Bean，更不能放开全部 APPEND。

| 实际操作 | 审计目标与证据 | 必记范围 |
| --- | --- | --- |
| C1、C2、C4、C7 首次实际记账 | QC、RK、CK 的 batch ID，退料为 return ID | 凡有实际增减，一次完整业务决定一个 SUCCESS，能定位同次全部源行和流水。部分行待入也保留实际去向 |
| C2 续入、C6、C7 续验、C10 | 当次首条实际履行 ID、补建实单 ID 或 count_record ID | 有实际增减必记。撤回与合办取消的同一事件能定位两项。仅核准有效交接变更建议也记，待 C |
| C9 | 本次 approval ID，经唯一来源查实际流水，合办可同时核登记和记账 | 执行必记。仅保存时由真实批复证明，是否另记按 C |
| C3、C5、C8、C11、C13 等非记账动作 | 原单、真实履行组、PD 现场记录或跟进记录 | 保留企业要求和既有必记项。建议在差额未清时决定放行另记 SUCCESS。未要求独立审计的日常通知、查阅、窗口刷新不因按钮存在而新增事件 |

**提交边界。** 实际持久化及文件绑定完成后，服务端构造 `AuditEventCommand` 交给 `AuditRecorderService.record`，例如 `GLOBAL, inventory, issue.withdraw, inventory_fulfillment, "805", SUCCESS, 出库撤回, {recordId:"805",lineCount:"2"}, null`。不把带冒号的权限码直接当审计动作。以真实业务目标和动作绑定本次预期，SPI 仅在这次调用、同一可信主体和事务中核 `APPEND`、完整命令、scope 及空查询字段，结束清理。保留入口人和实际授权人时，身份与事件时间由 Audit 确定。核正数 ID，[追加失败](../../../platform-parent/platform-capability/capability-audit/capability-audit-starter/src/main/java/com/platform/capability/audit/internal/service/DefaultAuditRecorderServiceImpl.java)须传播并回滚。不能依赖日志或事件 ID 推断已提交。

详情使用受限平面字符串映射，最多 32 项、每值 512 字符、紧凑 JSON 合计 8192 UTF-8 字节。只放稳定的业务定位、版本和分项数。实物证据、姓名、自由文本、文件内容、令牌、错误栈和完整请求不复制到审计。查阅仍按真实资源及当前权限，Audit 的 READ / LIST 不为库存自动开放。若需 FAILURE 或 DENIED，必须在原事务与同步均结束且确认未提交后，按单独批准的策略追加。失败保留原错误。提交不明只核结果，不补发成功事件。

## 客户端与路由

| 现有位置 | 拟议调整 | 不可破坏的条件 |
| --- | --- | --- |
| [AccessContextController](../../server/src/main/java/com/platform/reference/administration/AccessContextController.java)、[access.ts](../../web/src/api/access.ts)、[固定路由](../../web/src/router/modules/home.ts) | 以实际库存读权显示库存查询、业务单据、未完成，mine 显示我的领料。库存页面沿用现有布局、标题、面包屑及返回位置。明确新增的导航分组和固定子路由白名单 | 现有 SystemManagement、资料入口与个人中心不变。无权直达不得发数据请求。动作按钮与资源判定相互独立 |
| [权限目录](../../web/src/api/permissionDirectory.ts)、[现有授权策略](../../docs/administration.md) | 按管理动作与业务读写归类，更新每项影响说明、敏感性、可委派配置、保护和重新启用的受影响用户验证 | 用户、角色、菜单和数据范围不能互相替代。权限定义、策略和受控映射不一致必须在切换前发现 |
| [同源请求](../../web/src/utils/http/index.ts)、[身份状态](../../web/src/store/modules/auth.ts) | 复用同一 CSRF、Bearer、失效、并发刷新与退出路径。现有 `sendOnce` 默认按 [readReceipt](../../web/src/api/receipts.ts) 解管理结果。库存增加受路径限制的业务解析分支，显式区分结构化结果、上传和受控下载 | 不借用 grant 请求头、注册或封存。业务界面只见结果与原单号。已发写不随自动续期重放。缺少可靠结果按未知处理 |
| [反馈白名单](../../web/src/api/feedback.ts)、[管理异常适用包](../../server/src/main/java/com/platform/reference/administration/AdministrationWebAdvice.java) | 为库存路径声明独立请求参数、字段白名单和错误映射。支持提交前、已拒绝、确定成功、结果未知四种反馈。401/403 按现行身份逻辑 | 不把其他服务异常原文作为业务提示。换人、换号、授权世代失效、关闭窗口后忽略迟到结果。具体拒绝按[业务规则](inventory-actions.md#异常与查回)执行 |
| 列表、办理及弹窗 | 在 `web/src/views/inventory` 按四入口组织。共享必要的商品明细、数量核对与返回定位，不搭表单引擎。对版本使用字符串专用解码，避免与旧 catalog.ts 的 number 混用 | 表头与筛选一致，无码不办，实盘 0 和空值不同。错误能定位到行列，重算前后量。键盘可操作，窄屏能读单号、单位、余量与主要操作 |

**二进制分支。** 现有响应拦截器对非 JSON 丢弃 data，默认超时 10 秒。仅允许受控下载路径按二进制解码，仍检查最终同源和精确路径、成功状态及允许的媒体类型。遇错误 JSON 按受限大小解析，不把错误体下载成文件。显式 attachment、安全展示名、禁止嗅探和缓存，临时对象 URL 用后释放。上传与下载分别核实超时和中断，不改变所有 JSON 请求默认值。文件 ID 不构成授权，不将凭据或令牌写入 URL、本地存储及诊断。

## 一次正常出库的成本

**计量边界。** 假定王强与仓管是不同账号，仓管用已登录的同步请求续办一张存在的领料单，按[原 C4 输入](inventory-operations.md#关键报文)发一个商品。原行已有余额，查不到重复提交，无待核、无盘点、无需换据、无补件、不选文件。采用 B 的精确核验，非空有效权限集，SPI 不递归查询。只计进入本次 POST 到一次写成功的业务 SQL，含鉴权，不计连接设置、事务控制、登录、预览与成功后页面刷新。

| 经过什么 | 一次请求内的调用和表访问 | 假设的语句数 |
| --- | --- | --- |
| [Auth 在线校验](../../../platform-parent/platform-capability/capability-auth/capability-auth-starter/src/main/java/com/platform/capability/auth/internal/service/DefaultAuthSessionServiceImpl.java) | authenticate 一次。会话读取 1，GLOBAL 下 [在线资格](../../../platform-parent/platform-capability/capability-auth/capability-auth-starter/src/main/java/com/platform/capability/auth/internal/service/SessionEligibility.java) 经 User 查账户 1。两次令牌与会话比对使用同一行 | 2 读 |
| 操作者动作及人名 | 本人 effectivePermissions 一次，[真实资格](../../../platform-parent/platform-capability/capability-user/capability-user-starter/src/main/java/com/platform/capability/user/internal/service/DefaultUserAuthenticationServiceImpl.java) 前后各 1，有效权限集合 1。用同一集合判断 read 和 issue。另以 findById 取一次本人显示名 | 4 读 |
| 王强资格与快照 | findById 一次取当前账户 1。effectivePermissions 一次，目标资格前后 2、权限集合 1、两次 READ_EFFECTIVE 各核调用人 1，核 mine 和 sign。见[受限核人](#受限核人和身份衔接) | 6 读 |
| 范围、查重与锁定 | 本人仓范围主行共享锁和校验明细 2，本次 batch 唯一键 1，由原行定位 P 1，实仓含范围谓词与实品共享锁 2，仓品锁 1、活动盘点 1，原单头和原行 2 | 10 读 |
| 原据与已办进度 | 假定按已锁原行取最新依据、已扣、已撤、取消、待核等能在一条聚合语句内读清。各来源独立汇总。单纯为减少语句而使同一事实重复不合格 | 1 读 |
| L3 业务和 [Audit](../../../platform-parent/platform-capability/capability-audit/capability-audit-starter/src/main/java/com/platform/capability/audit/internal/service/DefaultAuditRecorderServiceImpl.java) | CK 头、实际行、推进原行版本、条件扣减、流水各一次。一次必记成功追加，回调核本事务已知事实 | 5＋1 写 |

合计假设为 **12 次平台读＋11 次 L3 读＋5 次 L3 写＋1 次审计写**。这里是组件分工的静态算例，不能据此设定验收门槛。对平台的顶层调用为一次认证、两次有效权限查询、两次用户资料读取和一次审计。内部仍有资格读和授权回调。若锁集能由请求中的商品 ID 定位并在锁内核准，可省原行预定位。若另读待核或续据，按实际增加。首次立单增加原单写，附件每件须调用 bind。多行重复同一人、原单、范围或同一组来源时分别按人、按单、按页批取，按序加锁和实际落账仍随目标增长。

**先试的合并。** 已得当前本人权限集，就地判断同一时点的多个动作。已有用户投影取称谓，不再为每行找一次人。原单行已锁，用行上原量配独立的履行合计。以 Q1–Q4 先取页再批读，明细历史按需续页。若只有一个判断，结合执行计划比较单项 hasPermission 与集合，不能把读全目录当默认优化。COST-10、COST-11 仍按原待办复核，库存不删平台资格前后核验，不改仓库列表的权限选择。

**先测的瓶颈。** 追踪同一请求的认证、授权、SQL、等待、事务、结果回读和页面刷新，分别记录语句、行数、往返、连接峰值和持锁时间。用同一业务量比较单行与一页多品、同人多行与多人、带文件与不带、撤权及查询竞争。注意 [Permission 独立快照](../../../platform-parent/platform-capability/capability-permission/capability-permission-starter/src/main/java/com/platform/capability/permission/internal/persistence/store/PermissionStore.java)、[User 独立已提交读](../../../platform-parent/platform-capability/capability-user/capability-user-starter/src/main/java/com/platform/capability/user/internal/persistence/store/UserStore.java) 与外层持有连接的重叠。两次顺序调用不等于同时占两条额外连接。无需写锁的查询保持短事务，禁止持业务连接等上传、下载或人工确认。若慢在扫描行数、N+1、连接池或入口串行，分别优化，不以减少 SQL 条数替代实测。成熟的行锁、条件更新和回滚实现路径明确，出错会错账，仍须高优先级实测。无来源的跨人首办、岗位范围和真实签收依据才是会改变方案的前提。

## 新装、增装与升级

依据[现行新装和增装](../../docs/getting-started.md#客户这次要执行什么)、[首次授权](../../docs/t04-deployment.md#3-执行并核对-v002)、[历史增量](../../sql/upgrade/README.md)及[统一 SQL 规范](../../../global-specification/engineering/sql-management.md)。下列是获批后的顺序。本轮未改 POM、清单、脚本或运行环境。

1. **定起点。** 盘清交付包、实际主库、上次成功清单、迁移及授权、存储卷和时区。沿用真实模块版本，先确认客户有无 File，包括曾裁剪但表和数据保留的情形。核对应制品原件和校验和、存量权限、仓范围和已持有 ALL 的人。先备份并演练还原，独占升级，旧入口全部退出。
2. **取原件。** 新装按目标 POM 和配置用 install，只执行各模块最终版。参考应用现状是五模块 19 表和 V001 的 8 表。若 D 采用当前 File，加一张 file_asset。本稿另列 13 张库存表。按该候选核应有的对象、字段、约束和原始记录，表数仅用于定位。升级用 upgrade 和原成功清单，实际首次新增 File 才加 `--add file`，按已查制品只取 `file_latest_V1.sql`。已装 V0 仅取 V1，V1 同版不重复执行。full 供审核归档，禁止最终版和升级链串行重放。
3. **建 L3 及开户。** 新客户在对应版本完整 V001 纳入库存结构，按现行开户与 V002 的次序处理实际首账户、系统角色、策略和仓范围。开户禁用不需的能力，回收临时身份。老客户只加本次 L3 所需表、索引及已批准权限增量，禁止重跑 V001、开户、V002 和已完成的历史脚本。保留升级前的实际授权和策略。历史实物导入须有获准时点、实盘与依据，按 C1 或单独批准的历史补记规则，不能把资料主档数量当余额。
4. **授权与联验。** 定义、中文标签、动作集合、策略、前端目录、部署检查表及相应检查同步。按上述候选增加 17 个定义与策略，保持原有核心动作和既有管理权。建议不把这 17 项直接绑定给原系统角色或全部有仓范围的人。由有当前管理资格的系统管理员将获批可委派项按 grant-v1 授予实际业务角色，另核目标范围。若需显式种入首批岗位，限已批对象和清单，事务内核真实 ID、作用域和写入结果。新装的定义数、策略数、首角色实际绑定数分别校验，不把原 28 处处换成 45。核无权普通用户、管理员、存量 ALL、停用后恢复、撤权后原单和跨仓负例。
5. **最小运行权。** 沿原模块和 [File 指南](../../../platform-parent/docs/guides/l2/file.md)给必要的实际数据库操作。库存不可变行只读与追加，余额、原单版本、可变签收对象和盘点控制仅更新必要列。验证锁定查询及关联写的数据库许可。运行账号不执行结构变更，不给物理删除库存历史的权限。部署、日常、文件维护身份和获准挂载分别核对。
6. **切换。** 在独立恢复环境对比目标新装与升级结构、原主档和有效权限。实启服务后核加载同版 SPI、首次建账、调整、撤权、受控取件、绑定回滚、必须审计和 D02。按同一业务时点还原库与文件卷，核引用、余额、流水、单据、授权和存储身份。完成后才把目标清单确认为新的成功基线。应用和文件卷同版交付，成功的 L2 清单不替代 L3 迁移记录。

以下为客户工程根目录下两种互斥的**准备示例**，须先在获批批次加入 File 实际依赖及导出项，核对对应输入路径。仅提取，不执行数据库操作。

```text
../platform-sql-exporter/export-sql.sh sql/export.properties --mode install --output target/delivery/t06-new
../platform-sql-exporter/export-sql.sh sql/export.properties --mode upgrade --baseline releases/last-success/db-version.properties --add file --output target/delivery/t06-add
```

**失败与退回。** DML 首错停止，未提交事务回滚。DDL 已部分生效先核实实际对象及已生效的授权，按已验证备份恢复或只补未完部分，保留旧成功清单。已发生真实收发时先停止相关写、盘清在途和实物、对照实际流水与有效批复，禁止整库倒退丢账。旧应用没有库存停用保护，不能只回滚程序后继续开放主档写。私有卷丢失或挂载错位时停止受影响办理，按同一恢复点恢复并逐项对账。不能通过改清单、删正式绑定或补造审计宣告成功。

### 出现问题先查哪里

- **当班人与主管。** 先查本次实际单号、明细、当时依据、已交实物和原单关联。无结果只说明尚未核实。确认成功才继续未办的那部分，出现争议沿 C11 交接。应用用 traceId 便于定位本次调用，不能将 traceId 当交货或记账证明。
- **应用维护人。** 沿[同源日志规则](../../docs/architecture.md#wp02-错误提示与办理结果)与 [BusinessEvents](../../server/src/main/java/com/platform/reference/administration/BusinessEvents.java) 只在事务已确认后报告必要的动作、结果及受控定位。拒绝、异常和未知区分记录。日志不可用不改变提交结果，更不能替代必记 Audit。排障分开观察等待同步入口、连接池、数据库锁、附件传输和提交的耗时。禁止打印完整查询、提交键、账号、请求体、凭据原文或存储路径。
- **交付与运维。** 错账先按[双向对账](inventory-data.md#一组未结事实服务三个入口)缩小到具体仓品及来源。查到断链、冲突授权、错挂卷或未核实的恢复点，暂停受影响入口，保留原始证据，核实后才能恢复。反复临时件超期或清理失败，查维护批次、存储余量与实际授权。撤权等待、文件告警和慢查询阈值按 F 的现场要求和实测设定。复用现有应用诊断和运维记录，无专门的库存监控服务。

**兼容窗口。** 部署期间只允许互相匹配的页面、服务包、数据库和卷进入写流量。旧页面重新登录后按新权限重新加载，不把原确认改写成新请求。升级保留已交付原因码含义、已存批复的执行和历史查回。接入后对管理端旧授权、商品仓库以及开户工具回归。新增能力的运维责任仅随实际交付发生。
