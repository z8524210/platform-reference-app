# 新库建表与系统管理员授权

**只用于全新的 MySQL 8.4 数据库，独占窗口执行一次。** 开户和初始授权须由同一获批部署主体负责，数据库账号按职责分开。部署前停止 Web 和其他写入。保留已有实践库、原始执行记录和时间解释，不在旧库覆盖执行或拼接增量。

## 1. 核对交付并建表

从 L3 根目录调用独立工具。使用与服务同批次的 Maven 制品，相同 SNAPSHOT 坐标须核对实际摘要。隔离仓库可在导出命令末尾追加 `-- -s "$SETTINGS" "-Dmaven.repo.local=$REPO"`。如目标目录已存在，按[接入指南](getting-started.md#3-导出并审核-sql)使用新批次。已有交付不覆盖。

```bash
../platform-sql-exporter/export-sql.sh sql/export.properties
(cd target/delivery/baseline && shasum -a 256 -c checksums.sha256)
shasum -a 256 sql/initialization/*.sql
```

检查导出目录的 README、`manifest.txt` 和摘要。清单应与 [export.properties](../sql/export.properties) 选择的五项能力一致，来源分别为同批次 Starter，每项只有一份 V1。另将两份 L3 原件的摘要与可信交付清单核对。由 DBA 核准实例、库、字符集及排序规则，先查 `SELECT @@server_uuid, DATABASE(), VERSION(); SHOW TABLES;` 确认目标为空，再按[部署时间约定](getting-started.md#部署时间约定)确认开户 JVM、业务 JVM、初始化连接和运行会话的时间解释一致。每份成功后记录文件、执行者、审批、摘要和结果。

| 顺序 | 执行项 | 预期 |
| --- | --- | --- |
| 1 | 导出目录下 `01-user/V1__create_user_accounts.sql` | 3 表，首次开户门闩开放 |
| 2 | `02-auth/V1__create_auth_tables.sql` | 4 表，含会话重放标记和约束 |
| 3 | `03-permission/V1__create_permission_tables.sql` | 6 表，写锁记录就绪 |
| 4 | `04-organization/V1__create_organization_tables.sql` | 5 表，组织写锁表初始为空 |
| 5 | `05-audit/V1__create_audit_event.sql` | 1 表，至此共 19 张 L2 表 |
| 6 | [sql/initialization/V001__create_reference_tables.sql](../sql/initialization/V001__create_reference_tables.sql) | 7 张 L3 表，分别保存策略、策略审计、风险确认、商品、仓库、用户仓库范围和指定仓库明细。合计 26 表 |
| 7 | [Java 首次开户](../bootstrap-tool/README.md) | 账户、凭据、门闩一次提交 |
| 8 | 通过下文前置检查后执行 [sql/initialization/V002__init_system_permissions.sql](../sql/initialization/V002__init_system_permissions.sql) | 目录、系统角色、两类关系、策略和首账户全仓范围一次提交 |
| 9 | 核验结果、撤回部署权限并按低权限启动应用 | 用实际首账户核对管理功能和仓库授权 |

建表用结构部署身份，按文件顺序逐份执行，首错停止。MySQL DDL 可能隐式提交，无法和开户、初始授权合为一笔事务。失败后保留现场，DBA 逐表对照 `SHOW CREATE TABLE`、约束及基础数据，按实际状态和批准方案处理。禁止删表、清库或忽略错误继续。

## 2. 首次开户与授权前检查

确认 `user_bootstrap` 只有主键为 1 的一行，`first_user_id`、`closed_at` 和 `closed_by` 均为空。开户账号只需 `user_account`、`user_credential` 的 SELECT、INSERT 和 `user_bootstrap` 的 SELECT、UPDATE。用协议 1 的配套服务包执行 `java -jar bootstrap-tool.jar --jar "$APP_JAR"`，或按[非 Web 原生作业](getting-started.md#5-部署密钥首次开户与日常启动)执行一次。配套应用在开户进程中关闭 Auth、Permission、Organization 和 Audit，无需增加开户账号权限。真实开户由 User 服务负责，不手填数据库主键。

授权前由 DBA 使用已获准的只读权限核对。确认连接、实例、库、部署主体、实际首账户和开户回执均与审批一致，正常应用尚未启动且没有并行写入。检查部署记录，确保从未提交初始授权。只看空表无法排除历史删除或恢复过备份。

```sql
SELECT @@server_uuid, DATABASE(), VERSION(), @@session.time_zone, CURRENT_TIMESTAMP(6),
       @@session.foreign_key_checks, @@session.unique_checks, @@session.sql_mode;
SELECT table_name, engine FROM information_schema.tables WHERE table_schema = DATABASE() ORDER BY table_name;
SELECT id FROM permission_write_lock;
SELECT b.first_user_id, b.closed_by, b.closed_at, a.username, a.status, a.eligibility_version,
       a.create_by AS account_actor, c.user_id AS credential_owner, c.create_by AS credential_actor
FROM user_bootstrap b
JOIN user_account a ON a.id = b.first_user_id
JOIN user_credential c ON c.user_id = a.id
WHERE b.id = 1 AND b.closed_at IS NOT NULL AND b.first_user_id > 0 AND b.closed_by > 0
  AND a.status = 'NORMAL' AND a.eligibility_version > 0;
```

预期有 26 张 InnoDB 表，表名与第 4 节清单一致。外键和唯一性检查均开启，使用严格 SQL 模式。Permission 写锁仅一行且 id 为 1。Organization 按作用域首次写入时才建锁行，部署时不填充。最后一项恰好一行，账户与凭据属同一首账户，两处创建主体等于 `closed_by`。检查无需读出密码散列。授权前后各运行一次下方统计，前两项均为 1，授权前其余项均为 0。任何前提不满足或不确定，先停止并核实。

```sql
SELECT (SELECT COUNT(*) FROM user_account) AS accounts,
       (SELECT COUNT(*) FROM user_credential) AS credentials,
       (SELECT COUNT(*) FROM permission_definition) AS definitions,
       (SELECT COUNT(*) FROM permission_role) AS roles_total,
       (SELECT COUNT(*) FROM permission_role_permission) AS bindings,
       (SELECT COUNT(*) FROM permission_subject_role) AS assignments,
       (SELECT COUNT(*) FROM reference_permission_policy) AS policies,
       (SELECT COUNT(*) FROM reference_warehouse_scope) AS warehouse_scopes,
       (SELECT COUNT(*) FROM reference_warehouse_scope_item) AS scope_items,
       (SELECT COUNT(*) FROM reference_product) AS products,
       (SELECT COUNT(*) FROM reference_warehouse) AS warehouses,
       (SELECT COUNT(*) FROM organization_unit) AS org_units,
       (SELECT COUNT(*) FROM organization_write_lock) AS org_locks,
       (SELECT COUNT(*) FROM organization_position) AS org_positions,
       (SELECT COUNT(*) FROM organization_assignment) AS org_assignments,
       (SELECT COUNT(*) FROM organization_audit) AS org_events,
       (SELECT COUNT(*) FROM audit_event) AS audit_events,
       (SELECT COUNT(*) FROM permission_audit) AS permission_events,
       (SELECT COUNT(*) FROM reference_permission_policy_audit) AS policy_events,
       (SELECT COUNT(*) FROM reference_grant_confirmation) AS confirmations,
       (SELECT COUNT(*) FROM auth_session) AS sessions_total,
       (SELECT COUNT(*) FROM auth_refresh_token) AS refresh_records,
       (SELECT COUNT(*) FROM auth_login_attempt) AS login_attempts,
       (SELECT COUNT(*) FROM auth_audit) AS auth_events;
```

## 3. 执行并核对 V002

使用限于本库、仅在本窗口有效的授权部署账号。前置检查涉及的其他表由 DBA 单独只读核验。授权事务本身所需权限如下。

| 对象 | 授权部署账号权限 |
| --- | --- |
| user_bootstrap | SELECT |
| user_account | SELECT (id, status, eligibility_version) |
| user_credential | SELECT (user_id) |
| permission_write_lock | SELECT、UPDATE (id)，用于独占锁定读 |
| permission_definition、permission_role、permission_role_permission、permission_subject_role、reference_permission_policy、reference_warehouse_scope | SELECT、INSERT，含提交前核验 |

使用受保护的客户端配置提供数据库身份，远程连接核验 TLS 和服务器身份。目标库已经部署方核准。V002 无业务输入参数，先锁定 Permission 写锁，再共享读取门闩、账户与凭据。首账户取 `first_user_id`，初始化审计主体取 `closed_by`。角色取自本次插入，按 27 个编码解析权限，策略只来自该角色的绑定。第六条 INSERT 为实际首账户写入显式 `ALL`，系统角色本身不授予仓库范围。初始化时间统一取部署会话的 `CURRENT_TIMESTAMP(6)`，不改变时区。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  < sql/initialization/V002__init_system_permissions.sql
```

**全程使用同一专用连接，禁止自动重连，不混用业务事务。首错立即停止，执行 `ROLLBACK` 或关闭连接，绝不能继续到 `COMMIT`。** 单条错误不保证整笔事务回滚。非空、唯一键、外键和 CHECK 约束只覆盖各自规则，脚本不判断部署审批、全部历史状态或并发环境。发生冲突保留原记录。连接中断、提交结果未知或未收到回执时，另用新连接回查实际数据和部署记录，禁止盲目重跑。回滚不会撤销已提交的开户、DDL 或授权。

Navicat 等 GUI 若不能保证遇错停止，禁止一键执行全文件。由 DBA 禁用重连，在同一专用连接逐句执行到最后一条 INSERT 为止，核对无错误及写入行数依次为 27、1、27、1、27、1。在该连接执行下方两项查询，分别核实唯一关系及全仓范围、27 条绑定及策略，确认无误才单独执行文件末尾的 `COMMIT` 及回执查询。若无法保留同一连接或禁用重连，改用上述批处理。提交后由 DBA 在新连接重查本节结果和第 2 节统计，确认无额外记录。

```sql
SELECT r.id, r.scope_id, r.code, r.name, r.enabled, s.subject_id, b.first_user_id,
       s.membership_id, s.tenant_version, b.closed_by,
       r.create_by, r.update_by, r.create_time, r.update_time,
       s.create_by, s.update_by, s.create_time, s.update_time,
       w.subject_id AS warehouse_subject, w.mode, w.version,
       w.create_by, w.update_by, w.create_time, w.update_time
FROM permission_role r
JOIN permission_subject_role s ON s.scope_id = r.scope_id AND s.role_id = r.id
JOIN user_bootstrap b ON b.id = 1 AND b.first_user_id = s.subject_id
JOIN reference_warehouse_scope w ON w.subject_id = b.first_user_id
WHERE r.scope_id = 0 AND r.code = 'system-admin';

SELECT d.code, d.name, d.description, d.enabled, p.delegable, p.additional_sensitive,
       d.create_by, d.update_by, d.create_time, d.update_time,
       p.create_by, p.update_by, p.create_time, p.update_time
FROM permission_role r
JOIN permission_role_permission rp ON rp.scope_id = r.scope_id AND rp.role_id = r.id
JOIN permission_definition d ON d.id = rp.permission_id
JOIN reference_permission_policy p ON p.permission_code = d.code
WHERE r.scope_id = 0 AND r.code = 'system-admin'
ORDER BY d.code;
```

- 统计中 definitions、roles_total、bindings、assignments、policies、warehouse_scopes 依次为 **27、1、27、1、27、1**。其余记录与开户后相同。商品、仓库、指定仓库明细及组织表均为空，初始化不生成运行期审计、会话或风险确认流水。
- 第一项仅一行，启用的全局角色“系统管理员”只分给实际首账户，租户两列均为空。`subject_id`、`warehouse_subject` 均等于 `first_user_id`，仓库范围为 `ALL`，版本为 1。即使尚未创建仓库也应有此行，缺失时停止部署，禁止通过重新开户或重跑 V002 补救。
- 第二项的编码逐一匹配下表，名称和描述与 V002 原件一致，全部启用，`additional_sensitive` 均为 0。默认允许分配 17 项，核心禁止分配 10 项。应用强制保护规则仍按[管理授权说明](administration.md#权限目录)生效。
- 保存提交回执。核对数据库身份、目标库、实例、系统角色 ID、首账户 ID 和 `COMMITTED`。所有创建及更新主体均为 `closed_by`，时间同为部署窗口内的 `changed_at_local`。实际执行人及审批另记，数据库身份不能替代人员记录。

| 权限分组 | delegable | 必须绑定的编码 |
| --- | --- | --- |
| 6 项查询 | 1 | `user:read`、`role:read`、`permission:read`、`product:read`、`warehouse:read`、`organization:read` |
| 11 项普通业务写入 | 1 | `user:create`、`user:update`、`user:disable`、`user:restore`、`user:reset-password`、`product:create`、`product:update`、`product:status`、`warehouse:create`、`warehouse:update`、`warehouse:status` |
| 10 项核心管理 | 0 | `role:create`、`role:update`、`role:enable`、`role:disable`、`role:permission:manage`、`user:role:manage`、`permission:status:manage`、`permission:policy:manage`、`organization:manage`、`warehouse:scope:manage` |

## 4. 撤回部署身份与正常运行

确认开户和授权后撤回开户、授权及结构部署权限，回收批准挂载。核对临时身份不能再连接或执行部署操作。为单实例应用配置专用运行账号，核对实际授权。下表中 UPDATE 后有括号时，只授予列出的列，其他列不授予更新权限。

| 业务表 | 专用运行账号权限 |
| --- | --- |
| user_account、user_credential | SELECT、INSERT、UPDATE |
| user_bootstrap、permission_write_lock | SELECT |
| auth_session、auth_refresh_token | SELECT、INSERT、UPDATE |
| auth_login_attempt | SELECT、INSERT、UPDATE、DELETE |
| auth_audit、permission_audit | SELECT、INSERT |
| permission_definition | SELECT、UPDATE (name, description, enabled, update_time, update_by) |
| permission_role | SELECT、INSERT、UPDATE |
| permission_role_permission、permission_subject_role | SELECT、INSERT、DELETE |
| organization_unit | SELECT、INSERT、UPDATE |
| organization_write_lock | SELECT、INSERT |
| organization_position、organization_assignment | SELECT |
| organization_audit、audit_event | SELECT、INSERT |
| reference_permission_policy | SELECT、UPDATE (delegable, additional_sensitive, update_time, update_by) |
| reference_permission_policy_audit、reference_grant_confirmation | INSERT |
| reference_product | SELECT、INSERT、UPDATE (name, description, enabled, version, update_time, update_by) |
| reference_warehouse | SELECT、INSERT、UPDATE (name, organization_id, address, description, enabled, version, update_time, update_by) |
| reference_warehouse_scope | SELECT、INSERT、UPDATE (mode, version, update_time, update_by) |
| reference_warehouse_scope_item | SELECT、INSERT、DELETE |

另授予**仅本应用数据库**的 LOCK TABLES。Permission 和 Organization 的写入需要锁定读。本应用在 MySQL 8.4 采用上表与专库 LOCK TABLES 的组合，组织写锁无需另授 UPDATE。该权限按库授予，运行账号可以锁定本库获准读取的表，请使用专用数据库。当前仅管理组织节点，岗位和任职只读。运行身份不授 DDL、开户门闩更新、主数据删除或审计流水修改权限。不得把范围主表、明细及 Audit 拆到不同数据源，避免破坏授权变更与成功审计的共同提交。

以运行账号和有效密钥[启动服务](getting-started.md#5-部署密钥首次开户与日常启动)，首账户登录核对用户、角色及权限目录。按[基础资料](administration.md#建立基础资料)创建组织、仓库和商品，再在[用户管理](administration.md#给同事开通仓库)给普通账户分配仓库动作和指定范围，核对可见仓库、总数及撤销后的结果。业务操作只走应用入口。真实范围变更由 Audit 记录，审计写入失败时核对范围主表和明细仍为变更前状态。T05 不提供审计管理页面。

<a id="r02-存量升级与新装收尾"></a>

## 5. 基线适用范围

当前研发阶段维护完整新装基线。旧验收记录中的升级章节和 SQL 路径仅供[按历史修订复核](status.md#历史-sql-复核)，不用于本次部署。正式发布或交付后冻结原件和校验和，按客户升级需求另行审批增量，核对兼容性、备份、数据保留、失败恢复及发布结果。禁止借升级重新开户、恢复已撤销授权或给普通角色自动添权。
