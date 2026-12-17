# 八个授权方向的调用与切换清单

修正专项第一阶段，按 v1.2 第 5～6 节冻结 B2、F01、F03、S05。表内行号定位第五阶段工作树，含已验收的未提交内容。新路径、核验和交接均为后续实施要求，本阶段未换接口或执行用例。这里列 L3 调用，L2 原管理方法及其他独立客户不接入 L3 操作登记。

## 一、按动作分流

[控制器](../../../../server/src/main/java/com/platform/reference/administration/RoleAdministrationController.java#L24)的旧前缀为 `/api/admin`。将下表后缀直接拼在旧前缀或新前缀 `/api/admin/grants/v1` 后，执行沿用表内动词和业务参数。`u`、`r`、`p` 分别为主体、角色、权限的正整数 ID，前端以规范十进制字符串处理。服务端锁定可信域与 GLOBAL 范围。同一行的办理、回执与查证都要核对同一方向、完整目标及操作号，反向与正向共用资源占用和前序。

| 方向及控制器行 | 动词与后缀 | 原业务入参 → 原成功回执 | 管理动作及原页面入口 | 配套版本重点核验 |
| --- | --- | --- | --- | --- |
| 绑定 177 | `PUT /roles/{r}/permissions/{p}` | 可选 C → 200 布尔 | `role:permission:manage`，[RolePermissions](../../../../web/src/views/admin/RolePermissions.vue#L331) 检查 canAdd | 普通 D 与敏感 R 分测，重复绑定无变化 |
| 解绑 184 | `DELETE /roles/{r}/permissions/{p}` | 无体 → 200 布尔 | 同上，[直接解除](../../../../web/src/views/admin/RolePermissions.vue#L224) | 其他授权来源保留，已无关系时不伪报变更 |
| 授予 196 | `PUT /users/{u}/roles/{r}` | 可选 C → 200 布尔 | `user:role:manage` 且有 R，[Assignments](../../../../web/src/views/admin/Assignments.vue#L194) | 精确匹配人员和角色，登记后撤 R 仍拒绝执行 |
| 撤销 215 | `DELETE /users/{u}/roles/{r}` | 无体 → 200 布尔 | `user:role:manage`，[直接撤销](../../../../web/src/views/admin/Assignments.vue#L114) | 原页面有 R 门槛，独立客户端无 R 可依原权解除失效普通绑定 |
| 恢复角色 154 | `PUT /roles/{r}/status` | `{enabled:true,confirmation?:C}` → 200 RoleView | `role:enable`，[Roles](../../../../web/src/views/admin/Roles.vue#L154) | 全量成员范围变化，旧确认冲突，重办前结束原申请 |
| 停用角色 165 | `PUT /roles/{r}/status` | `{enabled:false}` → 200 RoleView | `role:disable`，[直接停用](../../../../web/src/views/admin/Roles.vue#L145) | 不夹带确认答案，验证受保护角色拒绝 |
| 恢复目录项 51 | `PUT /permissions/{p}/status` | `{enabled:true,confirmation?:C}` → 204 空 | `permission:status:manage`，[Permissions](../../../../web/src/views/admin/Permissions.vue#L179) | 对每个受影响角色核验，旧 204 不能充当新版凭据 |
| 停用目录项 61 | `PUT /permissions/{p}/status` | `{enabled:false}` → 204 空 | 同上，[globalStatus 分支](../../../../web/src/views/admin/Permissions.vue#L147) | 只切换 status，核对同一组件的 policy 仍按原值防冲突并返回 204 |

- **权限**　表中列动作条件，仍按[管理授权](../../../../server/src/main/java/com/platform/reference/iam/authorization/ManagementAuthorization.java#L149)核对当前管理资格、本人、系统保护、目标、委派和锁内事实。目录启停限 [STATUS_MUTABLE](../../../../server/src/main/java/com/platform/reference/iam/authorization/ManagementPermissions.java#L45) 业务写项，D（目录读取）、R（完整读取）均不可启停。原角色创建和资料编辑、策略、账户启停及 `/restore-impact`、重置密码、仓库范围及业务单据不切换。禁止按 `/status` 或 HTTP 动词全站拦截。
- **正向**　从新前缀 GET 表内后缀加 `/impact`，核实方向、目标、前序、确认类型及适用指纹。[旧预览](../../../../server/src/main/java/com/platform/reference/administration/RoleAdministrationController.java#L73)保留读取与[原解码](../../../../web/src/api/administration.ts#L90)。C 为 `{fingerprint,answer}`，TEXT 原文“我已了解该风险”，CHECK、NOTICE 各用同名值，NONE 指纹为 null，执行省略 C，仍须明确确认。原预览即使摘要相同也不可作为新凭据，不改签指纹。正向沿 [GrantService](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantService.java#L207) 及原确认事务处理。
- **反向**　从新前缀 GET 表内完整后缀加 `/withdrawal`（含 `/status/withdrawal`），按本人当前动作和精确目标核对最小状态、可办性及前序。优先复用原获准读取，不能要求 R、LIST、详情、P3、仓库披露或完整预览。旧可选 GET 为[关系后缀加 /removal-impact、角色或权限 ID 后直接加 /disable-impact](../../../../server/src/main/java/com/platform/reference/administration/RoleAdministrationController.java#L97)。目录页[仅部分动作](../../../../web/src/views/admin/Permissions.vue#L173)发该读。可选影响缺证只提示“影响未核实”，必要事实缺失或无法排除冲突则停办。明确确认后不传 C，不补风险流水。原直接调用 unbindPermission、revokeRole、setRoleEnabled(false)、setPermissionEnabled(false) 的四处都须纳入可靠写。
- **共同步骤**　按 [操作协议](operations.md) 确认后预登记，取得可信登记回执，发送前再核对，执行一次，以专用请求头携带协议所需凭据，DELETE 无体。新回执按操作号、目标、方向及结果严格解码。关系只认布尔，false 表示无变化，字符串 `"false"` 无效。角色须核对 ID 和目标状态，两类状态均只表述已保存。分别展示本次终态、按权重读的当前配置及实际可用资格，缺证标未知。

## 二、页面和 HTTP 适配

1. 四正向共用 [GrantDialog](../../../../web/src/views/admin/GrantDialog.vue#L42)，原来按 path 加 `/impact` 后直接 PUT。个人授予还硬校验路径与标签，[accountImpact](../../../../web/src/api/accountImpact.ts#L15)也识别原路径。各版本独立匹配完整路径、动作、ID、标签与响应结构，不放宽后缀匹配。[回执](../../../../web/src/api/receipts.ts#L7)及[失败分类](../../../../web/src/api/feedback.ts#L42)按版本增加精确分支，保留原 204、布尔、RoleView、范围外回执和未知错误保护。
2. 现有四正向仅个人授予向弹窗传 guard，四反向仅个人撤销向 write 传 guard。其余入口的 blocked、行引用、canOperate 或弹窗确认不能覆盖续期与锁等待。八方向对登记和执行分别接入[发送前检查](../../../../web/src/store/modules/auth.ts#L372)，覆盖父子窗口、路由、身份代次、目标、输入、取消、刷新、客户端锁和 CSRF 准备。可选[影响提示](../../../../web/src/views/admin/useAdministration.ts#L100)不能代替必需状态验证。沿用[同源及 CSRF](../../../../server/src/main/java/com/platform/reference/iam/auth/BrowserPolicy.java#L75)和[在线校验](../../../../server/src/main/java/com/platform/reference/iam/auth/AuthWebConfiguration.java#L156)，保持 [HTTP](../../../../web/src/utils/http/index.ts#L4) 的 `/api` 基址、10 秒界限及最终 URL、类型检查。
3. [原策略冲突](../../../../web/src/views/admin/GrantDialog.vue#L83)会刷新预览。新版同协议 `409 REFERENCE_POLICY_CONFLICT` 先查清旧号已结束或互斥封存，再重新核对、明确确认、登记。旧式协议拒写另行识别。已发出后取消、超时、5xx、错目标、坏回执一律不重放，冻结同资源冲突操作，保留只读查证及获准处置。查证临时故障不得直接清会话或推断失败，单独核对[原 GET 异常处理](../../../../web/src/store/modules/auth.ts#L269)和保留已知回执的边界。确知失权或换人清空详情和草稿，重入按权找回，不持久化凭据。回读失败仍显示可信终态及待刷新，不能恢复旧按钮。
4. 继承[等待与失权](../stage5/workflows.txt#L61)。每向分开记录登记、业务发出、服务端进入、受理、生效和回执。已知作废的当前步骤零发送，已登记则另核登记。已交网络零重放。服务端排队后重验失权零执行。提交后丢回执能查原终态，失权只给安全提示。用父子窗口、刷新、重登、键盘和移动视口核对，禁止用浏览器请求数推断事务结果。

## 三、仓内迁移责任

保留原脚本在匹配的旧基线上取证。以下按直接请求、公共助手、场景触发和断言入口列出，行号为核对起点。新组按第一节分流，不能把旧调用全集改成“出现 409 即通过”。

| 责任岗位及入口 | 迁移与必留断言 |
| --- | --- |
| 服务开发，[AccountImpactTest](../../../../server/src/test/java/com/platform/reference/iam/authorization/AccountImpactTest.java#L66)、[ManagementAuthorizationTest](../../../../server/src/test/java/com/platform/reference/iam/authorization/ManagementAuthorizationTest.java#L239)、[SystemStatusTest](../../../../server/src/test/java/com/platform/reference/system/SystemStatusTest.java#L104) | 前两项直接构造服务或确认范围，保留披露与授权语义。后者 POST 创建角色仍走原入口。另以真实 HTTP 覆盖八向，不能以直接构造代替 |
| 服务验证，`ops/verification/` 的 [t04_http.py](../../../../ops/verification/t04_http.py#L103)、[t04_r02.py](../../../../ops/verification/t04_r02.py#L72)（含 87、219～252 的直接调用）、time_01.py 92、t05.py 426、579、633、1104 | 分开适配共用授权助手与原始请求。补新流程的权限负例、敏感确认错包、状态方向和冲突。按实际 URL 区分授权与仓库 grant，保留原始业务拒绝和时区验证 |
| 升级验证，wp01_upgrade.py 79、102，[wp05_upgrade.py](../../../../ops/verification/wp05_upgrade.py#L58) 及 147、wp05_upgrade_writes.py 90、114、wp05_compat.py 30 | 按所连服务分段。原两跳、历史数据准备、原 A10 保留旧调用。修正增量后分旧式拒写与新式实办，分别核审计、会话与关系 |
| 授权和场景验证，[wp05_auth.py](../../../../ops/verification/wp05_auth.py#L367) 及 106、283、327，wp05_directory.py 236、271，wp05_browser.py 55、71、129，wp05_revocation.py 33、45 | 建数、旁路撤权、实办都核新协议。保留同令牌编辑 403／200／403／200／403 和原完整场景 6 条审计，登记、封存另计。admin_search.py、wp05_handoff.py 的独立审计或纯目录读不批量替换 |
| 成本验证，wp05_directory_cost.py 190、[wp05_grant_cost.py](../../../../ops/verification/wp05_grant_cost.py#L207) 至 251、wp05_grant_cost_linux.py 123 | 调整准备和直发请求及 Linux 委托入口。等价前态下分别计预览、登记、执行、终态与回读，保留旧测量结果及分类差异 |
| 页面验证，`web/tests/` 的 t04-browser.mjs 118、t04-r02-browser.mjs 145～181、t05-browser.mjs 326、343、376、search-browser.mjs 337、383、[wp03-browser.mjs](../../../../web/tests/wp03-browser.mjs#L418) 及 258、349、916 | 更新拦截路径、动词、请求计数与回执注入。按表分方向。保留同协议 2 → 3 人旧确认 409、重新确认、重复无变化、登出零发送和回读失败 |
| 页面验证，wp05-browser.mjs 及 wp05-browser-work.mjs 27、63，[wp05-compat.mjs](../../../../web/tests/wp05-compat.mjs#L73) 及 128、wp05-revocation.mjs 139、209、244 | 旧缓存与新页面独立构建。区分旧授予、解除成功和升级后拒写。分别阻塞登记及执行，复核等待失权、切人、父子窗口及重新进入 |
| 前端单测，auth.test.mjs 627、[receipts.test.mjs](../../../../web/tests/receipts.test.mjs#L17) 及 28、51、administration.test.mjs 79、wp05-governance.test.mjs | 保留原回执、白名单、角色和目录提示。另加跨版本、错号、错对象、伪成功、已知拒绝、临时查证失败和未决禁止重发 |

## 四、切换核对单

| 版本组合 | 必须留存的证据 |
| --- | --- |
| 旧调用 → 匹配的第五阶段服务与库 | [原 A10 成功记录](../stage5/upgrade.txt#L51)属历史基准。复验原预览解码、授予及解除、各型成功回执、CSRF、403、确认冲突和回读失败 |
| 旧调用 → 修正版 | 身份、同源及 CSRF 安全检查通过后，八向旧式写返回 `409 REFERENCE_GRANT_PROTOCOL_REQUIRED`，禁止误报策略冲突、代登记、转发或双写。逐向核零登记、零业务变更、零成功流水。另验旧读、旧预览、双权编辑省略 original、仅写拒绝及范围外旧写 |
| 新调用 → 旧服务、旧预览 → 新执行、错配制品 | 部署隔离及能力检查拦截，旧路径无回退，新执行无业务变更。构造相同指纹、无前序及错协议分别验证 |
| 新调用 → 修正版 | 八向逐项验原权限正负、变更与无变化或状态保存、冲突、回执遗失、查证、恢复及审计。无权用正确协议在最早授权点拒绝，另验合法登记后再失权。缺登记不能替代原 403 |

专项复现[第五阶段 A13](../stage5/acceptance.md#L28)。保留管理资格、动作及 D，单独去掉 R。目录 200、保护标志 null，原用户页隐藏角色与仓库动作。旧完整列表、详情、仓库读／预览／提交及个人授予预览／提交按原业务权拒绝。获准的关系 GET 仍可读。独立客户端跳过可选预览，以 `GET /api/admin/grants/v1/users/{u}/roles/{r}/withdrawal` 核实最小状态，明确确认并登记后 DELETE 同资源（去掉 `/withdrawal`），核关系、操作终态、审计及无额外披露。另测影响不可披露、可选核对失败和单键超限。不得为走通测试给用户页新增无 R 办理入口。

- **集成负责人**　两仓不能证明外部调用为零。客户逐项登记客户端、批处理、独立脚本、路径与动词、版本、责任人、重试与时限、迁移批次和真实回归结果。尚依赖旧写、未核实的在途或未落实处置责任阻断该客户切换。
- **网关及运维**　[开发代理](../../../../web/vite.config.ts#L17)、[场景服务](../../../../ops/verification/t04_r02.py#L539)与[目录代理测试](../../../../web/tests/wp05-proxy.mjs)不能证明生产策略。实测各跳路由、时限、同源、CSRF、专用头、DELETE 无体和失败码透传。禁止代理、SDK、客户端对登记、执行和封存自动重试，含 PUT、DELETE。查证绕过缓存并核主库。日志不保留请求体、确认答案或原始凭据。
- **发布及值守**　通知关闭旧页，停旧入口、排空并逐笔核清在途，备份且验证恢复点。核同批制品、库、权限、页面和代理，旧实例不得接流量。更新 HTML 入口、资源版本与缓存策略，实测旧标签页和代理缓存。[旧错误白名单](../../../../web/src/api/feedback.ts#L264)可能只显示结果未知，现场先核版本、在途和终态，再进配套页面处理，禁止按提示重试。管理员与最小岗位分别实办。登录、刷新、登记或其他持久变化发生后，或不能证明无变化时，保全对账并前向修复。未核清旧号、会话及迟到包前不恢复流量。
