## web/src/views/admin/UserManagement.vue

- `web/src/views/admin/UserManagement.vue:43` — 修改其他条件会让未改正的错误消失。已仅重验原错误字段。
- `web/src/views/admin/UserManagement.vue:193` — 多条件错误需先找到首错。已在渲染后定位首错，保留其他输入。
- `web/src/views/admin/UserManagement.vue:397` — 已关联 label、错误描述和无效状态，采用数字键盘和字符串编号。粘贴、组合输入、回车和清空均保留。
- `web/src/views/admin/UserManagement.vue:448` — 原转办说明未交代受限重置的接手人。已区分本人、其他账户、值守和结果不明，窄屏单列，滚动区可聚焦。

## web/src/api/userDirectory.ts

- `web/src/api/userDirectory.ts:24` — 最大长整数挤占错误提示。已改为短示例，仍按完整正整数范围校验。

## web/src/views/admin/WarehouseScopeDialog.vue

- `web/src/views/admin/WarehouseScopeDialog.vue:61` — 初始和改回原值仍可进入核对。已按两套范围的模式及集合内容判断，预览函数和按钮共用。
- `web/src/views/admin/WarehouseScopeDialog.vue:201` — 禁用态缺少原因。已加可见文字、状态通知和按钮描述，重新读取只在草稿未变时可用。

## web/src/views/admin/Permissions.vue 和 Roles.vue

- `web/src/views/admin/Permissions.vue:117` — 全局停用曾沿用其他角色可能提供的提示。已改为所有角色暂停、绑定和账户保护保留。
- `web/src/views/admin/Roles.vue:145` — 单角色停用保留其他角色可能生效的说明。

## web/src/views/admin/RolePermissions.vue 和 GrantDialog.vue

- `web/src/views/admin/RolePermissions.vue:335` — 解除影响曾分散、重复。现说明所有成员，连同完整绑定交给同一确认窗。
- `web/src/views/admin/GrantDialog.vue:27` — 记录和确认窗动词不一致。已统一为「添加权限」「解除权限」。名称与编码相同时不重复。
- `web/src/views/admin/GrantDialog.vue:149` — 解除后果改为带名称的列表，长行换行，滚动区可用键盘核对。保留独立确认和原敏感输入。
- `web/src/views/admin/GrantDialog.vue:233` — 危险操作悬停颜色偏浅。已复用深色令牌并补可见焦点。真实页面检查悬停和键盘焦点文字对比度至少 4.5∶1、焦点轮廓至少 3∶1。

## web/src/api/accountImpact.ts、rolePermissions.ts 和 useAdministration.ts

- `web/src/api/accountImpact.ts:44` — 筛选外绑定或启停已变化时，旧提示可能误导。已比对目标、动作、当前角色和全部绑定，冲突退回未核实。
- `web/src/api/rolePermissions.ts:87` — 解除完整读取后无法判断是否还可进目录、重置密码。逐项说明失去和保留的配置，不推断个人最终实权。
- `web/src/views/admin/useAdministration.ts:103` — 可选影响读取失败时明确缺证，保留有权岗位的收回路径。

## web/src/views/admin/GrantHistory.vue

- `web/src/views/admin/GrantHistory.vue:17` — 同资源多行容易同时出现忙态。现仅当前号显示进度，同资源其他操作互斥。
- `web/src/views/admin/GrantHistory.vue:78` — 列表错误可能遮住查号结果。已分开显示，经办人可确认收起。
- `web/src/views/admin/GrantHistory.vue:102` — 原行只有 ID。补登记名称和编码，旧行明示缺失，使用双向文本隔离、禁止翻译及长串折行。
- `web/src/views/admin/GrantHistory.vue:108` — 重复按钮缺少上下文。已将操作关联到本行动作、登记时间和对象，行内反馈单独通知。
- `web/src/views/admin/GrantHistory.vue:121` — 末页曾可继续空翻。已按可见下一条启用，底栏允许换行，窄屏按钮保留可触达高度。

## web/src/store/grantDesk.ts

- `web/src/store/grantDesk.ts:29` — 无时区时间按本机解析会遇到夏令时跳变。已保留部署日历时间，用 Intl 格式化。
- `web/src/store/grantDesk.ts:222` — 补页断线或重开可能抹去按号终态。已独立保留到同号读回、主动确认或身份重置。
- `web/src/store/grantDesk.ts:270` — 续页定位被代理丢弃可能把原页当下一页。检测已知前页同组尾号，保留原页并提示重读。
- `web/src/store/grantDesk.ts:350` — 「结果未变」易被当成当前配置。仅在回执号、目标、动作、结果和各时间均匹配时提示回执一致。
- `web/src/store/grantDesk.ts:435` — 登记成功后按资源和办理号可能重复计数。现立即合并为同号，翻页仍保留已见终态。

## web/src/api/grantProtocol.ts、feedback.ts 和 store/modules/auth.ts

- `web/src/api/grantProtocol.ts:237` — 验证新分页形状、历史标签和目标维度。缺失与格式错误分别处理。
- `web/src/api/feedback.ts:59` — 409 分流过宽曾干扰停用员工的角色分配处理。仅在历史入口匹配对应稳定错误和固定提示，已复测双窗口。
- `web/src/store/modules/auth.ts:557` — 定位只走指定读取入口的请求头。敏感定位不写 URL 或本地存储。辅助重读限角色与绑定两条路径。

## 规则与验证边界

按 web-design-guidelines 1.1.0 随附规则审阅本批变动文件，规则摘要 `d246b026f4f29b5823a9cc857f9edf3d2507002e055e32040cadeaf3b38e0234`。检查焦点、语义、状态、表单、动效、排版、长内容、布局、触控、主题、语言、状态保存、性能与反模式。沿用现有主题、组件、键盘和减少动态效果设置。未引入媒体、外部字体、拖放、SSR 或新路由。列表每页最多 20 个可见项。无改动时阻止预览、办理定位不入地址栏，依照已确定的业务和数据保护边界。自动断言、桌面截图和窄屏检查不能证明真实读屏播报、实体触屏表现或全部设备适配。
