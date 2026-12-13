# 管理后台使用说明

完成 [新库部署与初始授权](t04-deployment.md)后，登录首账户。系统管理下的用户、角色和权限目录页面分别需要对应的查询权限。授权影响全局用户资料，请按职责控制可见范围。没有管理权限的账户仍可在个人中心验证原密码后改密。

## 给同事开通职责

1. 在用户管理创建普通账户。在角色管理新建空角色，编码创建后固定。默认策略已就绪。
2. 在权限分配中选择所需动作。查询人员只需 `user:read`。人事管理员选它及 `user:create`、`user:update`、`user:disable`、`user:restore`。IT 运维选 `user:read` 和 `user:reset-password`。每次绑定单独提交。
3. 在用户管理找到目标账户，打开「角色」并授予。普通查询角色直接确认即可。含敏感权限的角色按下节核对风险。仅角色管理资格允许改变授权关系，普通管理人员不能继续授权。
4. 用户按当前权限和目标资格看到操作。人事可以维护普通账户，运维可以重置普通账户密码。普通管理人员不能借管理入口修改其他受保护账户的资料、启停或重置其密码。本人有资料修改权限时可修改普通资料，不能管理重置或停用自己。头像位置显示昵称首字，编辑保留原头像。并发修改冲突时重新打开资料核对。上传留待 T07。

系统管理员也必须持有当前有效动作。可管理其他敏感账户。GLOBAL 的 `system-admin` 资料、状态、授权及成员关系受保护，不可在线修改。系统账户不可通过管理入口重置、启停或由他人编辑。系统账户本人使用个人中心改密。停用、恢复或密码变更后需重新登录。一般角色和权限变化在下一次请求生效，页面尚未更新时可刷新。

## 敏感授权确认

- **给账户授予角色**。在「确认授予角色」中核对用户名、昵称、角色及敏感权限。勾选「我已核实账户情况，并了解本次授权风险。」再确认。无需重输用户名或设置新密码。普通角色只需一次正常确认。
- **给角色添加敏感权限**。直接进入「角色管理 → 权限分配」。无成员时阅读提示后确认。有成员时核对关联总人数和当前新增有效权限的人数，逐字输入 `我已了解该风险` 才能确认。保留原成员。停用账户、角色或权限恢复后也可能生效。已通过其他角色拥有同项权限的账户不重复计算为新增。
- **启用角色或权限**。存在新增有效敏感授权时要勾选确认。停用和解除照常确认。取消时清空输入。影响变化时服务端拒绝旧确认，页面重新读取最新范围，请重新判断后提交。若操作结果未知，先查当前关系，禁止盲目重试。

系统始终核对身份、当前有效动作、系统角色资格、目标保护和允许委派范围。确认不能突破禁止自授、系统账户或核心权限保护。正常授权不改密、不递增资格版本、不撤销已有会话。**原密码、有效访问令牌和刷新会话可能继续使用，持有者可能立即获得新增权限。** 管理员负责评估剩余风险。确认记录只能证明完成确认，不能证明凭据未泄漏或账户未被接管。

有泄漏风险时先暂停授权，核实归属，按权限使用管理员重置或本人凭原密码改密。成功改密会递增资格版本，旧会话后续在线核验不再通过。当前应用提供本人退出，没有新增管理员会话撤销入口。敏感授予不依赖密码重置权限。

## 权限目录

| 编码 | 在线启停 | 默认允许分配 | 账户保护 |
| --- | --- | --- | --- |
| `user:read`、`role:read`、`permission:read` | 不可 | 是 | 默认普通，可额外保护 |
| `user:create`、`user:update`、`user:disable`、`user:restore`、`user:reset-password` | 可 | 是 | 强制 |
| `role:create`、`role:update`、`role:enable`、`role:disable` | 不可 | 永久禁止 | 强制 |
| `role:permission:manage`、`user:role:manage`、`permission:status:manage`、`permission:policy:manage` | 不可 | 永久禁止 | 强制 |

- **功能状态**影响所有角色，包括系统管理员。停用保留关系，重新启用恢复符合条件的原有授权。停用角色或单项权限都不会解除账户保护。
- **允许分配**决定系统管理员可给普通角色配置什么。打开不会自动授予。关闭前须在角色管理解除提示中的全部绑定，停用角色也要处理。系统不会代为解绑。
- **账户保护**限制普通管理人员操作持有者，不改变业务权限。增加保护不能消除过去的泄漏，必要时另行核实和重置。取消可能降低保护，仍有其他受保护权限则继续保护。扩展敏感查询也参与授权提示和恢复核对。

## HTTP 接口

所有业务 ID 以十进制字符串交付。分页使用从 1 开始的 `pageNumber` 和正数 `pageSize`，返回 `data.request`、`totalItems` 和 `items`。管理和本人接口使用在线 Bearer，写入另需可信 Origin、CSRF Cookie 与匹配的 `X-XSRF-TOKEN`。操作者由可信身份提供。400 输入异常，401 身份失效，403 拒绝操作，409 状态冲突，503 权威依赖异常。

| 方法与路径 | 动作及输入 |
| --- | --- |
| GET /api/auth/me、GET /api/auth/access-context | 当前身份、权限及菜单 |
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
