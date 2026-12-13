# 首次部署与系统管理员授权

**新装先[核对部署时间约定](getting-started.md#部署时间约定)。** 新版 V001 和 V003 位于 `sql/time-01/`，沿用各步骤原有顺序和零参数入口，时间取部署会话的 `CURRENT_TIMESTAMP(6)`。新回执列名 `changed_at_local` 表示约定的当地时间。旧脚本 `sql/initialization/V001` 和 `sql/upgrade/V003` 及其 `changed_at_utc` 回执按原版本保留。记录路径、版本和摘要，禁止递归执行所有目录、混用版本、替换校验和或重跑已提交步骤。

已有 T04/R01 库保留既有账户、密钥、时间解释和执行历史。仅在原存储约定已核实、部署环境与之相符且有升级授权时，按[已部署版本](#r02-存量升级与新装收尾)审查未执行增量。先前 UTC 数据不得按新时区解释。改用其他约定应按实际数据另行制定方案。现有研发库不在 TIME-01 操作范围。

首次安装依次完成 7 份能力 SQL、首次开户、核对实例与获批账户、V001、V002、V003、V004、V005、复核授权和分权，最后用运行账号启动 Web。

零参数 V001 仅适用于已批准的首次部署，且开户和初始授权由**同一部署主体**完成。数据库账号仍须分权。如两步由不同人员负责，部署方须依据真实授权与审计要求另备经批准的 SQL。`closed_by` 只记录首次开户主体，不能用于推断后续 SQL 的实际执行人。

三个能力的结构归各自 Starter。L3 单独交付版本化的应用授权 DML 及策略表 DDL，数据库执行顺序、工单、备份及执行记录由客户发布流程维护。

## 1. 核对发布包及目标

从 L3 根目录执行。工具读取实际 server POM；每个发布批次使用新的输出目录，可复制配置并按文件所在位置调整路径。输出目录已存在时工具会停止。

```bash
../platform-sql-exporter/export-sql.sh sql/export.properties
(cd target/delivery/time-01 && shasum -a 256 -c checksums.sha256)
```

隔离 Maven 仓库可在命令末尾追加 `-- -s "$SETTINGS" "-Dmaven.repo.local=$REPO"`。将完整能力交付目录和 L3 的 [V001 应用授权 SQL](../sql/time-01/V001__init_system_permissions.sql) 一并交 DBA。记录两部分摘要并从可信交付渠道核对。首次安装依包内 manifest 的顺序执行 User V1/V2/V3、Auth V1/V2、Permission V1/V2，共 13 张业务表。两个固定基础记录为 User 门闩和 Permission 写锁。存量 T03 环境核对已执行版本及摘要，补齐获批未部署版本，保留已提交的首次开户。DDL 失败时核对实际生效的结构，按备份和批准方案处理。

由发布控制面预先绑定应用环境、实例 UUID、连接端点、数据库、获批的首账户及部署变更主体。首次授权使用独占维护窗口，停止 Web 和其他 DBA 写入。审批人须先从发布记录确认目标环境从未提交 V001。若曾经授权后整批删除或从备份恢复，空目录可能与首次部署相同；记录不完整时暂停，由 DBA 核对备份、执行回执和数据历史。

## 2. 开户并核对审批

新装可用 `java -jar bootstrap-tool.jar --jar "$APP_JAR"` 调用[首次开户向导](../bootstrap-tool/README.md)。默认 `local`、`127.0.0.1:3306` 使用 TLS REQUIRED，只加密，不校验证书身份，禁止借此转发到远程。指定 `--profile prod --host mysql.example.internal` 可预填部署目标。非 `127.0.0.1` 强制 VERIFY_IDENTITY，证书须匹配域名或 IPv4。私有 CA 可加 `--trust-store "$CA_JKS"`，密码仅从无回显输入或受控管道取得。预检与应用使用相同来源。

须核对应用协议 1、摘要和配套版本。仅选择单个包内 Profile，不能追加 Spring 配置或 JDBC 属性。生产由可信控制面绑定真实部署主体与批准目标，自动开户按[秘密行序](../bootstrap-tool/README.md#预检和受控自动化)投递，确认回执后撤回专用权限和批准挂载。也可使用[非 Web 原生作业](getting-started.md#5-部署密钥首次开户与日常启动)按现有 DeploymentApproval 和可信标准输入创建首账户。首次开户账号只需在 `user_account`、`user_credential` 上有 SELECT、INSERT，在 `user_bootstrap` 上有 SELECT、UPDATE。Auth 和 Permission 在此上下文均禁用。门闩固定主键是 1，首账户主键由 MySQL 分配。

开户完成后，部署人员或客户发布平台须在执行授权前将实际连接端点、实例 UUID、库名、首账户、开户回执和本次执行主体与审批记录逐项核对。可使用下方只读查询。若不匹配或无法确认，停止发布。审批、变更编号、执行身份及 SQL 摘要由客户部署记录保存，无需回填 SQL。

```sql
SELECT @@server_uuid AS server_uuid, DATABASE() AS target_schema, VERSION() AS mysql_version;
SELECT id FROM permission_write_lock WHERE id=1;
SELECT b.first_user_id,b.closed_by,b.closed_at,a.username,a.status,a.eligibility_version
FROM user_bootstrap b LEFT JOIN user_account a ON a.id=b.first_user_id WHERE b.id=1;
```

## 3. 执行 V001

使用 MySQL 8.4 新建专用部署连接，直接执行校验过的原件。只允许在此连接执行本次部署，开头的 `ROLLBACK` 会回滚该连接全部未提交工作。脚本不会切库或清空已有权限。首尾只用 `DROP TEMPORARY TABLE IF EXISTS` 清理 `t04_assert` 和 `t04_catalog`，避免同连接遗留导致 1050，严禁改为 `DROP TABLE`。

临时部署身份的权限如下。DBA 将授权限制在该库及该变更窗口。结构交付所需的 DDL 使用独立结构部署权限。

| 对象 | V001 执行身份权限 |
| --- | --- |
| 目标库 | CREATE TEMPORARY TABLES |
| user_bootstrap | SELECT |
| user_account | SELECT (id, username, status, eligibility_version) |
| user_credential | SELECT (user_id) |
| permission_write_lock | SELECT、UPDATE (id)。MySQL 独占锁定读需要附加权限，固定主键受 CHECK(id=1) 保护 |
| permission_definition、permission_role、permission_role_permission、permission_subject_role | SELECT、INSERT |

从 L3 根目录执行。使用受保护的客户端配置提供连接和数据库身份，生产连接须核验 TLS 及服务器身份。`APPROVED_DATABASE` 是部署方已核对的连接目标。无需拼接审批参数。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  < sql/time-01/V001__init_system_permissions.sql
```

**全文件使用同一专用连接，禁用自动重连，首错立即停止并显式 `ROLLBACK` 或关闭连接。** 保持客户端默认自动提交开启，由脚本显式控制业务事务。MySQL 单条语句报错（包括断言产生的 1062）不保证整笔事务回滚。忽略错误继续执行到 `COMMIT` 可能造成部分提交和错误回执。禁止逐句换连接、跳过报错或从中间续跑。

使用 Navicat 等 GUI 或发布平台时，先确认当前版本和执行模式能满足上述要求，保留会话变量、临时表和锁。失败后在原连接回滚或断开，先查明终态再决定是否从头执行。无法保证时使用上述批处理命令。本轮未做 GUI 兼容性验收。

脚本先独占 Permission 写锁，再共享锁定已闭合的门闩、正常且资格版本为正的首账户和对应凭据行。用门闩的正值 `first_user_id` 绑定账户，以正值 `closed_by` 写入目录、角色与主体关系的 `create_by` 和 `update_by`。业务写入同一事务完成，核对 14 项目录、1 个启用的 GLOBAL（scope_id=0）system-admin、14 条角色权限和 1 条首账户角色关系。不生成 Permission 应用审计。

成功提交后保存九列回执。核对数据库身份 `database_actor`、部署主体 `deployment_actor`、目标库 `target_schema`、实例 `server_uuid`、首账户 `first_user_id` 与 `first_username`、角色 `system_role_id`、业务写入时间 `changed_at_local` 和结果 `deployment_result`。其中 `DATABASE()` 和 `@@server_uuid` 仅用于展示和记录，不能替代事前批准和核对。

| 客户端结果 | 发布方处理 |
| --- | --- |
| COMMITTED | 保存回执，按下方查询复核实际状态 |
| PERMISSION_LOCK_MISSING / FIRST_ACCOUNT_NOT_ELIGIBLE | 停止并回滚或断开。检查写锁、开户提交、首账户、凭据、资格及部署主体 |
| ALREADY_MATCHES_VERIFY_CHANGE_HISTORY | 已存在与 V001 相同的业务状态，本次无提交；核对既有发布记录和审批后登记 |
| EXISTING_PERMISSION_OR_ROLE_CONFLICT | 命名空间已使用、发生撤销、停用或漂移；保留现场，交 DBA 和业务负责人核验 |
| 其他断言或 SQL 错误 | 断开或回滚，核实错误原因和业务终态。断言表 1062 的重复键值指示失败阶段 |
| 连接中断、回执丢失或提交后清理失败 | 回查实例、门闩、角色、绑定、授权和变更记录，已提交结果无法用 ROLLBACK 撤销，禁止盲目重跑 |

首次发布前检查客户执行记录。若全部历史对象已被外部移除，当前数据本身无法证明从未初始化，须由部署方先核实历史。已执行的 V001 不用于恢复管理员。已有旧版回执的环境保留原文件、摘要和记录，不因本次精简重新执行。以下为只读验收查询，应看到唯一获批主体、GLOBAL、启用的系统角色及完整的 14 个启用编码及实际业务说明，并与初始审批逐项比对。

```sql
SELECT r.scope_id,r.code,r.enabled,s.subject_id,b.first_user_id,b.closed_by,
       r.create_by,r.update_by,s.create_by AS assignment_creator,s.update_by AS assignment_updater
FROM permission_role r
JOIN permission_subject_role s ON s.scope_id=r.scope_id AND s.role_id=r.id
JOIN user_bootstrap b ON b.id=1
WHERE r.scope_id=0 AND r.code='system-admin';
SELECT p.code,p.name,p.enabled,p.description,p.create_by,p.update_by
FROM permission_role r
JOIN permission_role_permission rp ON rp.scope_id=r.scope_id AND rp.role_id=r.id
JOIN permission_definition p ON p.id=rp.permission_id
WHERE r.scope_id=0 AND r.code='system-admin' ORDER BY p.code;
```

## R02 存量升级与新装收尾

**1. 确认窗口与版本。** 保留备份和原始发布回执。先在副本演练，停 Web 和所有并行写入。核对实例、库、账号与变更记录。全新环境先完成上文 V001，存量 T04/R01 不重新开户、生成密钥或执行 V001。导出工具仍只交付能力原件。将 [V002](../sql/upgrade/V002__permission_policy_schema.sql)、[TIME-01 版 V003](../sql/time-01/V003__init_permission_policy.sql)、[V004](../sql/upgrade/V004__grant_confirmation.sql)、[V005](../sql/upgrade/V005__document_deployment_time.sql) 及校验和单独交付，核对[本版摘要](evidence/time-01/README.md)和[R03 历史记录](evidence/t04-r03/README.md)。

**已执行任一版 V003 且已核对增量授权的库直接跳到第 5 步。** 保留原文件、摘要、审批和执行历史。R03 经批准原位修订研发阶段 V003，版本号相同，字节和摘要不同。使用校验和的发布系统应按客户迁移流程保留该库的已执行原件，独立交付后续版本。禁止自动修复校验和、重放或清空策略。

**2. 只执行未完成的结构升级。** 由结构部署账号执行 [V002](../sql/upgrade/V002__permission_policy_schema.sql)。分别核对两张 InnoDB 表的 SHOW CREATE TABLE、主键、CHECK 和中文注释。MySQL DDL 单独提交。若只有第一张已提交，先比对定义和空表，确认与交付完全一致，经批准后只补第二条 DDL，保留实际执行记录。不能删表重跑或靠忽略错误继续。

**3. 新装在专用连接执行 [TIME-01 版 V003](../sql/time-01/V003__init_permission_policy.sql)。** 尚未提交任何版本 V003 时才允许使用这一入口。需要目标库 CREATE TEMPORARY TABLES，写锁表 SELECT、UPDATE (id)，user_bootstrap、permission_role、permission_subject_role 和 reference_permission_policy_audit 的 SELECT，permission_definition、permission_role_permission、reference_permission_policy 的 SELECT、INSERT。禁止将这些临时权限交给 Web。

沿用已审核的客户端配置和目标库。Navicat 等 GUI 也须满足上文第 3 节的专用连接、禁自动重连、首错立即停止并回滚或断开要求。单条错误不保证整笔回滚，不能继续到 COMMIT。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  < sql/time-01/V003__init_permission_policy.sql
```

入口回滚专用连接未提交事务并清理旧临时表，提交后再次清理。先独占 Permission 写锁，再共享锁定已闭合的 User 门闩。门闩主键 1 不代表首账户 ID。使用 `first_user_id` 核对系统角色成员，用 `closed_by`（1 至 9223372036854775807）作为新增目录和策略 create_by、update_by 的初始化归属。缺失或不合法时报 INVALID_BOOTSTRAP。历史数据不改写，角色权限关系没有创建人列，不生成 Permission 应用审计。

首次开户部署主体不一定执行本次升级。`CURRENT_USER()` 只表示数据库匹配授权账户。实际人员、审批和发布时间由 DBA 和客户变更记录追溯。正常业务审计继续取在线可信操作者。

脚本要求完整的旧 14 项定义、启用的 GLOBAL 系统角色且仅对应原首账户、普通角色只配置原三种查询，策略和审计表为空。允许旧目录项停用或系统角色撤销过部分旧授权。与原模型不符时保留现场，交负责人核对，禁止强行恢复。新增的两项管理权限只绑定现有系统角色。

首错停止，立即回滚或断开专用连接。1062 原因键可区分主体、基线、关系和写入断言。出现回执丢失、连接中断或提交后清理失败时，先回查终态和发布记录。确认未提交后才允许重新执行缺失的版本。已有策略时不得覆盖。保存 COMMITTED 回执、数据库账号、实例、库、初始化主体 initialization_actor、系统角色、部署当地时间 changed_at_local 及新增权限、绑定、策略数（2、2、16）。

**4. 复核与增量授权。** 下列第一项应为 16、8、0，第二项仅返回两个新编码，各自只对应 GLOBAL 的 system-admin。另按升级前快照逐项核对旧账户、停用状态和绑定。首次安装管理员应有 16 项，存量按原绑定加两项核对。

```sql
SELECT COUNT(*), SUM(delegable), SUM(additional_sensitive) FROM reference_permission_policy;
SELECT d.code,d.enabled,r.scope_id,r.code
FROM permission_definition d
JOIN permission_role_permission rp ON rp.permission_id=d.id
JOIN permission_role r ON r.id=rp.role_id AND r.scope_id=rp.scope_id
WHERE d.code IN ('permission:status:manage','permission:policy:manage');
```

在下方基础权限上执行以下增量。替换示例库名、运行账号和 Host，保留原有库级 LOCK TABLES。Permission 使用统一更新语句，实际会写回名称和说明，需要五列 UPDATE。Web 只开放启停，没有目录新增或删除入口。

```sql
GRANT UPDATE (name,description,enabled,update_time,update_by)
    ON reference_app.permission_definition TO 'reference_runtime'@'localhost';
GRANT SELECT, UPDATE (delegable,additional_sensitive,update_time,update_by)
    ON reference_app.reference_permission_policy TO 'reference_runtime'@'localhost';
GRANT INSERT ON reference_app.reference_permission_policy_audit TO 'reference_runtime'@'localhost';
SHOW GRANTS FOR 'reference_runtime'@'localhost';
```

**5. R03 确认流水。** 确认任一版 V003 已提交，停服备份，用结构账号单独执行 [V004](../sql/upgrade/V004__grant_confirmation.sql)。核验 SHOW CREATE TABLE、InnoDB、列注释及约束。已执行则不重跑，DDL 失败先核对终态。仅增加一张 L3 表，不回填历史。替换库名、运行身份及 Host 后授予追加权限。

```sql
GRANT INSERT ON reference_app.reference_grant_confirmation TO 'reference_runtime'@'localhost';
SHOW GRANTS FOR 'reference_runtime'@'localhost';
```

缺表或缺少 INSERT 时需确认的授权会失败并回滚。

**6. TIME-01 时间列注释。** 用结构账号在维护窗口执行 [V005](../sql/upgrade/V005__document_deployment_time.sql)，逐表更新策略创建及修改、策略流水、授权确认四列的注释。按 V002/V004 原件核对列精度、非空、默认值、索引、约束和原数据。该步骤不转换数据。各条 ALTER 独立提交，可能持有元数据锁。部分失败时停止，逐表核对已生效定义，审批后只补缺失的语句。

收回临时权限，使用同版后端和前端。用原凭据登录，核对权限目录、原有角色、受保护账户、普通角色授权与页面行为。失败时保留维护窗口，按批准的备份和业务数据恢复方案处理。新策略启用后不可直接回退到不理解新授权的旧应用。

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

另授予 **仅本应用数据库** 的 LOCK TABLES 权限。Permission 的写事务会对写锁及相关定义执行 `SELECT … FOR UPDATE`。MySQL 8.4.13 实测单有 SELECT 会返回 1142，LOCK TABLES 无法单表授予。运行账号可对本库已获读取权的表加显式锁，部署时应使用专用数据库。上表为 T04 基础权限，R02 另加前述列级权限和两张 L3 表权限，R03 另加确认表 INSERT。门闩仍只读，运行账号没有 DDL 权限。日常增删角色关系、账户管理、本人密码变更均走正式业务 API。

## 5. 后续版本

每版权限变更交付单独受审的增量 SQL，列出新增编码、目标角色及是否明确批准绑定。按唯一编码、GLOBAL 作用域和启用状态解析实际 ID，发生冲突或关键写入条数不符时回滚；上线前验证只有本版批准的绑定发生变化。增量不得重新开户、重跑 V001、重授已撤销的管理员关系或给普通角色自动添权。版本执行记录留在客户发布流程。
