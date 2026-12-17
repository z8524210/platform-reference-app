# WP05 性能与授权可靠性修正 · 第三阶段工程复核

2026-12-17 · 依据 v1.2 正式稿第八节、[第一阶段冻结意见](../reliability-stage1/README.md)及负责人确认的第二阶段制品，继承原 WP05 v2.2 的未替代要求。初判与终判 V3。实施与工程复核由 Codex 完成，负责人复核待定。第三阶段仅改 L3，未启动第四、第五阶段，未作正式验收、发布、客户切换或 WP05 关闭。

**结论**　标准单管理员模式下，新接口八向实办、本人查证、失败保护、独立收权和三路升级均有实包依据。万户千人样本中，敏感授权与角色恢复不再逐页遍历全账户。详见[成本、逐次结果与剩余锁等待](cost.md)。建议负责人复核后另行授权第四阶段的配套页面和检索。现有页面仍使用旧写协议，不能把本批后端独立交给客户。大角色交付限制继续有效。

## 基线和接续

- 工作区正式稿 SHA-256 前缀为 v1.2 的 717ab291 和 v2.2 的 86dcadb6。平台 prod-L2-20261202@193850589bf34d6300862c8fba4467b44dae185d 叠加 74 项既有差异，全程只读。L3 dev@9e752337fc65326a11a19746adf1e162e26fedd4 叠加工作区。两仓暂存区为空。按全部受管和未跟踪文件比对，不以 HEAD 代替入口。
- 受限根目录为工作区 .local-archive/wp05 下的 reliability-stage3-20261217-001 与同日前缀的 002。001 为三阶段原入口和前序试验，002 为本次接续。001 的 L3 入口已有 151 项，002 入口 181 项。按逐文件内容比较，19 项变化、21 项新增，无入口文件缺失。002/entry 和两仓 JSON 记录接续前状态，snapshot32、checkpoint32.md、snapshot33、exit33 与 checkpoint33.md 分别记录检查点、最终差异和停止点。旧临时目录的 32d 构建及 break32a 摘录见 recovered，后者缺实包绑定，仅作线索。
- [当前输入](inputs.sha256)从 L3 根定位，包含构建、验证脚本、SQL、指南和工作簿。检查点的构建子集独立保存在各批 inputs.sha256。[制品](artifacts.sha256)中 001/ 指原批，其余从 002 定位。BOOT-INF 相对相应 server.jar，delivery 表示随批复核的五份交付原件。[验证索引](checks.tsv)列受限子目录、输入清单摘要、命令记录摘要、退出码和结果文件摘要。路径、凭据和实际操作号不进入本报告。失败行按原批保留，不能按目录名判断成功。

## 构建与独立装配

| 终版批次 | 服务端 / 开户工具 SHA-256 前缀 | 结果 |
| --- | --- | --- |
| ship17，Oracle JDK 17.0.1 x86_64 | 3f6f7a451a6c / cf447c3499c3 | 服务 93、工具 15，失败、错误和跳过均 0。UTC 实跑 |
| ship21，Zulu JDK 21.0.6 aarch64 | 6fd2397d4b58 / 78f760c69166 | 同一用例集全部通过。上海时区、HTTP、IT、三路兼容及性能实跑 |

macOS 26.6.2、Maven 3.8.3。两次均取 L3 工作区同一组 127 个文件，构建输入清单摘要前缀 c4da802bc003。按 JDK 隔离临时输出和离线仓库，服务与工具分别执行 `mvn -B -o -Dmaven.repo.local=… clean verify help:effective-pom -Doutput=… org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree -DoutputFile=…`，核对有效 POM、独立依赖和 JAR，应用 class 61。各批 commands.txt 和分项 exit 均保留。服务与工具构建和 t03_artifacts.py 的退出码均为 0。未加入平台 reactor，未新增生产依赖。

- [平台输入](platform-inputs.tsv)按各 JDK 分别核 41 份 POM 和 28 个 JAR，与已确认 reliability-stage2-20261217-001 对应仓库逐字节一致。保留两套摘要。每个应用包 20 个平台 JAR 及授权相关依赖与对应隔离仓库相符。按 `t03_artifacts.py … 0.2.0-SNAPSHOT --with-permission --delivery …` 复核包及五份 V1。平台架构、源外客户和公共契约结论限于其第二阶段已确认范围，见平台 docs/governance/archive/wp05-reliability-stage2。本轮未重建平台。
- 两个 JDK 的[应用依赖树](server-tree.txt)、[工具依赖树](bootstrap-tool-tree.txt)、[服务用例](server-cases.tsv)与[工具用例](bootstrap-tool-cases.tsv)分别相同。restart17、restart21 分别在独立进程以本批编译输出重跑 GrantFingerprintTest 和 GrantMembersTest，各 8 项。14 组 S04 固定向量、批长和顺序变化、成员替换、空来源、关联完整性与调用隔离均在相应测试中核对。重跑不另计入全量总数。

## 三步结果

### 3.1 普通 D

保留 001/base、step31、step31verify、step31final 和 measure31。从 fa1771df24a5 到 30c3d8528261，万户单独 PUT 34,100.12 → 344.18 ms。test31a 退出 0，最后一批本人和其他系统账户均拒绝，写前、写后、提交前条件变化均未留下业务变化，恢复后可授权、无变化和撤销。本次沿用当时的诊断，按新协议另跑普通 D。

### 3.2 可靠写入

[办理规则](../../../administration.md)和[架构](../../../architecture.md)说明 grant-v1。角色权限绑定与解绑、个人角色授予与撤销、角色恢复与停用、全局权限启用与停用共八个方向。核对后登记 T1，一次受理 T2，T3 在同源事务提交关系、权限审计、适用确认和终态。未决时查证或明确停止，按 T4 排除业务提交后处置。收权独立核实动作、目标和保护条件。本人资格中断时暂停并升级，恢复后本人复办。未授权跨人处置。

| 批次及基线 | 观察与处理 |
| --- | --- |
| 001/http32、002/http01 | step32b 旧冲突期望 409 实得 500。核对 step32d 的 GrantProofs 签名字段格式修正与测试后，原 4c7330eb6a8c 实包完整复跑得到 46 对登记和终态。早期夹具及 SQL 清单失败保留 |
| http02、gov01、q01、clock01/02 | r32-21 服务 c1534bd9182a 与 32d 逐项核对，仅 classpath.idx 顺序不同，工具条目相同。扩展 HTTP 50 对，原岗位 69 对，另跑排队和两时区。终版各组见下表 |
| breaks/attempt01、locks02、pool02 | 32d 的三个事务拒绝时点、停止与执行两种顺序、六处进程中断、丢回执后查证及后续解绑、锁等待、死锁及池恢复有成功记录。locks01、pool01 未取得所需观察点，单列失败。相关分支收尾遇平台限制后停止，按落盘命令、退出码、脚本与结果复核，见 breaks-summary.txt。未用终版重复整套中断试验 |
| upgrade/run01、book01、restore03 | 32d 实库正常与拒绝矩阵、工作簿 SQL、四态恢复和最新恢复点。旧副本隔离，核对 27 表、成功、封存、注销和回执。两笔原登记以数据库受理条件核实均为 0 行，随后回滚。未从网络重新投递恢复前请求。restore01 早期范围另存，restore02 缺导入失败后完整重验 |
| pre32 | 两个规模共 14 笔，权限审计 14、确认 4、终态 14、未决 0。旧扫描百秒级耗时保留为降本前测。15:21 +08:00 留存 checkpoint32，确认当步业务和事务结果后再实施 3.3 |

本次 3.2 延续已修正的 Java 生产实现，补测试、数据库运行权限核对、交接说明及验证。GrantRetentionTest 以事务夹具验证保留最新前序，未运行生产清理。详见 002/review32.md 和 upgrade/README.md。早期工作簿及切换笔记按记录时点使用。

### 3.3 成员、资格和仓库影响

- [GrantService](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantService.java) 按 P3 查成员，[GrantMembers](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantMembers.java) 按主体有序归并角色来源。每组至多 100 人，按 P1 核持有关系、User 核最小资格、P2 核不同来源权限，保留停用人员版本、空集合和系统角色特例。合并前已知一批超过 10,000 个必需关系时立即拒绝。复用的额外来源仅限本次计算、100 个角色和 10,000 条明细内。
- [ConfiguredPermissions](../../../../server/src/main/java/com/platform/reference/iam/authorization/ConfiguredPermissions.java)、AuthWebConfiguration 和 ManagementAuthorization 显式绑定原业务、主体、目标和批参数。一次、同步、失败即清理。异常、缺项或空授权不产生可用配置。WarehouseScopeStore 仅查 L3 表，以 JSON_TABLE 和有界关联批读，区分无范围、全仓、指定和异常明细。
- [GrantFingerprint](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantFingerprint.java) 按[冻结编码](../reliability-stage1/fingerprints.md)计算规范字节、逐角色和总摘要。GrantOperationController 和 GrantProofs 将 grant-account-v4 绑定本次核对，GrantConfirmation 在写内核对。保留旧流水和独立仓库算法。诊断脚本另由已知分布独立计算 R 及恢复的摘要，与实际确认记录核对。

| 终版取证，除 UTC 外均为 ship21 | 预期和结果，逐批退出 0 |
| --- | --- |
| candidate-http | 旧八向 409 且零变更。新八向及四种确认、同号竞争、缺前序、过期、重启、回执丢失、本人待办及配额。正反向失权均拒绝，恢复资格后按原项核对。确认及审计失败回滚。2 人变 3 人旧确认 409，前项未执行并由新项办理。登记与终态各 50 |
| candidate-gov | MySqlConnectionIT、CredentialFailureIT、UserAuthorizationIT 各 1 项。28 项、原岗位、同名对象、实际东西仓、失权和独立收回。权限审计 89、确认 40、登记与终态各 69 |
| candidate-queue | 长读后写再读，长写后读再写。两组各观察到两项等待。后组查证等待 14,062.993 ms 后读到原终态，另一动作等待 14,131.900 ms 后按现权返回 403，无误登记，活动连接与事务归零。仅属受控 S06 |
| candidate-scope | 102 人、10 停用、1 重叠来源。未配置、全仓、指定 100、版本变更、实际仓库权限和最后收回。101 条异常明细单读及必要批读 503，无错误授权，独立解绑成功 |
| candidate-dense | 资格缺失拒绝。单键和整批 10,000 条完整，10,001 条超限拒绝。无完整读取时仍能按权解绑、停用、撤销和全局停用，目标缺失拒绝。权限审计增加 7，未决 0 |
| candidate-utc17、candidate-sh | time_01.py 的 grant-v1 组。分库实跑 UTC 与上海，核对登录、开户、登记及五分钟期限、受理、关闭、策略和确认流水 |
| upgrade33 | 新装 1 份、原 WP05 增量 1 份、T05 → WP01 → WP05 → WP05R 四组继承 00、01、10、11。五份增量逐表核对原 26 表数据。六份均为 27 表，结构和字符集摘要前缀 42d014261e1b、运行授权 fb539b3e1579。每份实查 28 项，授予和独立收回均已变更、查证一致、无未决。167.362 秒为整批研发耗时 |
| paired33、quiet33 | 分别完成 14 笔，见[诊断](cost.md)。主路径消除完整账户分页，普通 D 未出现旧的线性资格读取。并行组角色停用耗时上升，需在自然负载组跟踪 |

## 复现与交接

受限批次保留命令、退出码、输入清单和脱敏结果。新批必须用全新隔离输出、独占合成库、回环随机端口和对应制品。以下为从 ops/verification 启动的命令形式，三个参数依次为已核实的五份 V1 目录、服务 JAR、同批工具。逐批原命令见相应 command.txt。各组独立启动，禁止指向客户库。

```sh
python3 -Bu wp05_reliability_http.py "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu wp05_reliability_http.py "$DELIVERY" "$JAR" "$TOOL" --governance --it-repo "$REPO"
python3 -Bu wp05_reliability_http.py "$DELIVERY" "$JAR" "$TOOL" --queue
python3 -Bu wp05_reliability_http.py "$DELIVERY" "$JAR" "$TOOL" --scope
python3 -Bu wp05_reliability_http.py "$DELIVERY" "$JAR" "$TOOL" --dense
python3 -Bu time_01.py "$DELIVERY" "$JAR" "$TOOL" Asia/Shanghai --grant-v1
python3 -Bu wp05_reliability_cost_protocol.py "$DELIVERY" "$JAR" "$TOOL" --version 3.3
```

- 保留 r32 两套构建的依赖树采集纠正记录，r32b/c/e 测试替身、全局域和事务夹具失败由 r32f 修正。a33 的空策略处理、c33 的租户夹具和 seal 两套高关联异常构造失败均保留。修正为空授权拒绝、补齐测试上下文及保留内部异常原因后双 JDK 复跑通过。b33、final、delivery 等早批只证明各自版本。原始日志中可能含敏感运行值，严禁随仓复制。
- 见[接入](../../../getting-started.md)、[部署](../../../t04-deployment.md)、[标准检查表](../../../../标准部署Checklist.xlsx)及[升级恢复](../../../../sql/upgrade/WP05R.md)。登记表运行权限按 21 列查询、18 列插入、2 列更新。检查表摘要前缀 df818eae1cd5，模板 C15–C47、Q01–Q10 在 32d 临时库核验，建号由夹具完成。未做原生表格软件人工操作、外部账户或现场演练。旧版本停写、排空、备份、增量及最小授权后须前后端配套，登记后不得盲目降版。
- 第四阶段仍需页面发送守卫、父子窗口、找回与处置、目录和旧列表、缓存错配及真实浏览器。第五阶段同批两仓完整 V3、真实代理、故障与恢复后迟到投递、自然并发、岗位与 M1～M5、A01～A27、R01～R12 分项复核。32d 的故障、恢复和检查表证据不延伸为 ship21 全覆盖。多人模式须另获授权。客户需要明确资格恢复与紧急升级责任人。上述条件未齐前，不作正式放行。
