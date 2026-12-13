# 新库建表与系统管理员授权

**只用于全新的 MySQL 8.4 数据库，独占窗口执行一次。** 开户和初始授权须由同一获批部署主体负责，数据库账号按职责分开。部署前停止 Web 和其他写入。保留已有实践库、原始执行记录和时间解释，不在旧库覆盖执行或拼接增量。

## 1. 核对交付并建表

从 L3 根目录调用独立工具。使用与服务同批次的 Maven 制品，相同 SNAPSHOT 坐标须核对实际摘要。隔离仓库可在导出命令末尾追加 `-- -s "$SETTINGS" "-Dmaven.repo.local=$REPO"`。如目标目录已存在，按[接入指南](getting-started.md#3-导出并审核-sql)使用新批次。已有交付不覆盖。

```bash
../platform-sql-exporter/export-sql.sh sql/export.properties
(cd target/delivery/baseline && shasum -a 256 -c checksums.sha256)
shasum -a 256 sql/initialization/*.sql
```

检查导出目录的 README、manifest 和摘要，另将两份 L3 原件的摘要与可信交付清单核对。由 DBA 核准实例、库、字符集及排序规则，先查 `SELECT @@server_uuid, DATABASE(), VERSION(); SHOW TABLES;` 确认目标为空，再按[部署时间约定](getting-started.md#部署时间约定)确认开户 JVM、业务 JVM、初始化连接和运行会话的时间解释一致。每份成功后记录文件、执行者、审批、摘要和结果。

| 顺序 | 执行项 | 预期 |
| --- | --- | --- |
| 1 | 导出目录下 `01-user/V1__create_user_accounts.sql` | 3 表，首次开户门闩开放 |
| 2 | `02-auth/V1__create_auth_tables.sql` | 4 表，含会话重放标记和约束 |
| 3 | `03-permission/V1__create_permission_tables.sql` | 6 表，写锁记录就绪 |
| 4 | [sql/initialization/V001__create_reference_tables.sql](../sql/initialization/V001__create_reference_tables.sql) | 策略、策略审计、风险确认三表 |
| 5 | [Java 首次开户](../bootstrap-tool/README.md) | 账户、凭据、门闩一次提交 |
| 6 | 通过下文前置检查后执行 [sql/initialization/V002__init_system_permissions.sql](../sql/initialization/V002__init_system_permissions.sql) | 目录、系统角色、两类关系和策略一次提交 |
| 7 | 核验结果、撤回部署权限并按低权限启动应用 | 实际首账户登录并核对管理权限 |

建表用结构部署身份，按文件顺序逐份执行，首错停止。MySQL DDL 可能隐式提交，无法和开户、初始授权合为一笔事务。失败后保留现场，DBA 逐表对照 `SHOW CREATE TABLE`、约束及基础数据，按实际状态和批准方案处理。禁止删表、清库或忽略错误继续。

## 2. 首次开户与授权前检查

确认 `user_bootstrap` 只有主键为 1 的一行，`first_user_id`、`closed_at` 和 `closed_by` 均为空。开户账号只需 `user_account`、`user_credential` 的 SELECT、INSERT 和 `user_bootstrap` 的 SELECT、UPDATE。用协议 1 的配套服务包执行 `java -jar bootstrap-tool.jar --jar "$APP_JAR"`，或按[非 Web 原生作业](getting-started.md#5-部署密钥首次开户与日常启动)执行一次。真实开户由 User 服务负责，不手填数据库主键。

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

预期为上述 16 张 InnoDB 表，外键和唯一性检查均开启，使用严格 SQL 模式。写锁仅一行且 id 为 1。最后一项恰好一行，账户与凭据属同一首账户，两处创建主体等于 `closed_by`。检查无需读出密码散列。授权前后各运行一次下方统计，前两项均为 1，授权前其余项均为 0。任何前提不满足或不确定，先停止并核实。

```sql
SELECT (SELECT COUNT(*) FROM user_account) AS accounts,
       (SELECT COUNT(*) FROM user_credential) AS credentials,
       (SELECT COUNT(*) FROM permission_definition) AS definitions,
       (SELECT COUNT(*) FROM permission_role) AS roles_total,
       (SELECT COUNT(*) FROM permission_role_permission) AS bindings,
       (SELECT COUNT(*) FROM permission_subject_role) AS assignments,
       (SELECT COUNT(*) FROM reference_permission_policy) AS policies,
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
| permission_definition、permission_role、permission_role_permission、permission_subject_role、reference_permission_policy | SELECT、INSERT，含提交前核验 |

使用受保护的客户端配置提供数据库身份，远程连接核验 TLS 和服务器身份。目标库已经部署方核准。V002 无业务输入参数，先锁定 Permission 写锁，再共享读取门闩、账户与凭据。首账户取 `first_user_id`，初始化审计主体取 `closed_by`。角色取自本次插入，按 16 个编码解析权限，策略只来自该角色的绑定。初始化时间统一取部署会话的 `CURRENT_TIMESTAMP(6)`，不改变时区。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  < sql/initialization/V002__init_system_permissions.sql
```

**全程使用同一专用连接，禁止自动重连，不混用业务事务。首错立即停止，执行 `ROLLBACK` 或关闭连接，绝不能继续到 `COMMIT`。** 单条错误不保证整笔事务回滚。非空、唯一键、外键和 CHECK 约束只覆盖各自规则，脚本不判断部署审批、全部历史状态或并发环境。发生冲突保留原记录。连接中断、提交结果未知或未收到回执时，另用新连接回查实际数据和部署记录，禁止盲目重跑。回滚不会撤销已提交的开户、DDL 或授权。

Navicat 等 GUI 若不能保证遇错停止，禁止一键执行全文件。由 DBA 禁用重连，在同一专用连接逐句执行到最后一条 INSERT 为止，核对无错误及写入行数依次为 16、1、16、1、16。在该连接执行下方两项查询，分别核实唯一关系和 16 条绑定、策略，确认无误才单独执行文件末尾的 `COMMIT` 及回执查询。若无法保留同一连接或禁用重连，改用上述批处理。提交后由 DBA 在新连接重查本节结果和第 2 节统计，确认无额外记录。

```sql
SELECT r.id, r.scope_id, r.code, r.name, r.enabled, s.subject_id, b.first_user_id,
       s.membership_id, s.tenant_version, b.closed_by,
       r.create_by, r.update_by, r.create_time, r.update_time,
       s.create_by, s.update_by, s.create_time, s.update_time
FROM permission_role r
JOIN permission_subject_role s ON s.scope_id = r.scope_id AND s.role_id = r.id
JOIN user_bootstrap b ON b.id = 1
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

- 统计中 definitions、roles_total、bindings、assignments、policies 依次为 **16、1、16、1、16**。其余记录与开户后相同，初始化不生成运行期审计、会话或风险确认流水。
- 第一项仅一行，启用的全局角色“系统管理员”只分给实际首账户，租户两列均为空。第二项的编码逐一匹配下表，名称和描述与 V002 原件一致，全部启用，`additional_sensitive` 均为 0。应用强制保护规则仍按[管理授权说明](administration.md)生效。
- 保存提交回执。核对数据库身份、目标库、实例、系统角色 ID、首账户 ID 和 `COMMITTED`。所有创建及更新主体均为 `closed_by`，时间同为部署窗口内的 `changed_at_local`。实际执行人及审批另记，数据库身份不能替代人员记录。

| 权限分组 | delegable | 必须绑定的编码 |
| --- | --- | --- |
| 3 项查询 | 1 | `user:read`、`role:read`、`permission:read` |
| 5 项用户维护 | 1 | `user:create`、`user:update`、`user:disable`、`user:restore`、`user:reset-password` |
| 8 项核心管理 | 0 | `role:create`、`role:update`、`role:enable`、`role:disable`、`role:permission:manage`、`user:role:manage`、`permission:status:manage`、`permission:policy:manage` |

## 4. 撤回部署身份与正常运行

确认开户和授权后撤回开户、授权及结构部署权限，回收批准挂载。核对临时身份不能再连接或执行部署操作。以独立低权限运行账号和有效密钥[启动服务](getting-started.md#5-部署密钥首次开户与日常启动)，首账户登录核对用户、角色和权限目录。正常写入经业务 API。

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
| reference_permission_policy | SELECT、UPDATE (delegable, additional_sensitive, update_time, update_by) |
| reference_permission_policy_audit、reference_grant_confirmation | INSERT |

另授予**仅本应用数据库**的 LOCK TABLES。Permission 写事务需要对写锁和目录执行 `SELECT … FOR UPDATE`。该权限只能按库授予，运行账号可以锁定本库获准读取的表，请使用专用数据库。运行身份不授 DDL、开户门闩更新、策略审计或风险确认修改权限。

<a id="r02-存量升级与新装收尾"></a>

## 5. 基线适用范围

当前研发阶段维护完整新装基线。旧验收记录中的升级章节和 SQL 路径仅供[按历史修订复核](status.md#历史-sql-复核)，不用于本次部署。正式发布或交付后冻结原件和校验和，按客户升级需求另行审批增量，核对兼容性、备份、数据保留、失败恢复及发布结果。禁止借升级重新开户、恢复已撤销授权或给普通角色自动添权。
