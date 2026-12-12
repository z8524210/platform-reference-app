# 使用基础管理后台

完成[首次部署和授权](t04-deployment.md)后，以获批的首账户登录。登录后可访问工程概览和个人中心。系统管理分组只显示当前账户有权查询的页面。

## 给同事开通用户查询

1. 打开「系统管理 → 用户管理」，点击「创建用户」，填写用户名、初始密码和资料。通过受控渠道交付凭据。
2. 打开「角色管理」创建普通角色。角色编码创建后固定，可以修改名称和说明。
3. 在该角色的「权限分配」中绑定 `user:read`。只有明确显示可委派的权限可以分给普通角色。
4. 回到「用户管理」，从目标用户的「角色」入口授予刚创建的角色。各次绑定或撤销分别提交，遇错后刷新查看已保存的关系。
5. 让该用户登录。用户可以看全局用户列表、分页和详情。此权限会展示账户资料，授予前须确认该读取范围符合业务需要。

收回访问时，可以撤销用户的角色，或解除角色与权限的绑定。停用角色会同时影响所有持有者，恢复时会重新评估配置的权限。多角色产生的权限取并集，从一个角色解除某项权限后，其他角色仍可能授予同一权限。已提交变更在下一次受保护请求生效。页面会刷新访问上下文，访问资格已消失时回到概览。

## 账户和管理边界

- 「用户管理」可查看详情、编辑资料、停用、恢复和重置其他普通账户的密码。本人使用「个人中心」验证原密码后改密。停用、成功改密和重置密码会改变账户资格版本，原会话随后的在线检查会失败，恢复账户后需重新登录。
- 「权限目录」展示业务编码、名称、说明、分类、状态和委派范围。目录内容由部署版本维护。普通角色可委派的集合为 `user:read`、`role:read`、`permission:read`。
- 角色授权、用户授权及敏感账户管理均要求操作者具备相应有效动作权限及有效的全局系统管理角色。全局 `system-admin` 角色的资料、启停、权限绑定和成员关系由系统保护。持有受保护关系的账户不能经普通管理入口停用或被重置密码，仍可验证原密码后修改本人密码。
- 无权限请求返回 403。令牌或会话失效返回 401。输入异常通常返回 400，状态或唯一性冲突返回 409，权威存储或资格服务故障通常返回 503。保存后连接中断时应先重新查询实际状态。页面按钮按权限控制展示，服务端独立授权每次请求。

## HTTP 接口

所有业务 ID 以十进制字符串交付。分页查询使用从 1 开始的 `pageNumber` 和正数 `pageSize`，返回标准信封中的 `data.request`、`totalItems` 和 `items`。所有管理路由和本人路由要求在线 Bearer 身份。写入还须提供可信 Origin、CSRF Cookie 和匹配的 `X-XSRF-TOKEN`。

| 方法与路径 | 动作及输入 |
| --- | --- |
| GET /api/auth/me、GET /api/auth/access-context | 当前身份及根据本人当前授权生成的权限编码和菜单 |
| PUT /api/account/password | 验证 currentPassword，设置 newPassword，成功 204 |
| GET /api/admin/users、GET /api/admin/users/{id} | 分页、用户详情，user:read |
| POST /api/admin/users | username、password、profile，user:create |
| PUT /api/admin/users/{id}/profile | 完整替换 profile 的 nickname、avatar、phone、email，user:update |
| PUT /api/admin/users/{id}/status | status 为 DISABLED 或 NORMAL，分别需要 user:disable 或 user:restore，成功 204 |
| POST /api/admin/users/{id}/reset-password | newPassword，user:reset-password，成功 204 |
| GET /api/admin/roles、GET /api/admin/roles/{id} | 分页、角色详情，role:read |
| POST /api/admin/roles、PUT /api/admin/roles/{id} | 创建使用 code、name、description，编辑限 name、description，分别需要 role:create 或 role:update |
| PUT /api/admin/roles/{id}/status | enabled 为 true 或 false，分别需要 role:enable 或 role:disable |
| GET /api/admin/permissions | 只读分页目录，permission:read |
| GET /api/admin/roles/{id}/permissions | 查询已配置权限，role:permission:manage |
| PUT 或 DELETE /api/admin/roles/{id}/permissions/{permissionId} | 单项绑定或解除，role:permission:manage |
| GET /api/admin/users/{id}/roles | 查询保存的角色关系，user:role:manage |
| PUT 或 DELETE /api/admin/users/{id}/roles/{roleId} | 单项授予或撤销，user:role:manage |

关联更新成功时的布尔结果表示本次是否发生实际变更。服务端只接受 GLOBAL 业务路径，操作者从可信上下文获得。数据库发布、故障恢复和后续增量权限的边界见[部署说明](t04-deployment.md)。
