# 首次部署与系统管理员授权

部署顺序是**结构与能力基础数据 → 首次开户 → V001 初始授权 → 撤回专用权限 → 启动 Web**。三个能力的结构归各自 Starter。L3 交付版本化的应用授权 DML，数据库执行顺序、工单、备份及执行记录由客户发布流程维护。

## 1. 核对发布包及目标

从 L3 根目录执行。工具读取实际 server POM；每个发布批次使用新的输出目录，可复制配置并按文件所在位置调整路径。输出目录已存在时工具会停止。

```bash
../platform-sql-exporter/export-sql.sh sql/export.properties
(cd target/delivery/t04 && shasum -a 256 -c checksums.sha256)
```

隔离 Maven 仓库可在命令末尾追加 `-- -s "$SETTINGS" "-Dmaven.repo.local=$REPO"`。将完整能力交付目录和 L3 的 [V001 应用授权 SQL](../sql/initialization/V001__init_system_permissions.sql) 一并交 DBA。记录两部分摘要并从可信交付渠道核对。首次安装依包内 manifest 的顺序执行 User V1/V2、Auth V1/V2、Permission V1，共 13 张业务表。两个固定基础记录为 User 门闩和 Permission 写锁。存量 T03 环境核对已执行版本及摘要，补齐 Permission V1，保留已提交的首次开户。DDL 失败时核对实际生效的结构，按备份和批准方案处理。

由发布控制面预先绑定应用环境、实例 UUID、连接端点、数据库、获批的首账户及部署变更主体。在数据库查询窗口核对以下结果与外部审批记录一致。首次授权使用独占维护窗口，停止 Web 和其他 DBA 写入。审批人须先从发布记录确认目标环境从未提交 V001。若曾经授权后整批删除或从备份恢复，空目录可能与首次部署相同；记录不完整时暂停，由 DBA 核对备份、执行回执和数据历史。

```sql
SELECT @@server_uuid AS server_uuid, DATABASE() AS target_schema, VERSION() AS mysql_version;
SELECT id FROM permission_write_lock WHERE id=1;
SELECT b.first_user_id,b.closed_by,b.closed_at,a.username,a.status,a.eligibility_version
FROM user_bootstrap b LEFT JOIN user_account a ON a.id=b.first_user_id WHERE b.id=1;
```

## 2. 开户并核对审批

使用[首次开户向导](../bootstrap-tool/README.md)或[非 Web 原生作业](getting-started.md#5-部署密钥首次开户与日常启动)按现有 DeploymentApproval 和可信标准输入创建首账户。首次开户账号只需在 `user_account`、`user_credential` 上有 SELECT、INSERT，在 `user_bootstrap` 上有 SELECT、UPDATE。Auth 和 Permission 在此上下文均禁用。门闩固定主键是 1，首账户主键由 MySQL 分配。

用开户回执和真实部署批准确认登录名、首账户 ID、开户审批主体。在部署工单中另登记执行 V001 的数据库身份、获准的正整数部署主体 ID 及变更编号，校验实际操作者与登记身份一致。开户主体与本次授权执行主体可以不同。审批目标不能由脚本自行从当前数据库推导。

## 3. 执行 V001

在新的专用连接中，先输入以下七个会话变量，再在**同一连接**完整执行 V001。以下是审批输入模板。替换角括号占位符，数字按十进制正整数填入。执行身份的审计 ID 应可追溯到真实部署主体。

```sql
SET @approved_schema='<获批库名>',
    @approved_server_uuid='<获批 MySQL 实例 UUID>',
    @approved_username='<获批首账户规范登录名>',
    @approved_first_id=<开户成功回执中的账户 ID>,
    @approved_boot_actor=<开户 DeploymentApproval.actorId>,
    @deployment_actor=<本次 SQL 变更部署主体 ID>,
    @change_id='<客户变更编号>';
```

临时部署身份的权限如下。DBA 将授权限制在该库及该变更窗口。结构交付所需的 DDL 使用独立结构部署权限。

| 对象 | V001 执行身份权限 |
| --- | --- |
| 目标库 | CREATE TEMPORARY TABLES |
| user_bootstrap | SELECT |
| user_account | SELECT (id, username, status, eligibility_version) |
| user_credential | SELECT (user_id) |
| permission_write_lock | SELECT、UPDATE (id)。MySQL 独占锁定读需要附加权限，固定主键受 CHECK(id=1) 保护 |
| permission_definition、permission_role、permission_role_permission、permission_subject_role | SELECT、INSERT |

预先将审批提供的 SET 和已校验的 V001 合并为一份私有批处理输入，确认结尾为原件的提交与回执查询。使用受保护的 MySQL 客户端配置提供数据库连接和身份，生产连接按环境约束核验 TLS 及服务器身份。命令从新客户端建立一次连接，禁止自动重连或忽略错误。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" < "$APPROVED_BATCH_SQL"
```

支持 MySQL 8.4 和具备相同语义的发布平台，要求保留会话变量、临时表、行锁、多语句事务以及首个错误立即停止并断开连接或 ROLLBACK。逐句新建连接、吞错继续提交的模式会破坏失败保护。SQL 自身无需创建持久化例程。两个临时表只保存本次断言和目录输入，连接退出即销毁。

执行中先锁定 Permission 写锁，再以共享锁核对已闭合的门闩、真实账户、凭据行及获批身份。只为新命名空间写入 14 项目录、GLOBAL（scope_id=0）启用的 system-admin、14 条角色权限和 1 条真实主体分配。状态行记录实际部署主体和 UTC 时间。发布工单保存审批、SQL 摘要、实例、库、`CURRENT_USER()`、部署身份、提交结果和执行时间。部署变更不生成 Permission 应用审计。

| 客户端结果 | 发布方处理 |
| --- | --- |
| COMMITTED | 保存回执，按下方查询复核实际状态 |
| ALREADY_MATCHES_VERIFY_CHANGE_HISTORY | 已存在与 V001 相同的业务状态，本次无提交；核对既有发布记录和审批后登记 |
| EXISTING_PERMISSION_OR_ROLE_CONFLICT | 命名空间已使用、发生撤销、停用或漂移；保留现场，交 DBA 和业务负责人核验 |
| 其他断言或 SQL 错误 | 断开或回滚，核实错误原因和业务终态。1062 的重复键值即失败阶段 |
| 连接中断且提交点不确定 | 回查实例、门闩、角色、绑定、授权和变更记录，查明终态后决定下一步 |

首次发布前检查客户执行记录。若全部历史对象已被外部移除，当前数据本身无法证明从未初始化，须由部署方先核实历史。已执行的 V001 不用于恢复管理员。以下为只读验收查询，应看到唯一获批主体、GLOBAL、启用的系统角色及完整的 14 个启用编码及实际业务说明，并与初始审批逐项比对。

```sql
SELECT r.scope_id,r.code,r.enabled,s.subject_id,b.first_user_id
FROM permission_role r
JOIN permission_subject_role s ON s.scope_id=r.scope_id AND s.role_id=r.id
JOIN user_bootstrap b ON b.id=1
WHERE r.scope_id=0 AND r.code='system-admin';
SELECT p.code,p.name,p.enabled,p.description
FROM permission_role r
JOIN permission_role_permission rp ON rp.scope_id=r.scope_id AND rp.role_id=r.id
JOIN permission_definition p ON p.id=rp.permission_id
WHERE r.scope_id=0 AND r.code='system-admin' ORDER BY p.code;
```

## 4. 撤回部署身份与正常运行

完成回执复核后，撤回专用开户的数据库权限或锁定该独立账号，确认后续新连接被拒绝，回收开户批准挂载。回收 V001 执行身份和结构部署权限。使用独立运行账号启动，按真实管理员登录并核验管理操作。

| 业务表 | 专用运行账号权限 |
| --- | --- |
| user_account、user_credential | SELECT、INSERT、UPDATE |
| user_bootstrap | SELECT |
| auth_session、auth_refresh_token | SELECT、INSERT、UPDATE |
| auth_login_attempt | SELECT、INSERT、UPDATE、DELETE |
| auth_audit、permission_audit | SELECT、INSERT |
| permission_definition、permission_write_lock | SELECT |
| permission_role | SELECT、INSERT、UPDATE |
| permission_role_permission、permission_subject_role | SELECT、INSERT、DELETE |

另授予 **仅本应用数据库** 的 LOCK TABLES 权限。Permission 的写事务会对写锁及相关定义执行 `SELECT … FOR UPDATE`。MySQL 8.4.13 实测单有 SELECT 会返回 1142，LOCK TABLES 无法单表授予。运行账号可对本库已获读取权的表加显式锁，部署时应使用专用数据库。该授权保留目录只读、门闩只读及永久结构不可变的分权。日常增删角色关系、账户管理、本人密码变更均走正式业务 API。

## 5. 后续版本

每版权限变更交付单独受审的增量 SQL，列出新增编码、目标角色及是否明确批准绑定。按唯一编码、GLOBAL 作用域和启用状态解析实际 ID，发生冲突或关键写入条数不符时回滚；上线前验证只有本版批准的绑定发生变化。增量不得重新开户、重跑 V001、重授已撤销的管理员关系或给普通角色自动添权。版本执行记录留在客户发布流程。
