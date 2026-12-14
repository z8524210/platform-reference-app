# 管理后台使用说明

完成[新库部署与初始授权](t04-deployment.md)后，登录首账户。「系统管理」下的用户、角色、权限目录、组织、商品和仓库页面分别需要对应的查询权限。首账户已获系统管理角色和查看和维护全部仓库的范围。新库没有预置组织、商品或仓库。没有管理权限的账户仍可在个人中心验证原密码后改密。

## 建立基础资料

1. **建立组织。** 在「组织管理」选择「新增组织」创建顶级组织，在有效节点上选择「新增下级」。同级排序数字越小越靠前。用「编辑」修改名称、说明和排序，用「移动」将该组织及其下级移到有效的上级或顶级。不能移入自身或下级。停用前须先处理启用的下级、仍可能生效的任职，并将直接关联的启用仓库改归其他有效组织或停用。恢复时先启用上级。本版不提供岗位或任职管理。
2. **登记仓库。** 在「仓库管理」选择「新增仓库」，填写编码、名称，按名称或编码选择有效组织，可填写地址和说明。集中建档必须有查看、新增两个动作，仓库查看范围选「全部仓库」。不要求已有仓库维护范围。请凭成功回执核对仓库标识和资料，原筛选条件可能使新仓不在当前列表。编辑时可变更归属，原组织失效的停用仓库仍可保留原归属修改其他资料。启用前请恢复原组织及其上级，或改归有效组织。停用仓库保留已有授权。
3. **登记商品。** 商品可独立创建，无需预先关联仓库。在「商品管理」选择「新增商品」，填写编码、名称和基本计量单位，可填写说明。每件商品只有一种基本计量单位。普通编辑只能改名称与说明。若单位录入有误，请停用后用新编码重新创建。

组织、商品、仓库编码均区分大小写，各自在本类资料内唯一，创建后固定。编码为 1–80 位，首位是英文字母或数字，其余还可用点、下划线和短横线。名称最长 120 字，说明最长 500 字，商品单位最长 32 字，仓库地址最长 255 字。

商品、仓库均可用编码或名称的一部分配合启停状态查询，选择「详情」查看当前资料。停用后仍可查询和编辑，不提供删除，原编码继续占用。保存时若提示资料变化，请关闭窗口、刷新列表后重新核对。库存增减和结存不在本版范围内。

## 给同事开通职责

1. 在用户管理创建普通账户。在角色管理新建空角色，编码创建后固定。默认策略已就绪。
2. 在权限分配中选择所需动作。用户查询人员只需 `user:read`。人事管理员选它及 `user:create`、`user:update`、`user:disable`、`user:restore`。IT 运维选 `user:read` 和 `user:reset-password`。商品维护人员可选 `product:read` 并按职责添加新增、编辑或启停。每次绑定单独提交。
3. 在用户管理找到目标账户，打开「角色」并授予。普通查询角色直接确认即可。含敏感权限的角色按[敏感授权确认](#敏感授权确认)核对风险。只有具备相应管理资格的系统管理员可分配角色，普通管理人员不能继续授权。
4. 用户按当前权限和目标资格看到操作。人事可以维护普通账户，运维可以重置普通账户密码。普通管理人员不能借管理入口修改其他受保护账户的资料、启停或重置其密码。本人有资料修改权限时可修改普通资料，不能管理重置或停用自己。头像位置显示昵称首字，编辑保留原头像。并发修改冲突时重新打开资料核对。上传留待 T07。

系统管理员也必须持有当前有效动作。可管理其他敏感账户。GLOBAL 的 `system-admin` 资料、状态、授权及成员关系受保护，不可在线修改。系统账户不可通过管理入口重置、启停或由他人编辑。系统账户本人使用个人中心改密。停用、恢复或密码变更后需重新登录。一般角色和权限变化在下一次请求生效，页面尚未更新时可刷新。

## 给同事开通仓库

**先核对岗位。** 角色提供查看、新增、编辑、启停等动作，个人范围决定动作可以落在哪些仓库。只调整一个同事的职责时，到「用户管理」调整个人角色。修改共享角色会影响所有关联成员。组织移动、任职和角色名称不会自动给出仓库范围。查看仓库归属及办理选择无需整棵组织树的读取权。

| 办理需求 | 角色中需要的动作 | 仓库查看范围 | 已有仓库维护范围 | 办完后怎么核对 |
| --- | --- | --- | --- | --- |
| 小李只看北京 | 查看 | 指定北京 | 不分配 | 可看北京详情，列表不含上海 |
| 王五看全部，只改北京地址 | 查看、编辑 | 全部仓库 | 指定北京 | 北京可编辑，上海及未来新仓只读，不允许启停 |
| 总部资料员集中建档 | 查看、新增 | 全部仓库 | 不分配 | 能选择有效组织、建档、核对新仓，不能修改或启停 |
| 收回全部仓库访问 | 同时核对不再需要的角色 | 不分配 | 不分配 | 仍有查看动作时列表为空，原会话再请求也不能查看原仓 |

**怎样配置王五。** 以有系统治理资格、仓库授权管理动作、全部仓库查看范围及相应人员读取资格的管理员登录。打开授权页核对名单还需读取仓库资料。授权管理本身不需要维护任何仓库。禁止为本人或系统账户办理。标准部署只建立首位系统管理员，不能在这里开设独立的治理管理员。

1. 打开「用户管理 → 王五 → 仓库授权」。核实原配置及角色后，把「仓库查看范围」设为「全部仓库」。
2. 「已有仓库维护范围」选「指定仓库」，按编码或名称找到北京并勾选维护。搜索和翻页保留选择。打开已选清单确认只有北京。维护范围还需配合编辑或启停动作才生效。
3. 选择「核对变更」，先看员工是否会获得或失去新增仓库资格，再核对仓库名单和未来新增仓库是否自动包含。员工已有修改和启停权限时，扩大维护范围可能让两项权限同时在新纳入的仓库生效。任一范围扩大到全部，或已有敏感配置且增加范围时，核实账户安全并勾选风险提示。停用的角色和权限仍可能恢复。点「确认保存」一次，两套范围一起生效。
4. 在回执中核对查看和维护范围，点「完成」即可。需要复查时可点「查看当前授权」。读取失败不影响已确认的保存结果。如果提示无法确认保存结果，先核对当前授权，避免重复提交。
5. 请王五刷新仓库列表，在北京、上海各看一行，确认北京可编辑、上海只读。已打开的旧页面不会远程清空。筛选后只看到只读仓库，不能据此判断王五没有可维护的仓库。

**指定与全部。** 每套指定范围最多 100 个。勾选全部现有仓库只固定这份名单。「全部仓库」还覆盖未来新增。维护必须在查看范围内。移除可维护仓库的查看资格时，先核对将同步收回的维护资格，也可取消并保留原选择。把查看名单复制给维护只改变本次草稿。复制「全部仓库」会把未来仓库也纳入维护。以后单独扩大查看范围不会自动扩大维护。只收回维护时，将维护设为「不分配」并保持查看原样。

**有新增动作却不能建档。** 本应用由总部集中建档。查看动作决定仓库页面入口，即使已有新增动作，也要有查看动作并选择「全部仓库」才能建档。指定全选仍不满足。日常新增需求请交给集中建档人员。确实承担建档职责时，请管理员核对两项动作及查看范围，无需增加维护权限。收回全部查看、停用相关动作或解除最后一个有效来源，均可能失去建档资格。授权条件满足后还要选择有效组织。新建不会给本人追加维护范围。

### 调岗与异常处理

以北京维护员改任上海查询员为例，提前登记不提前撤权。经办人在约定生效时间核对北京维护角色、其他角色是否也提供编辑或启停、原查看与维护名单，以及上海岗位只读要求。确认新旧动作组合和过渡步骤均安全后，一次将查看改成仅上海、维护改成「不分配」，再解除不需要的个人角色。保留或补齐获准的查看动作。确认北京不可见、上海只读，并检查重复的动作来源。

如果某项旧动作会随新范围立即生效，先收回相关动作或范围，再建立新资格。停用账户只能收缩或撤销，北京换上海即使数量相同也属于增加。不能把停用、换仓、恢复作为固定步骤。确实需要暂停访问时，由负责人落实受控核对，再按已批准条件恢复。

角色和范围分别提交。若范围已收缩，角色解除失败，先保留已完成的安全收缩，记录仍生效的角色和缺失的新资格，交给相应管理员继续办理。不得自动恢复旧岗位授权。若仍可访问不应再看的资料，及时联系负责人控制访问。读取不完整时由有权人员核对，不能把未能核实说成没有配置。

- 收到未变化回执时，无新增版本或流水。其他管理员已修改时，重新读取当前授权，比较草稿和当前配置，再决定是否继续。
- 提交响应中断时，先重新读取。即使当前配置与预期一致，也只能确认当前状态。需要证明这次操作时，由获准人员核对审计，避免重复提交。新建仓库回执丢失时，先按唯一编码查询。

## 敏感授权确认

- **给账户授予角色**。在「确认授予角色」中核对用户名、昵称、角色及敏感权限。勾选「我已核实账户情况，并了解本次授权风险。」再确认。无需重输用户名或设置新密码。普通角色只需一次正常确认。
- **给角色添加敏感权限**。直接进入「角色管理 → 权限分配」。无成员时阅读提示后确认。有成员时核对关联总人数和当前新增有效权限的人数，逐字输入 `我已了解该风险` 才能确认。保留原成员。停用账户、角色或权限恢复后也可能生效。已通过其他角色拥有同项权限的账户不重复计算为新增。
- **启用角色或权限**。存在新增有效敏感授权时要勾选确认。停用和解除照常确认。取消时清空输入。影响变化时服务端拒绝旧确认，页面重新读取最新范围，请重新判断后提交。若操作结果未知，先查当前关系，禁止盲目重试。

系统始终核对身份、当前有效动作、系统角色资格、目标保护和允许委派范围。确认不能突破禁止自授、系统账户或核心权限保护。正常授权不改密、不递增资格版本、不撤销已有会话。**原密码、有效访问令牌和刷新会话可能继续使用，持有者可能立即获得新增权限。** 管理员负责评估剩余风险。确认记录只能证明完成确认，不能证明凭据未泄漏或账户未被接管。

有泄漏风险时先暂停授权，核实归属，按权限使用管理员重置或本人凭原密码改密。成功改密会递增资格版本，旧会话后续在线核验不再通过。当前应用提供本人退出，没有新增管理员会话撤销入口。敏感授予不依赖密码重置权限。

## 权限目录

系统初始化 27 项启用的权限。6 项查询和 11 项普通业务写入默认允许分给普通角色，另外 10 项核心管理权限禁止分配。授予写动作不会自动授予进入相应页面的查询动作。

| 编码 | 在线启停 | 默认允许分配 | 账户保护 |
| --- | --- | --- | --- |
| `user:read`、`role:read`、`permission:read` | 不可 | 是 | 默认普通，可额外保护 |
| `product:read`、`warehouse:read`、`organization:read` | 不可 | 是 | 默认普通，可额外保护 |
| `user:create`、`user:update`、`user:disable`、`user:restore`、`user:reset-password` | 可 | 是 | 强制 |
| `product:create`、`product:update`、`product:status` | 可 | 是 | 强制 |
| `warehouse:create`、`warehouse:update`、`warehouse:status` | 可 | 是 | 强制 |
| `role:create`、`role:update`、`role:enable`、`role:disable` | 不可 | 永久禁止 | 强制 |
| `role:permission:manage`、`user:role:manage`、`permission:status:manage`、`permission:policy:manage` | 不可 | 永久禁止 | 强制 |
| `organization:manage`、`warehouse:scope:manage` | 不可 | 永久禁止 | 强制 |

- **功能状态**影响所有角色，包括系统管理员。停用保留关系，重新启用恢复符合条件的原有授权。停用角色或单项权限都不会解除账户保护。
- **允许分配**决定系统管理员可给普通角色配置什么。打开不会自动授予。关闭前须在角色管理解除提示中的全部绑定，停用角色也要处理。系统不会代为解绑。
- **账户保护**限制普通管理人员操作持有者，不改变业务权限。增加保护不能消除过去的泄漏，必要时另行核实和重置。取消可能降低保护，仍有其他受保护权限则继续保护。扩展敏感查询也参与授权提示和恢复核对。

## HTTP 接口

所有业务 ID 以十进制字符串交付。分页使用从 1 开始的 `pageNumber` 和正数 `pageSize`，返回 `data.request`、`data.totalItems` 和 `data.items`。管理和本人接口使用在线 Bearer，写入另需可信 Origin、CSRF Cookie 与匹配的 `X-XSRF-TOKEN`。操作者由可信身份提供。400 输入异常，401 身份失效，403 拒绝操作，404 可公开的目标缺失，409 状态冲突，503 存储或权威依赖异常。

### 基础资料

以下路径均相对 `/api/admin`。三个模块的写入只返回 `id` 和 `version`，不附带详情。修改、移动、启停均要求提交当前正整数版本。可选说明、地址传 null 表示清空。只读接口不授予写权限。

| 方法与路径 | 动作及输入 |
| --- | --- |
| GET /organizations | organization:read，按层返回全部节点，根的 parentId 为 null |
| POST /organizations | organization:manage，parentId、code、name、description、sortOrder，根节点传 null 父标识 |
| PUT /organizations/{id}、PUT /organizations/{id}/move | organization:manage，资料传 name、description、sortOrder，移动传 parentId，均含 version |
| GET /products、GET /warehouses | 对应 read 动作，支持分页及可选 keyword、enabled，仓库总数和当前页受同一查看范围约束，行内 canEdit、canToggle 由后端结合动作及维护范围计算 |
| GET /products/{id}、GET /warehouses/{id} | 对应 read 动作，返回当前详情。仓库不存在与超出范围统一返回 403 |
| GET /warehouses/organizations | 新增需 warehouse:create、warehouse:read 和全部仓库查看范围，编辑传 warehouseId 并核对 warehouse:update 及该仓维护范围。只返回有效选项的 id、code、name |
| POST /products、PUT /products/{id} | product:create 传 code、name、unit、description，product:update 传 version、name、description |
| POST /warehouses、PUT /warehouses/{id} | warehouse:create 另需 warehouse:read 和全部仓库查看范围，warehouse:update 另需目标仓库维护资格。两者均传 name、organizationId、address、description，创建加 code，编辑加 version |
| PUT /organizations/{id}/status、PUT /products/{id}/status、PUT /warehouses/{id}/status | 依次为 organization:manage、product:status、warehouse:status，均传 version 和 enabled。仓库另需目标维护范围 |

### 用户仓库授权

基址为 `/api/admin/users/{id}/warehouse-scope`。操作者需要系统管理资格、`warehouse:scope:manage`、显式全部仓库查看范围，以及读取目标账户和仓库资料的权限。选择仓库复用已有仓库列表。

| 方法 | 协议 |
| --- | --- |
| GET 基址 | 返回 read、write 两套范围、十进制字符串 version 和指定集合对应的 warehouses。缺记录时均为 NONE、空集合和版本 "0" |
| POST 基址下的 /impact | 传 read、write 和原 version。每套都须传 mode 及 warehouseIds。SPECIFIED 传非空唯一的正整数编号字符串数组，ALL 和 NONE 传空数组。返回 changed、requiresCheck、sensitive、fingerprint 及 creationBefore、creationAfter，后两项为 null 时不能判定 |
| PUT 基址 | 提交同一方案和 fingerprint。须勾选时 confirmed 为 true，普通确认为 false。成功结果为是否实际变更。版本或确认失效返回 409 |

旧单范围报文需刷新或升级客户端。角色授予、权限绑定、启用预览附带 warehouseImpact。解除关系前在相应关系路径下 GET removal-impact，停用前在角色或权限路径下 GET disable-impact，恢复账户前在用户路径下 GET restore-impact。这些只读提示按当前启用来源核对，不能替代最终写入授权。

### 用户、角色与权限目录

| 方法与路径 | 动作及输入 |
| --- | --- |
| GET /api/auth/me、GET /api/auth/access-context | 当前身份、权限及菜单，canCreateWarehouse 仅用于显示创建按钮 |
| PUT /api/account/password | currentPassword、newPassword，204 |
| GET /api/admin/users、GET /api/admin/users/{id} | user:read，actions 为当前可操作编码，protectedAccount 对无角色管理资格者为 null |
| POST /api/admin/users | username、password、profile，user:create |
| PUT /api/admin/users/{id}/profile | nickname、phone、email 和可选原快照 original，user:update。保留服务端头像，旧客户端 avatar 不再用于替换 |
| PUT /api/admin/users/{id}/status | status 为 DISABLED 或 NORMAL，user:disable 或 user:restore，204 |
| POST /api/admin/users/{id}/reset-password | newPassword，user:reset-password，204 |
| GET /api/admin/roles、GET /api/admin/roles/{id} | role:read，列表或详情 |
| POST /api/admin/roles、PUT /api/admin/roles/{id} | 创建 code、name、description，编辑 name、description，role:create 或 role:update |
| PUT /api/admin/roles/{id}/status | enabled，role:enable 或 role:disable |
| GET /api/admin/permissions | permission:read，返回 enabled、delegable、sensitive 和 statusMutable、delegationMutable、protectionMutable。可变标志只描述系统约束 |
| PUT /api/admin/permissions/{id}/status | enabled 布尔值，permission:status:manage，204 |
| PUT /api/admin/permissions/{id}/policy | expected 为该属性原布尔值，另传 delegable 或 additionalSensitive 中一项，permission:policy:manage，204。冲突返回 409 和业务说明 |
| GET /api/admin/roles/{id}/permissions | 已配置权限及策略，role:permission:manage |
| PUT 或 DELETE /api/admin/roles/{id}/permissions/{permissionId} | 单项绑定或解除，role:permission:manage |
| GET /api/admin/users/{id}/roles | 已配置角色，user:role:manage |
| PUT 或 DELETE /api/admin/users/{id}/roles/{roleId} | user:role:manage，普通授予及撤销无请求体 |

上述两类授权及两类状态 PUT 路径末尾追加 `/impact` 后用 GET 读取授予或启用预览。返回 label、sensitive、descriptions、accounts、effective、kind、fingerprint。仅敏感操作使用人数摘要。预览仍需动作和系统管理资格。读取角色详情需角色查询，账户详情和影响分页需用户查询。权限目录和用户角色关系按原入口限制。业务 ID 来自路径，不接受额外主体或权限字段。

| kind | 授予或绑定的 PUT 请求体 |
| --- | --- |
| NONE | 无需确认字段 |
| NOTICE | 预览的 fingerprint 和 answer 为 NOTICE |
| CHECK | 预览的 fingerprint 和 answer 为 CHECK |
| TEXT | 预览的 fingerprint 和 answer 为 我已了解该风险 |

启用时将同一对象置于 `confirmation`，与 `enabled: true` 一起发送。停用只传 `enabled: false`。关系接口的布尔结果表示是否实际变化。缺失、错误或不匹配的必要确认返回 409。旧交接请求不再支持，前后端须成套升级。
