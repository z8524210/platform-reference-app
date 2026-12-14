# 从 T05 升级仓库范围到 WP01

只适用于 **MySQL 8.4、独立应用库、T05 标准 GLOBAL 模型**。L3 基线为 `a467252593f3035c3c1208212dd934f5d72bef6b` 的 V001、V002 和同批五份平台 V1，已完成首次开户和授权。升级只改两张 L3 范围表。**新装**走[最新完整初始化](../../docs/t04-deployment.md)，跳过本目录全部脚本。**升级**不重跑任何初始化、开户或平台 SQL。

## 1. 停写、确认目标、备份

1. 取得本次环境的升级授权。记录负责人、窗口、部署人、目标库、主实例 UUID、旧新版制品及脚本摘要、数据库权限、时区、恢复点和回退责任人。保留旧版应用、前端、配置和密钥。预留两表重建、会话临时副本、日志及备份空间。
2. 关闭前端入口，停止全部旧后端、任务和外部写入，排空请求。检查数据库连接及未完成事务。停写持续到放行。禁止滚动混用两版应用。以下命令在 L3 根目录逐步执行，每步核对退出码和输出。仅使用获批 DBA 的受保护客户端配置，远程连接校验 TLS 和服务器身份。不得使用 runtime 或 bootstrap，禁止遇错继续和自动重连。
3. `APPROVED_DATABASE` 取自批准记录。先用下列命令核对目标身份、主库读写状态、会话及原结构，和原版 V001、交付清单、原权限记录比较。应有 19 张平台表和 7 张 L3 表，原主表是单列 `mode`，明细只有两个 ID。非标准扩展、结构漂移、无权完整核对、已有半成品或不确定目标时先停止。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --database="$APPROVED_DATABASE" --execute="
  SELECT DATABASE(), CURRENT_USER(), @@server_uuid, VERSION(), @@read_only,
         @@time_zone, NOW(), UTC_TIMESTAMP(), @@sql_mode, @@foreign_key_checks, @@unique_checks,
         @@autocommit, @@transaction_read_only, @@sql_safe_updates;
  SHOW TABLES;
  SHOW CREATE TABLE reference_warehouse_scope;
  SHOW CREATE TABLE reference_warehouse_scope_item;"
```

4. `PRIVATE_BACKUP` 选用加密、限权、空的专属备份目录，保存在工程外。以下适用于标准单库 InnoDB。另存 runtime 的 `SHOW GRANTS`，库级逻辑备份不含 MySQL 账号授权。按环境恢复策略另保留必要的日志和实例备份。备份含凭据及个人信息，不写入日志或验收报告。

```bash
umask 077
mysqldump --defaults-file="$DBA_CLIENT_CONFIG" --single-transaction --quick \
  --no-tablespaces --set-gtid-purged=OFF --hex-blob --order-by-primary \
  --skip-add-drop-table --skip-comments "$APPROVED_DATABASE" > "${PRIVATE_BACKUP:?}/t05.sql"
```

5. 确认导出成功且非空，记录校验值。在独立隔离实例创建同字符集、排序规则和时间约定的**空库**。复核 `RESTORE_CLIENT_CONFIG` 和 `EMPTY_RESTORE_DATABASE` 指向该空库，试恢复。比对全部表结构、记录数及按主键排序的数据，包括账户凭据、角色绑定、组织任职、商品、仓库、范围和审计。用受控工具在本地比较，不回显数据。恢复或对账不通过不得开始升级。

```bash
mysql --defaults-file="$RESTORE_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$EMPTY_RESTORE_DATABASE" < "${PRIVATE_BACKUP:?}/t05.sql"
```

## 2. 存量授权核对清单

停写后、升级完成后各执行一次[核对 SQL](WP01__review_warehouse_access.sql)，第二次将文件名换为 `after.tsv`。结果按主体、仓库排序，含敏感配置，只交给获准人员。两次输出均有账户和指定仓库两个结果集。部署对账只读 User 和 Permission 的必要状态、标识与关系，仅写会话临时表。应用运行时仍经公开能力核验资格。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  < sql/upgrade/WP01__review_warehouse_access.sql > "${PRIVATE_BACKUP:?}/before.tsv"
```

| 核对项 | 处置 |
| --- | --- |
| 查看、维护和版本 | 原 `NONE`、`SPECIFIED`、`ALL` 等值复制到查看和维护两列。指定集合原样保留，每个指定成员 `can_write=1`。已存在的主记录含撤销记录版本加 1，缺记录仍是双 NONE、版本 0。指定当前全部仓库不含未来仓库，ALL 包含未来仓库。 |
| 动作与潜在维护 | `can_view`、`can_edit`、`can_toggle` 还需对应动作。结合明细确认实际边界。`latent_write=1` 重点核对只查询人员及当前无有效维护动作的账户。按岗位确认是否要将维护收至指定或无，另走获批应用授权。维护范围不会授予编辑、启停或库存动作。 |
| 建档资格收缩 | 逐人比较 `t05_create` 与 `wp01_create`。前者 1 后者 0 表示原有创建动作和 ALL，现缺查询动作。先确认改由符合条件者代办，或另行审批岗位调整。建档还要有效组织，不要求全仓维护。不得自动补授。 |
| 恢复风险 | 对 `account_status` 非正常、`disabled_roles>0`、`has_create_binding`、`has_maintain_binding`、`review_create` 逐项复核保存的绑定、停用动作和恢复后的组合。保留原记录，不按当前有效角色删减。 |
| 首户与系统账户 | 核对 `first_account`、`system_member`、`can_govern`。原正常首户仍为系统管理员且双 ALL。治理需有效系统资格、授权管理动作及查看 ALL，不要求维护 ALL。保护本人和系统账户的规则不变。 |

两代建档判断在两份结果中并列，升级前的两个范围是转换预测。核对结果只表达标准模型的账户、动作与范围条件，不代替每次操作的授权判断。**任何实际资格变化都应在切换前由负责人逐项确认**，未确认的先停止。缺数据、未知差异或超出模型的岗位不能按无权限或已获准处理。

## 3. 升级并核对

1. 再核对停写、备份、原列授权和目标。由 DBA 将以下示例的库名、运行账号和 Host 替换为实际值。旧运行权限仅撤销 `mode` 列 UPDATE，保留原 SELECT、INSERT 及其他更新列。不要把列权限扩大为整表 UPDATE。

```sql
REVOKE UPDATE (mode) ON `获准库名`.reference_warehouse_scope FROM '运行账号'@'实际Host';
```

2. 执行[增量 SQL](WP01__upgrade_warehouse_scope.sql)一次。下方两个中文常量要用**批准记录**中的库名与实例 UUID 替换，不从当前连接反填。单一专用连接、默认自动提交、严格模式、外键和唯一性检查开启。只读实例、只读事务或限制全量更新的 `sql_safe_updates=1` 会被拦截。脚本需读取元数据、核对首户与主体、创建临时表、变更两张范围表结构和数据。不得用会忽略错误的 GUI 批量执行。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  --init-command="SET @wp01_database='获准库名', @wp01_server_uuid='获准实例UUID'" \
  < sql/upgrade/WP01__upgrade_warehouse_scope.sql
```

3. 要求退出码 0、先收到 `T05_CHECKED` 再收到 `WP01_CHECKED`，实例、身份、库和两表行数一致。脚本逐条核对范围、原操作者、时间、版本和明细。保存回执。重跑第 1 节结构查询，对照[当前 V001](../initialization/V001__create_reference_tables.sql)检查列、非空、二进制模式排序、主键、索引、两条外键和 CHECK。重跑第 2 节核对，除已有记录版本加 1 外，两份清单必须一致。比对其余 24 表的数据和结构，包括原凭据、账户状态、权限关系和历史审计。
4. 补授两列并复查 `SHOW GRANTS`。主表只允许更新 `read_mode, write_mode, version, update_time, update_by`，明细仍只允许 SELECT、INSERT、DELETE。其他授权保持原样。确认部署连接关闭、临时权限回收、开户身份仍锁定。

```sql
GRANT UPDATE (read_mode, write_mode) ON `获准库名`.reference_warehouse_scope TO '运行账号'@'实际Host';
```

5. 负责人确认后，先限流至获批核验人员，按[日常启动](../../docs/getting-started.md#5-部署密钥首次开户与日常启动)使用 runtime、原有效 Auth 密钥和新版 JAR，关闭开户模式，配套发布新版前端。清理旧静态资源缓存，关闭旧页后重新登录并重新预览。保留原认证数据，不把服务重启视为会话吊销。旧单范围报文、旧版本和旧确认不能复用。核对首户、查询、维护、受限建档、授权和审计。需写入时仅用已获准的验证账户和操作，确认通过再开放业务。历史事件按原单范围解释，新事件 `format=2`。不为升级改写业务审计。

## 4. 失败与回退

**首错立即停止，关闭连接，保持停写和现场。** 重复键错误中的 `WP01_*` 标出失败关卡。目标、旧结构、首户或源数据检查失败时尚未执行持久 DDL，仍需核实原库未变并恢复已撤的旧列权限。重复执行被拦截时先查实际状态。不要补跑初始化、跳过检查或从中间继续。

MySQL DDL 分步提交。只有两次数据更新及其行数检查在同一事务中，`ROLLBACK` 不能撤销已完成的 DDL。断连、结果未知、部分完成、对账异常或新应用无法正常启动时，停止两版应用并保留故障库。若无升级后新写入，用已验证的升级前备份恢复至独立空库，重核数据和原 runtime 权限（含 `mode`），按批准记录切回旧库配置、旧密钥和旧版前后端。若已发生登录、审计或业务写入，先保护增量，由负责人和 DBA 核对恢复点及补偿方案，不用旧备份直接覆盖。恢复完成且实测旧版可用后再开放。

隔离演练入口为 [wp01_upgrade.py](../../ops/verification/wp01_upgrade.py)。它只接受五份平台 V1 交付目录、T05 JAR、WP01 JAR 三个参数，从原修订读取旧初始化 SQL，使用本批新建的临时 MySQL，不连接已有实践库。
