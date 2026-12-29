# 新库建表与系统管理员授权

**本页是五模块参考应用的整套首次开户流程，仅在全新 MySQL 8.4 库独占执行一次。** 已有库首次增加模块或升级按[客户交付范围](getting-started.md#客户这次要执行什么)取用 SQL。 按[标准部署 Checklist](../标准部署Checklist.xlsx)记录操作。开户和初始授权由同一获批部署主体负责，人员审批、数据库身份和应用首账户分别核对。获批 DBA 负责建库、授权和执行 SQL。部署前停止 Web 和其他写入。保留已有实践库、原始执行记录和时间解释，不在旧库覆盖执行或拼接增量。

**SD01 沿用 UX-R3 的授权要求，限隔离验证和交付准备，先核对[当前制品与授权](status.md#现行制品基线)。** 只用同批页面、服务、开户工具、平台依赖及数据库。Permission API 和 Starter 要支持按 ID 批读目录。核对真实包摘要，不能只看相同的 SNAPSHOT 坐标。第 18–22 步在独占测试环境完成，核对授权登记、名称、回执、实际关系与审计。客户切换前须检查缓存旧页、代理和外部调用方，按[值守步骤](administration.md#办理结果与值守)核清未决项，另行批准切换和发布。禁止用混装或自动改投旧写来恢复办理。

已有库跳过整套新装。T05 或 WP01 按[存量升级](../sql/upgrade/README.md)逐跳核至原 WP05。从 T05 开始时，在 U1 停写、备份 T05 原库和运行授权后再执行 WP01 增量。到达或已经处于 WP01 时，在 U2 单独备份 WP01。原 WP05 库从检查表 U5 起，按 [WP05R 单独增量](../sql/upgrade/WP05R.md#原-wp05-停写与增量)停写、备份、增加 24 列登记表。U6 按原版授予 21 列读、18 列插入、2 列更新并做该跳空表核验，不能套用本批新装 C44。已有标准 WP05R 或 UX-R2 库直接从 U7 开始。按 [UX-R3 增量](../sql/upgrade/UXR3.md)另建恢复点、预检、加列、补列权、复核。禁止套用新装绝对数量。

旧版完成 UX-R3 后，按[SD01](../sql/upgrade/README.md#sd01-统一删除字段)核对删除字段和同批制品，再决定切换。

## 1. 核对交付并建表

五模块和 L3 共 7 张表的 `deleted` 默认 0。普通业务按 0 未删除、1 已删除处理，无额外取值 CHECK。商品、仓库保留启停入口，运行账号不能更新标记。新装无需再执行 SD01、SD01R。

从 L3 根目录调用独立工具。使用与服务同批次的 Maven 制品，相同 SNAPSHOT 坐标须核对实际摘要。隔离仓库可在导出命令末尾追加 `-- -s "$SETTINGS" "-Dmaven.repo.local=$REPO"`。如目标目录已存在，按[接入指南](getting-started.md#3-导出并审核-sql)使用新批次。已有交付不覆盖。

```bash
../platform-sql-exporter/export-sql.sh sql/export.properties --mode install &&
  (cd target/delivery/baseline && shasum -a 256 -c checksums.sha256) &&
  shasum -a 256 sql/initialization/*.sql sql/upgrade/UXR3__review_grant_labels.sql
```

检查导出目录的 README、`manifest.txt` 和摘要。清单应与 [export.properties](../sql/export.properties) 选择的五项能力一致，来源分别为同批次 Starter，检查 `mode=install` 且每项仅一份最终版，`db-version.properties` 与文件版本相符。另附 L3 的 V001、V002、[首用复核 SQL](../sql/upgrade/UXR3__review_grant_labels.sql)和[变量与复核说明](../sql/upgrade/UXR3.md)。将两份 JAR、七份建表及初始化 SQL 和一份首用复核 SQL 的 SHA-256 与可信交付清单逐一核对。首用复核 SQL 在检查表第 16 步按 `FRESH` 执行，新装跳过增量 DDL。由 DBA 核准实例、库、字符集 `utf8mb4` 及排序规则 `utf8mb4_0900_ai_ci`，先查 `SELECT @@server_uuid, DATABASE(), VERSION(); SHOW TABLES;` 确认目标为空，再按[部署时间约定](getting-started.md#部署时间约定)确认开户 JVM、业务 JVM、初始化连接和运行会话的时间解释一致。每份成功后记录文件、执行者、审批、摘要和结果。

下表是 SQL02 配套五模块的实测文件名。后续版本按实际 install 清单核定路径和版本。

| 顺序 | 执行项 | 预期 |
| --- | --- | --- |
| 1 | 导出目录下 `01-user/user_latest_V2.sql` | 3 表，首次开户门闩开放 |
| 2 | `02-auth/auth_latest_V0.sql` | 4 表，含会话重放标记和约束 |
| 3 | `03-permission/permission_latest_V0.sql` | 6 表，写锁记录就绪 |
| 4 | `04-organization/organization_latest_V2.sql` | 5 表，组织写锁表初始为空 |
| 5 | `05-audit/audit_latest_V0.sql` | 1 表，至此共 19 张 L2 表 |
| 6 | [sql/initialization/V001__create_reference_tables.sql](../sql/initialization/V001__create_reference_tables.sql) | 8 张 L3 表，分别保存策略、策略审计、风险确认、授权办理登记、商品、仓库、用户仓库范围和指定仓库明细。合计 27 表 |
| 7 | 按「账号授权模板」创建并授权 bootstrap、runtime，再用 bootstrap [首次开户](../bootstrap-tool/README.md) | 账户、凭据、门闩一次提交 |
| 8 | 通过下文前置检查后由获批 DBA 直接执行 [sql/initialization/V002__init_system_permissions.sql](../sql/initialization/V002__init_system_permissions.sql) | 目录、系统角色、两类关系、策略和首账户全仓范围一次提交 |
| 9 | 核验结果、撤回部署权限并按低权限启动应用 | 用实际首账户核对管理功能和仓库授权 |

DBA 使用获批的建表权限，按文件顺序逐份执行，首错停止。MySQL DDL 可能隐式提交，无法和开户、初始授权合为一笔事务。失败后保留现场，DBA 逐表对照 `SHOW CREATE TABLE`、约束及基础数据，按实际状态和批准方案处理。禁止删表、清库或忽略错误继续。

## 2. 首次开户与授权前检查

下文 Q01–Q10 均指工作簿的「数据库检查SQL」，C 列为查询，D 列为预期。核对实际实例和选中库，再按步骤执行，任何不符或不确定立即停止。结果中的 PASS 不能代替审批、结构和回执比对。

**第 9 步，建表后执行 Q01–Q03。** 对照本批 DDL 核对 27 张 InnoDB 表、字段、索引和约束。只有 `user_bootstrap` 和 `permission_write_lock` 各一行，id 都为 1。门闩的 `first_user_id`、`closed_at`、`closed_by` 均为空。组织写锁按作用域首次写入时才创建。`reference_grant_operation` 此时为空，开户和 V002 均不写此表。

**第 10 步，一次申请两个数据库账号。** DBA 在「账号授权模板」中按以下顺序操作。仅复制复核后的 SQL 值，逐条执行，首错停止。建号和授权可能分步生效，失败先核对现状，禁止整批重跑。

| 单元格 | 操作和检查 |
| --- | --- |
| C4:C9 | 填入实际库名、MySQL 识别的连接来源 Host、不同的 bootstrap 与 runtime 账号名、实例的 `@@global.partial_revokes`（0 对应 OFF，1 对应 ON）。示例值须替换。Host 使用核准的精确来源，注意容器网络映射。两账号来源须与实际连接相符。C9 只做基础检查。 |
| C12:C13 | 核对目标库、实例、版本、身份和 partial_revokes。确认两个账号与 Host 组合都不存在。若已存在先停止核实，不复用或重置。 |
| C14 | 单独执行一次，创建两个账号。随机密码只通过受控渠道分别交付，禁止录屏、记录到日志或粘贴进工作簿。 |
| C15:C17 | bootstrap 仅有 `user_account`、`user_credential` 的 SELECT、INSERT 及 `user_bootstrap` 的 SELECT、UPDATE。 |
| C18:C45 | runtime 取得[第 4 节](#4-撤回部署身份与正常运行)列出的 27 表权限。C44 仅供新装 28 列登记表，授予下文必要列，C45 只授本库 LOCK TABLES。库级授权中，OFF 时库名下划线需转义，ON 时按字面量处理。 |
| C46:C47 | 用 SHOW GRANTS 对照两份授权，确认范围准确且无多余权限。C49 留到第 17 步。 |

使用开户向导时，建号前先按工具约束核对 C4 和 C6。库名限 1–64 个 ASCII 字母、数字、下划线。开户账号限 1–32 个 ASCII 字母、数字、下划线、点或短横线，禁用 `root`、`runtime`、`reference_runtime`、`dba` 及实际运行账号。C9 显示“可生成”不能取代工具校验和 DBA 审批。

**第 11–12 步，开户并执行 Q04。** 使用 bootstrap 和配套的协议 1 服务包，按[中文向导](../bootstrap-tool/README.md)或[非 Web 原生作业](getting-started.md#5-部署密钥首次开户与日常启动)完成一次开户。开户进程关闭 Auth、Permission、Organization 和 Audit。User 服务生成首账户主键。Q04 应恰好一行，核对登录名、显示名、实际首账户 ID、凭据归属、门闩、当地时间及回执。账户和凭据须均未删除，二者的创建主体均等于 `closed_by`，与实际获批部署主体一致。检查无需读出密码散列。

**第 13 步，执行 Q01、Q05、Q06。** DBA 再次核对库、UUID、版本、时间及 27 张表。仅账户、凭据、门闩和 Permission 写锁各一行，写锁 id 为 1。外键和唯一性检查均开启，使用严格 SQL 模式。核对审批、回执和部署记录，确认初始授权从未提交、应用未启动、没有并行写入。空表无法排除历史删除或备份恢复。

## 3. 执行并核对 V002

**第 14 步，由获批 DBA 直接执行。** 限于本库和本窗口，使用专用连接，不能用 bootstrap 或 runtime 执行。下表供 DBA 复核事务涉及的操作，不另建应用账号。

| 对象 | 事务所需权限 |
| --- | --- |
| user_bootstrap | SELECT |
| user_account | SELECT (id, status, eligibility_version, deleted) |
| user_credential | SELECT (user_id, deleted) |
| permission_write_lock | SELECT、UPDATE (id)，用于独占锁定读 |
| permission_definition、permission_role、permission_role_permission、permission_subject_role、reference_permission_policy、reference_warehouse_scope | SELECT、INSERT，含提交前核验 |

使用受保护的客户端配置提供数据库身份，远程连接核验 TLS 和服务器身份。目标库已经部署方核准。V002 无业务输入参数，先锁定 Permission 写锁，再共享读取门闩、未删除的正常账户及其未删除凭据。仅读取这两列标记即可排除已删除对象，不读取凭据散列。首账户取 `first_user_id`，初始化审计主体取 `closed_by`。角色取自本次插入，按 28 个编码解析权限，策略只来自该角色的绑定。第六条 INSERT 为实际首账户写入显式查看 `ALL`、维护 `ALL`，系统角色本身不授予仓库范围。初始化时间统一取部署会话的 `CURRENT_TIMESTAMP(6)`，不改变时区。

```bash
mysql --defaults-file="$DBA_CLIENT_CONFIG" --batch --skip-force --skip-reconnect \
  --default-character-set=utf8mb4 --database="$APPROVED_DATABASE" \
  < sql/initialization/V002__init_system_permissions.sql
```

**全程使用同一专用连接，禁止自动重连，不混用业务事务。首错立即停止，执行 `ROLLBACK` 或关闭连接，绝不能继续到 `COMMIT`。** 单条错误不保证整笔事务回滚。非空、唯一键、外键和 CHECK 约束只覆盖各自规则，脚本不判断部署审批、全部历史状态或并发环境。发生冲突保留原记录。连接中断、提交结果未知或未收到回执时，另用新连接回查实际数据和部署记录，禁止盲目重跑。回滚不会撤销已提交的开户、DDL 或授权。

Navicat 等 GUI 若不能保证遇错停止，禁止一键执行全文件。由 DBA 禁用重连，在同一专用连接逐句执行到最后一条 INSERT 为止，核对无错误及写入行数依次为 28、1、28、1、28、1。在该连接执行 Q07–Q09，确认无误才单独执行文件末尾的 `COMMIT` 及回执查询。若无法保留同一连接或禁用重连，改用上述批处理。

**第 15 步，提交后由 DBA 在新连接复查 Q07–Q09。**

- Q07 的 27 行均应通过。权限定义、角色、角色权限、首账户角色、策略、仓库范围依次为 **28、1、28、1、28、1**。其余记录与开户后相同。商品、仓库、指定仓库明细、组织表及授权办理登记表均为空，初始化不生成运行期审计、会话或风险确认流水。
- Q08 仅一行，启用的全局 `system-admin` 角色只分给实际首账户，租户两列均为空。`subject_id`、`warehouse_subject` 均等于 `first_user_id`，`read_mode` 和 `write_mode` 均为 `ALL`，无明细，版本为 1。即使尚未创建仓库也应有此行，缺失时停止部署，禁止通过重新开户或重跑 V002 补救。
- Q09 的 28 个编码逐一匹配下表，名称和描述与 V002 原件一致，全部启用，仅 `user:read` 的 `additional_sensitive` 为 1，其余 27 项为 0。默认允许分配 18 项，核心禁止分配 10 项。应用强制保护规则仍按[管理授权说明](administration.md#权限目录)生效。首账户登录后实际敏感 22 项、普通 6 项。核对 `user:directory:read` 为「查询全局账户目录」，`user:read` 为「查看全局账户完整资料」。逐项对照原件，不能只检查合计或 PASS 列。
- 保存提交回执。核对数据库身份、目标库、实例、系统角色 ID、首账户 ID 和 `COMMITTED`。所有创建及更新主体均为 `closed_by`，时间同为部署窗口内的 `changed_at_local`。实际执行人及审批另记，数据库身份不能替代人员记录。

| 权限分组 | delegable | 必须绑定的编码 |
| --- | --- | --- |
| 7 项查询 | 1 | `user:directory:read`、`user:read`、`role:read`、`permission:read`、`product:read`、`warehouse:read`、`organization:read` |
| 11 项普通业务写入 | 1 | `user:create`、`user:update`、`user:disable`、`user:restore`、`user:reset-password`、`product:create`、`product:update`、`product:status`、`warehouse:create`、`warehouse:update`、`warehouse:status` |
| 10 项核心管理 | 0 | `role:create`、`role:update`、`role:enable`、`role:disable`、`role:permission:manage`、`user:role:manage`、`permission:status:manage`、`permission:policy:manage`、`organization:manage`、`warehouse:scope:manage` |

## 4. 撤回部署身份与正常运行

**第 16 步，验证 runtime。** 用 runtime 新建连接，选择目标库并执行 `SELECT DATABASE(), CURRENT_USER(), NOW(), UTC_TIMESTAMP();`，核对库、实际匹配身份和时差。

DBA 按[运行授权与复核](../sql/upgrade/UXR3.md#运行授权与复核)核实实授列、间接权限及登记表 28 列、4 项 CHECK、8 个索引。另开专用连接，按已批准的目标与运行身份设置变量，`@uxr3_phase` 为 `FRESH`，执行 [UX-R3 首用前检查](../sql/upgrade/UXR3__review_grant_labels.sql)。确认收到 `UXR3_FRESH_CHECKED`。检查不能替代逐表比对。首用后不能用空表作为就绪条件。

**第 17 步，回收临时权限。** 确认开户和 V002 均成功后，关闭所有临时连接，由 DBA 执行「账号授权模板」C49 锁定 bootstrap。锁定不会终止已有连接。确认旧连接均已关闭、不能以该账号新建连接。回收临时凭据、额外临时权限和批准挂载，保留 runtime 与有效 Auth 密钥。

下表中 UPDATE 后有括号时，只授予列出的列，其他列不授予更新权限。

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
| reference_grant_operation | 按[列清单](../sql/upgrade/UXR3.md#运行授权与复核)授予 SELECT 25 列、INSERT 22 列、UPDATE (claimed_at, closed_at)。禁止整表授权。bootstrap 和 V002 初始化身份无需访问 |
| reference_product | SELECT、INSERT、UPDATE (name, description, enabled, version, update_time, update_by) |
| reference_warehouse | SELECT、INSERT、UPDATE (name, organization_id, address, description, enabled, version, update_time, update_by) |
| reference_warehouse_scope | SELECT、INSERT、UPDATE (read_mode, write_mode, version, update_time, update_by) |
| reference_warehouse_scope_item | SELECT、INSERT、DELETE |

另授予**仅本应用数据库**的 LOCK TABLES。Permission 和 Organization 的写入需要锁定读。本应用在 MySQL 8.4 采用上表与专库 LOCK TABLES 的组合，组织写锁无需另授 UPDATE。该权限按库授予，运行账号可以锁定本库获准读取的表，请使用专用数据库。当前仅管理组织节点，岗位和任职只读。运行身份不授 DDL、开户门闩更新、主数据删除或审计流水修改权限。不得把范围主表、明细及 Audit 拆到不同数据源，避免破坏授权变更与成功审计的共同提交。

**第 18–22 步。** 页面适配、代理和恢复演练核准后，先核对[主库、页长和配套版本](getting-started.md#wp05-装配核对)。以 runtime 和有效密钥[启动服务](getting-started.md#5-部署密钥首次开户与日常启动)，首账户登录核对用户、角色及权限目录。按[授权办理与查证](administration.md#授权办理与查证)分别核实授予、查证、明确停止、收回及新旧入口隔离，以最小岗位核验实际访问。按[基础资料](administration.md#建立基础资料)创建组织、仓库和商品，再在[用户管理](administration.md#给同事开通仓库)给普通账户分配仓库动作和指定范围，核对可见仓库、总数及撤销后的结果。业务操作只走应用入口。真实范围变更由 Audit 记录，审计写入失败时核对范围主表和明细仍为变更前状态。由 DBA 执行 Q10，在最近 20 条匹配记录中核对本次成功事件、操作者、目标账户、前后范围及当地时间，最后退出登录。

**对照审计明细。** 新事件的 `details.format` 为字符串 2。按 before、after 区分变更前后，分别核对 ReadMode、WriteMode、Version 和 Items1 至 Items5。每组至多 24 个带前缀的仓库编号，Q 表示仅查看，W 表示也在指定维护范围内。全仓先看模式，不能从明细为空推断没有授权。历史事件无 format，按 beforeMode、afterMode 和每组最多 25 个 ID 的 beforeIds1、afterIds1 等原字段核对。

<a id="r02-存量升级与新装收尾"></a>

核实应用、权限、数据和业务结果后，将本批 SQL、摘要、版本清单和实际执行记录作为该客户的成功交付依据。审批中、失败或部分执行的目录不能作为下次升级输入。

## 5. 基线适用范围

当前同时维护完整新装基线和 [T05 经 WP01 至 WP05 的分段升级路径](../sql/upgrade/README.md)，原 WP05 另按 [WP05R](../sql/upgrade/WP05R.md) 和 [UX-R3](../sql/upgrade/UXR3.md) 逐跳升级和恢复。正式发布或交付后冻结原件和校验和，按客户升级需求另行审批增量，核对兼容性、备份、数据保留、失败恢复及发布结果。禁止借升级重新开户、恢复已撤销授权或给普通角色自动添权。
