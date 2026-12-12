# 管理后台使用说明

完成 [R02 部署](t04-deployment.md)后，登录首账户。系统管理下的用户、角色和权限目录页面分别需要对应的查询权限。授权影响全局用户资料，请按职责控制可见范围。没有管理权限的账户仍可在个人中心验证原密码后改密。

## 给同事开通职责

1. 在用户管理创建普通账户。在角色管理新建空角色，编码创建后固定。默认策略已就绪。
2. 在权限分配中选择所需动作。查询人员只需 `user:read`。人事管理员选它及 `user:create`、`user:update`、`user:disable`、`user:restore`。IT 运维选 `user:read` 和 `user:reset-password`。每次绑定单独提交。
3. 在用户管理找到目标账户，打开「角色」并授予。普通查询角色直接确认即可。受保护角色按下节完成交接。仅角色管理资格允许改变授权关系，普通管理人员不能继续授权。
4. 用户按当前权限和目标资格看到操作。人事可以维护普通账户，运维可以重置普通账户密码。普通管理人员不能借管理入口修改其他受保护账户的资料、启停或重置其密码。本人有资料修改权限时可修改普通资料，不能管理重置或停用自己。头像位置显示昵称首字，编辑保留原头像。并发修改冲突时重新打开资料核对。上传留待 T07。

系统管理员也必须持有当前有效动作。可管理其他敏感账户。GLOBAL 的 `system-admin` 资料、状态、授权及成员关系受保护，不可在线修改。系统账户不可通过管理入口重置、启停或由他人编辑。系统账户本人使用个人中心改密。停用、恢复或密码变更后需重新登录。一般角色和权限变化在下一次请求生效，页面尚未更新时可刷新。

## 敏感角色交接

有成员的角色不能直接增加受保护权限。先创建空角色并配置权限，再逐个授予。授予者需具有系统资格、用户角色管理、用户查询和重置密码权限。请先通过组织认可的方式核实账户归属，在交接窗口输入核实后的用户名和独立生成的全新密码。系统校验目标匹配、密码策略和与当前密码的差异，原子提交重置及授予。原密码和旧会话随即失效。每次授予含敏感项的角色都要这样做，包括额外保护的查询和已停用的权限。

只在成功后通过受控渠道向本人交付新密码，建议本人首次登录后改密。线下归属核实及交付由系统管理员负责，应用无法验证实际收件人。若重置功能全局停用，先经授权恢复。明确失败时重置和授权一起回滚。网络中断或提交结果未知时先核对角色关系和账户可用性，不能盲目重复授予。必要时由有权限的系统管理员另行重置。

## 权限目录

| 编码 | 在线启停 | 默认允许分配 | 账户保护 |
| --- | --- | --- | --- |
| `user:read`、`role:read`、`permission:read` | 不可 | 是 | 默认普通，可额外保护 |
| `user:create`、`user:update`、`user:disable`、`user:restore`、`user:reset-password` | 可 | 是 | 强制 |
| `role:create`、`role:update`、`role:enable`、`role:disable` | 不可 | 永久禁止 | 强制 |
| `role:permission:manage`、`user:role:manage`、`permission:status:manage`、`permission:policy:manage` | 不可 | 永久禁止 | 强制 |

- **功能状态**影响所有角色，包括系统管理员。停用保留关系，重新启用恢复符合条件的原有授权。停用角色或单项权限都不会解除账户保护。
- **允许分配**决定系统管理员可给普通角色配置什么。打开不会自动授予。关闭前须在角色管理解除提示中的全部绑定，停用角色也要处理。系统不会代为解绑。
- **账户保护**限制普通管理人员操作持有者，不改变业务权限。增加保护不能消除过去的泄漏，必要时另行核实和重置。取消可能降低保护，仍有其他受保护权限则继续保护。含额外保护查询的停用角色如已有成员，先移除成员，启用后逐人重新交接。仅含强制敏感动作的角色在交接后可正常停用和恢复。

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
| PUT /api/admin/permissions/{id}/status | 仅 enabled 布尔值，permission:status:manage，204 |
| PUT /api/admin/permissions/{id}/policy | expected 为该属性原布尔值，另传 delegable 或 additionalSensitive 中一项，permission:policy:manage，204。冲突返回 409 和业务说明 |
| GET /api/admin/roles/{id}/permissions | 已配置权限及策略，role:permission:manage |
| PUT 或 DELETE /api/admin/roles/{id}/permissions/{permissionId} | 单项绑定或解除，role:permission:manage |
| GET /api/admin/users/{id}/roles | 已配置角色，user:role:manage |
| GET /api/admin/roles/{id}/handover-required | user:role:manage，返回布尔提示，提交时重新判定 |
| PUT 或 DELETE /api/admin/users/{id}/roles/{roleId} | user:role:manage，授予敏感角色另传 username 和 newPassword。普通授予及撤销无请求体 |

关联操作的布尔结果表示是否实际变化。敏感角色重复授予不会再次改密。列表与详情用于渲染按钮，写入完成后重新读取。前后端须成套升级。
