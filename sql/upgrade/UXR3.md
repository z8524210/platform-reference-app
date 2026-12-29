# UX-R3 登记信息升级与恢复

本批供隔离研发验证与配套部署准备。WP05 正式验收及客户切换须另获批准。适用范围仍为 MySQL 8.4、标准单企业、单管理员、单应用实例和一个权威主库。应用与开户工具均不自动执行本增量。

| 实际起点 | 操作 |
| --- | --- |
| 全新库 | 走[新装流程](../../docs/t04-deployment.md)，使用五份平台最终版、本批完整 [V001](../initialization/V001__create_reference_tables.sql) 和原 V002。直接做下文完整授权及 `FRESH` 检查，跳过所有增量。 |
| T05、WP01、原 WP05 | 先按[逐跳指南](README.md)走到 [WP05R 增量](WP05R.md#原-wp05-停写与增量)。只沿用原 24 列增量、21/18/2 列权、`WP05R_EMPTY_CHECKED` 与对应恢复规则。该文的新装和旧检查表说明仅适用封存批次。确认上一跳已成功后建立本跳独立恢复点。 |
| 标准 WP05R 或 UX-R2 | 登记表 24 列，原 3 项 CHECK 及 8 个索引，运行列权 21/18/2。停写、备份、预检后仅执行一次本批增量。空表和有历史记录的库都适用。 |
| 已有新列、结构异常、旧制品或权限来源不明 | 停在实际版本，核实已提交的步骤。禁止重跑新装或增量、先删列重做或清空历史。 |

## 停写与备份

1. 核实部署清单和目标主库。比对应用、开户工具、前端、平台实包、该批平台 SQL、该版本的完整表定义、原授权及本批 SQL 摘要。原 WP05R、UX-R2 的 V001 以各自原件为准。单独核对 27 表、双范围、28 项目录和客户策略、系统角色绑定、运行账号的直接及间接权限。核实实例、时区、字符集、日志位置和可用维护窗口。
2. 停旧实例、缓存页面的调用、集成、定时任务及其他写入源，包括登录和刷新。排空连接与事务，核清外部在途请求及未确认的提交。记录实际业务状态、登记表行数和活动项数量。已有的待执行或已受理项可以保留，未确定提交事实的在途写入须先核清。禁止为了升级代办、封存或删除这些记录。
3. 保存一致性备份、恢复位置、原账号及权限、密钥、配置和应用制品。记录批准的执行人、审批及处置单、回退决定人和恢复边界。全程停写。一次 `ALTER TABLE` 可能扫描或重建表并等待元数据锁，按实际容量预留磁盘和时间。DDL 与后续授权各自提交。

## 存量增量

用能检查完整结构、授权和数据的获批 DBA 身份，在指定库专用新连接中执行。启用首错停止，禁用重连与强制继续。由部署方提供独立核准的会话变量，禁止从待核对的连接自动填写目标。

| 变量 | 值及依据 |
| --- | --- |
| `@uxr3_schema`、`@uxr3_instance`、`@uxr3_database_actor` | 批准的库名、服务器 UUID、数据库匹配身份，与实际 `DATABASE()`、`@@server_uuid`、`CURRENT_USER()` 逐项相符。 |
| `@uxr3_runtime_user`、`@uxr3_runtime_host` | 运行账号原始 User 与 Host，分开填写，按实际匹配账号核对。 |
| `@uxr3_phase`、`@uxr3_ledger_rows` | 本次旧库预检为 `WP05R`，行数为停写后登记表的准确总数，含 R 和 T，以规范十进制字符串传入。 |
| `@uxr3_actor`、`@uxr3_registry_actor`、`@uxr3_approval`、`@uxr3_batch`、`@uxr3_executor` | 本批批准主体、独立人员登记及执行依据，沿用[原审批格式](README.md#专用连接执行一次)。 |
| `@uxr3_disposition`、`@uxr3_unresolved` | 本批处置单和仍未核清的外部写入数量。后者必须为字符串 `0`。 |

1. 执行[预检与复核](UXR3__review_grant_labels.sql)，对照 `SHOW CREATE TABLE` 全文、`SHOW GRANTS`、行数、活动数、已受理和已关闭数量，确认 `UXR3_WP05R_CHECKED`。已受理计数包含已受理后关闭的记录。
2. 在**同一连接**执行[本次增量](UXR3__upgrade_grant_labels.sql)，核对批次、审批、执行人、处置单、主体、数据库身份、实例、库、原行数及 `UXR3_LABELS_ADDED`。不要在别的连接单独执行 ALTER。
3. 换连接，按下文补授权并复核。新增四列继承 `utf8mb4_0900_bin`。旧 R、所有 T 均为空。服务首次写入新 R 时按资源记录对应的名称和编码，主体角色和角色启停只记角色，权限启停只记权限，角色权限同时记两者。约束允许旧行全空，禁止半对字段、错误维度和终态带名。数据库无法仅凭全空判断登记年代，仍须核对实际服务版本及新登记结果。

## 运行授权与复核

由 DBA 在准确匹配的库、账号和 Host 上授权。下列占位符全部按批准值替换。保留其他 26 表和仅本库 LOCK TABLES 原授权。bootstrap、初始化人员均不增加登记表权限。

按 C45 和实例实际 `@@GLOBAL.partial_revokes` 核对库级授权。OFF 时库名中的下划线须转义，ON 时采用字面库名。预检要求生效于本库的库级授权恰好一条，必须是不可转授、精确限定本库的 LOCK TABLES。表级和列级始终使用实际库名。逐项核对 SHOW GRANTS，排除其他库、间接或越权授权。不得为通过预检而更改实例全局开关。

**存量仅追加以下八项列权限。**

```sql
GRANT SELECT (role_name,role_code,permission_name,permission_code),
      INSERT (role_name,role_code,permission_name,permission_code)
ON `approved_db`.`reference_grant_operation` TO 'approved_runtime'@'approved_host';
```

**新装一次授予完整的 25 列 SELECT、22 列 INSERT 和 2 列 UPDATE。**

```sql
GRANT SELECT (row_seq,operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,
              action,expected,confirmation_type,parameter_hash,confirmation_hash,predecessor,
              result,created_at,claimed_at,closed_at,expires_at,active,role_name,role_code,
              permission_name,permission_code),
      INSERT (operation_id,slot,scope_id,family,key1,key2,actor_id,registration_key,
              protocol,action,expected,confirmation_type,parameter_hash,confirmation_hash,
              predecessor,result,reason,basis_hash,role_name,role_code,permission_name,permission_code),
      UPDATE (claimed_at,closed_at)
ON `approved_db`.`reference_grant_operation` TO 'approved_runtime'@'approved_host';
```

禁止整表读写、删除和扩大 UPDATE。协议、处置原因、依据摘要仍只写不读。应用不得改写名称编码、登记时间和终态。

1. 另开连接，按上表重新提供三项目标和运行账号两项。新装将 `@uxr3_phase` 设为 `FRESH`，存量设为 `UPGRADED` 并重新传入停写时的 `@uxr3_ledger_rows`。执行[预检与复核](UXR3__review_grant_labels.sql)，分别要求 `UXR3_FRESH_CHECKED` 或 `UXR3_UPGRADED_CHECKED`。前者要求空表。逐项比对完整结构、索引、约束与直接及间接授权，全部新列应为空。
2. 升级库对照备份核对原 26 表及登记表原 24 列，含顺序、配对、前序、活动占用、受理期限和终态。旧记录无可靠名称时显示「历史名称未留存」，禁止用现名回填。留存、清理与本人按当前权限查证的范围沿用[原约定](WP05R.md#未决恢复和保留)。
3. 仅在获准环境使用配套版本，核对旧回执、待执行和已受理项。停机不续期，不补发执行资格。需由原申请人在当前授权下查证并按原程序处理。新办理核对名称、编码、ID、实际关系和审计。禁用旧版本写入，禁止重放旧请求。

## 异常和回退

断连、失败或回执丢失均保持停写，换连接核实实际列、约束、旧字段、授权及日志位置。若 DDL 已提交，仅在批准后完成缺少的授权和复核。仅在证明除批准的 DDL 及授权外没有新提交时，按批准的恢复点配套恢复旧库、权限、密钥、配置和旧服务。发现登录、刷新、登记、业务、审计等写入，或无法确认有无新提交，立即保全并前向修复。禁止直接降版、丢弃新增列或用旧备份覆盖新终态。

隔离验证见[逐跳升级](../../ops/verification/wp05_reliability_upgrade.py)、[四态存量与约束](../../ops/verification/ux_r3_upgrade.py)和[灾备恢复](../../ops/verification/wp05_reliability_restore.py)。两条主入口均需指定归档、原 WP05 包、本批包及 `--repository` 对应的本批 JDK 21 Maven 仓库。隔离验证中的恢复演练无需在每次个人研发升级时重复。
