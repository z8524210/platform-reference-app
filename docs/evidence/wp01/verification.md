# WP01 实库和浏览器验证摘录

按本轮实际成功批次提取，保留临时主体号、存储终态和断言结果。省去连接信息、环境、路径、重复输出和无关内容。命令、失败过程与版本见[执行报告](README.md#执行与复验)。所有账户和组织均为测试数据。

## matrix03

```text
MySQL 初始会话 +08:00
两个新库均按清单部署五份能力 V1 和参考应用 V001，分别含 19 张平台表、7 张应用表。
V001 10 列时间注释、精度、非空和默认值检查通过
开户前只读检查：无合格账户，部署应停止。以下在隔离库故意越过流程验证原生保护。
首次开户尚未提交: rejected 1048, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
写锁缺失: rejected 1048, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
缺门闩: rejected 1048, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
门闩未闭合: rejected 1048, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
孤儿首账户: rejected 1048, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
首账户已停用: rejected 1048, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
closed_by=0 和 eligibility_version=0 均被真实 CHECK 拒绝。
已有全局系统角色: rejected 1062, permission state unchanged [0 1 0 0 0 0 0 0 0 0 0 0]
非全局同名角色由部署前空目录检查阻止，唯一键只约束同一作用域。
已存在客户权限目录: rejected 1062, permission state unchanged [1 0 0 0 0 0 0 0 0 0 0 0]
策略写入遇到已有策略: rejected 1062, permission state unchanged [0 0 0 0 0 1 0 0 0 0 0 0]
缺少 INSERT permission_subject_role: rejected 1142, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
缺少 INSERT reference_permission_policy: rejected 1142, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
缺少 INSERT reference_warehouse_scope: rejected 1142, permission state unchanged [0 0 0 0 0 0 0 0 0 0 0 0]
外部编码未被授予或生成策略，同一连接显式回滚，原目录保持。
t04matrix V002 已提交，27 项精确授权、17+10 项策略及显式 ALL/ALL，首账户 39414 审计主体 203889 会话时间 2026-12-14 21:51:20.752989
并发等待 2 笔，1 笔 COMMITTED，1 笔唯一键冲突。动态主键、审计归属、策略及回执与实库一致。
误执行建表，1050 停止，业务数据保持。
重复部署: rejected 1062, permission state unchanged [27 1 27 1 0 27 0 0 0 0 1 0]
客户修改业务说明: rejected 1062, permission state unchanged [27 1 27 1 0 27 0 0 0 0 1 0]
管理角色停用: rejected 1062, permission state unchanged [27 1 27 1 0 27 0 0 0 0 1 0]
已撤销角色权限: rejected 1062, permission state unchanged [27 1 26 1 0 27 0 0 0 0 1 0]
已撤销管理主体: rejected 1062, permission state unchanged [27 1 27 0 0 27 0 0 0 0 1 0]
两类授权均撤销: rejected 1062, permission state unchanged [27 1 26 0 0 27 0 0 0 0 1 0]
t04matrix V001 七表及 23 项运行权限拒绝通过
运行账号：拒绝永久 DDL、门闩更新、目录编码更新、写锁插入；获准对写锁和目录做锁定读取。
首账户缺凭据: rejected 1048, permission state unchanged [28 2 28 0 0 27 0 0 0 0 1 0]
已回收本批 MySQL
exit 0
```

## business03

```text
MySQL 初始会话 +08:00
两个新库均按清单部署五份能力 V1 和参考应用 V001，分别含 19 张平台表、7 张应用表。
V001 10 列时间注释、精度、非空和默认值检查通过
DB_CHECK_OK
t04run V002 已提交，27 项精确授权、17+10 项策略及显式 ALL/ALL，首账户 24569 审计主体 297159 会话时间 2026-12-14 21:49:57.641178
t04run V001 七表及 23 项运行权限拒绝通过
DB_CHECK_OK
t04matrix V002 已提交，27 项精确授权、17+10 项策略及显式 ALL/ALL，首账户 24569 审计主体 297159 会话时间 2026-12-14 21:50:06.591613
t04matrix V001 七表及 23 项运行权限拒绝通过
双库均已用 Java 工具开户、初始化，开户及授权身份锁定
商品稳定字段、输入拒绝、重复 409、停用检索与恢复、并发 PUT 409 200
组织移动/停用、祖先、失效归属拒绝、状态竞争 409 200 仓库并发修改 200 409
W02/W03/W15：缺记录双 NONE v0；非法组合、缺失、重复、非法标识、未知模式、旧客户端均拒绝
相同角色、不同范围，越权详情/写入/选择 403，列表与尾页总数一致，任职及移动不扩权
W01/W04/W06/W07/W12：全仓查看、仅首仓可编辑启停，其他行详情只读，修改/启停/编辑选项均 403
W15 /api/admin/users/24572/restore-impact 集中建档授权条件（查看、新增及全部仓库查看范围）：新增满足 1 人。实际建档还需选择有效组织。 查看动作：新增 1 人。办理后覆盖全部仓库（含未来新增） 1 人。 维护中的编辑动作：新增 1 人。办理后没有相应仓库范围 1 人。 维护中的启停动作：新增 1 人。办理后没有相应仓库范围 1 人。
W08/W09/W11/W15：先范围后赋角与反向次序，旧预览 409，ALL/NONE 建档并核对，范围不变，指定全选不能建档，停用旧身份 401
无敏感操作的账户改为 ALL 仍须确认；商品、组织及仓库查询成功，写入与编辑选项 403
同一令牌感知范围、动作、角色、目录撤销及恢复；停用配置持续保护，核心管理禁止委派
同版本首次并发授权 200 409 并发查询可见 1 撤销/写入 200 403 撤权后同令牌详情 403
W15 /api/admin/roles/5/permissions/19/impact 集中建档授权条件（查看、新增及全部仓库查看范围）：新增满足 1 人。实际建档还需选择有效组织。 查看动作：新增 1 人。办理后覆盖全部仓库（含未来新增） 1 人。
W15 /api/admin/permissions/20/disable-impact 集中建档授权条件（查看、新增及全部仓库查看范围）：不再满足 3 人，仍不满足 2 人。实际建档还需选择有效组织。
W15 /api/admin/users/24576/roles/6/impact 集中建档授权条件（查看、新增及全部仓库查看范围）：仍满足 1 人。实际建档还需选择有效组织。 查看动作：仍有效 1 人。办理后覆盖全部仓库（含未来新增） 1 人。
W15 /api/admin/users/24576/roles/6/removal-impact 集中建档授权条件（查看、新增及全部仓库查看范围）：仍满足 1 人。实际建档还需选择有效组织。 查看动作：仍有效 1 人。办理后覆盖全部仓库（含未来新增） 1 人。
W05/W09：仅创建动作加 ALL 无建档资格，补查看动作可选组织，撤销后新建被拒绝
W12/W15/E05：仅改维护后原角色确认失效，往返变更仍失效。调岗先收回原仓，重复编辑动作不产生新仓维护资格
W13：停用账户指定全选转 ALL、等量替换、查看缩小但新增维护、撤权后重授均拒绝，可收缩与撤销
专项经办人夹具：真实开户，补入系统角色及 ALL/NONE，首户仍为 ALL/ALL v1，非生产开户能力
W10/W13/E07：独立治理经办人 ALL/NONE，另经正式入口停用编辑与启停后仍可为普通员工授权，审计归属正确
W02：非法模式、版本、标志、重复、未知仓库均被库约束拒绝。跨行错误中止查询、维护、新建及治理，恢复后可查
审计实际 INSERT 拒绝 503，主表、明细、事件共同回滚。成功事件操作者 24569 目标 24570 版本 10 → 11 完整明细 100 → 100 字段数 20 最长值 503 紧凑 JSON 字节 4705 数据库 JSON 文本字节 4744 重复保存无新流水
19 位标识与第二页 50 条记录回读正确，101 个指定仓库输入拒绝 400，已存超额明细拦截 503
W10：临时分别收回仓库和用户读取，管理入口关闭，目标授权读取、预览和提交均拒绝 403
W15 /api/admin/users/24570/roles/2/removal-impact 仓库资格影响尚需由有权核对成员、权限和仓库范围的管理员核对。
系统管理角色无显式 ALL 时列表为空、入口收起、新建与委派均 403，同令牌恢复
W14/W15：两个独立进程在同一授权主行同时等待，查看扩大/维护收缩响应 200 409 仅一项变更到 v2，仅一条相应成功流水，拒绝旧请求
新进程重新认证，同一低权限运行身份重新读取已提交的仓库与范围
已回收本批 MySQL
exit 0
```

## browser06

```text
t04run V002 已提交，27 项精确授权、17+10 项策略及显式 ALL/ALL，首账户 26771 审计主体 210913 会话时间 2026-12-14 21:53:45.749295
专项经办人夹具：真实开户，补入系统角色及 ALL/NONE，首户仍为 ALL/ALL v1，非生产开户能力
PASS 组织树、下级新增、编辑、停用与启用、移动
PASS 商品查询、固定编码与计量单位、维护和启停
PASS 仓库查询、组织选择、维护和启停
PASS E01、E03、E04 指定范围跨页保留、敏感扩权、同页动态刷新、局部编辑、全仓查看后建档且新仓只读
PASS E02、E07 专项治理账户配置全仓查看，基础资料员无维护范围仍可集中建档并核对结果
PASS E04 复制全部含未来新增、同步收缩提示、既有全仓查看与新增角色组合
PASS E01 仅查看与编辑两个动作，W25 地址已更新，W24 只读，无新增和停用入口
PASS E05 双角色同有编辑动作，调岗先切换为目标仓只读，模拟解除冲突仍保持安全范围，核对后完成回收
PASS E06 成功后重读模拟 503，授权冲突重读比对，提交响应中断核对现状且未重试
PASS 多仓授权少量变动仅突出变化项，并可查完整保留名单，浏览器未捕获页面运行异常
已回收本批 MySQL
exit 0
```

## r03-03

```text
t04run V002 已提交，27 项精确授权、17+10 项策略及显式 ALL/ALL，首账户 43870 审计主体 224456 会话时间 2026-12-14 21:50:19.078806
MySqlConnectionIT 1 项通过，无错误、失败或跳过
CredentialFailureIT 1 项通过，无错误、失败或跳过
重启后原凭据、关系和新增交互通过
两类审计故障同库回滚，原密码、资格、令牌、刷新可用，强制保护有效
人事、IT、系统管理员和普通账户，目标资格、内部读隔离、头像保留与陈旧资料冲突通过
核心约束、停用角色冲突、解除后取消分配、额外保护、6 条审计、故障拒绝与回滚通过
11 项全局启停、停用配置保护、原令牌权限恢复、管理员管理敏感账户通过
并发 HTTP 终态通过：重置/授予、绑定/取消分配、重置/扩展保护 (403, 200) (403, 204) (204, 204)
成员增加、等量替换、敏感集合、错误文字、失权拒绝通过；双成员关系保持，原令牌写操作 403/200/403/200/403
PASS 目录、核心只读、全局停用恢复、停用角色冲突及额外保护
PASS hr 菜单及受保护目标按钮
PASS it 菜单及受保护目标按钮
PASS 勾选确认、原凭据登录及角色关系
PASS 批量影响、精确文字、取消清空、权限关系
已回收本批 MySQL
exit 0
```

## upgrade03

```text
WP01 JAR SHA-256 f3354d3057b84f3b5bd686f56aedcbb6af2ef52f5333a583d4b6b845f689fd54
MySQL 初始会话 +08:00
两个新库均按清单部署五份能力 V1 和参考应用 V001，分别含 19 张平台表、7 张应用表。
t04run: bootstrap jar sha256=ffe034afc75d291ddabc0f89fa4cfeeb57b8df5ea125422d8376279a61262f1c, first id=72435, actor=256265
T05 历史初始化脚本原件及哈希校验通过 a467252593f3035c3c1208212dd934f5d72bef6b
W17 停写整库备份、空库恢复及 26 表有序逐行比较通过
W17 错库、错实例、会话限制、数据异常、部分 DDL、重复执行均拦截。两表与 V001 SHOW CREATE 完全相同，非法值受约束
W15 其余 24 表数据逐字节一致，8 账户、7 份范围、2 条指定成员，4 人有潜在维护范围，仅缺查询动作的 1 位旧建档人资格收缩，无其他变化
W15/W16/W17 新应用运行、旧请求 400、旧版本/摘要/赋角确认 409，原凭据登录、仅缺查询的建档人 403，首户建档、未来仓库、局部维护、撤销及两版审计均通过
本批独立临时 MySQL 已停止
exit 0
```

## upgrade17c

```text
WP01 JAR SHA-256 9b82ada9b82e5cdb1543d2606040400d8ecf26c9dd50ed9819c1c5e7bf78f740
MySQL 初始会话 +08:00
两个新库均按清单部署五份能力 V1 和参考应用 V001，分别含 19 张平台表、7 张应用表。
t04run: bootstrap jar sha256=ffe034afc75d291ddabc0f89fa4cfeeb57b8df5ea125422d8376279a61262f1c, first id=65204, actor=247159
T05 历史初始化脚本原件及哈希校验通过 a467252593f3035c3c1208212dd934f5d72bef6b
W17 停写整库备份、空库恢复及 26 表有序逐行比较通过
W17 错库、错实例、会话限制、数据异常、部分 DDL、重复执行均拦截。两表与 V001 SHOW CREATE 完全相同，非法值受约束
W15 其余 24 表数据逐字节一致，8 账户、7 份范围、2 条指定成员，4 人有潜在维护范围，仅缺查询动作的 1 位旧建档人资格收缩，无其他变化
W15/W16/W17 新应用运行、旧请求 400、旧版本/摘要/赋角确认 409，原凭据登录、仅缺查询的建档人 403，首户建档、未来仓库、局部维护、撤销及两版审计均通过
本批独立临时 MySQL 已停止
exit 0
```

## checklist-verify

```text
标准部署Checklist.xlsx 7484b58ad2fbc5e776c2c66fea5c1733a3ff8b1cfee0ad724186b14ea857f90e
reference-server-0.1.0-SNAPSHOT.jar f3354d3057b84f3b5bd686f56aedcbb6af2ef52f5333a583d4b6b845f689fd54
Q08 returned 1 PASS, first user = role subject = warehouse subject, system-admin, ALL/ALL v1
C42 only: SELECT, INSERT, UPDATE (read_mode, write_mode, version, update_time, update_by); ALL/NONE v2, rollback 0; create_by UPDATE and DELETE denied
Q10 returned 2 SUCCESS in descending order, real actor/target, format 2, NONE/NONE v0, ALL/SPECIFIED v1 with one W item, NONE/NONE v2
Scoped MySQL container stopped, tmpfs discarded
Checklist MySQL PASS
exit 0
```
