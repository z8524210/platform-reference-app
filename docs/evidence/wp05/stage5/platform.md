# WP05 第五阶段 · 平台独立消费复核

本次从平台 User 接入指南和公开示例开始，独立核对当前源码、候选原件和运行结果。由独立验证代理模拟客户接入，使用合成样本和平台源外客户。没有访谈实际外部客户，负责人使用体验与商业收益待另行判断。仅作 V3 平台侧技术依据。

原始路径均相对本轮受限归档的 provider 目录。返回[联合复核](README.md)。

## 批次和重跑边界

- 2026-12-17，平台 `prod-L2-20261202` 基于 `193850589bf34d6300862c8fba4467b44dae185d`。进入时保留 32 项已有工作树差异，核对第二阶段归档目录外 27 项摘要。用现有工作树 472 份构建输入分别复制到两个空目录，逐条核对本 JDK 封存清单。汇总时主任务更新了平台状态文档，重新核对 472 项构建输入及 63 项客户、工具与指南输入均未变。客户与工具来源见 `customer-source.sha256`。不在仓库运行根构建，不写入个人 Maven 仓。
- 第一阶段 `stage1-20261217-001` 237 件和第二阶段 `stage2-20261217-002` 259 件全量复核。按顺序，两份原始 `inventory.sha256` 自身的 SHA-256 是 `c654a0570549423ee19a8651c7361bdf4d01bda6f7d9a0461ced76bb7e82526b`、`5c4f2582ac33084d75d8133d88030b04ed0884558287a1cb9c4ca093aa08a724`。旧版本只作兼容输入与对照。客户验证器直接使用第二阶段同 JDK 的平台 POM、JAR 与封存清单，离线第三方缓存单独提供。两套客户均逐项校验运行库摘要。历史 PASS 未计入本轮通过数。
- macOS 26.6.2，Maven 3.8.3，JDK 17.0.1 x86_64 和 21.0.6 Zulu arm64，编译目标 Java 17。时区 Asia/Shanghai。Docker 29.9.3，独占 MySQL 8.4.13 单主库、C07 Redis 7.4.12，服务仅发布到回环随机端口。两套 JDK 的 User、IAM 源外实库依次运行，验证器只清理本次实例。具体镜像、实例和资源清理结果见各目录的 `mysql-environment.log`、`services.log` 和清理记录。
- 初次根构建使用的第三方缓存缺 Boot 和 MyBatis-Plus BOM，离线模型解析失败。换用含所需依赖的第三方缓存副本，排除全部旧平台文件。另从 Maven Central 取得架构反例所需 6 件，逐项复核第二阶段 `arch-cache.sha256` 后使用。临时 ABI 驱动第一次未正确捕获反例检查器主动退出，调整驱动识别预期的 `SystemExit` 和原错误消息后，双 JDK 全量重跑。产品与正式验证器均未调整。

## 复核结果

每套 JDK 均独立执行下列项目。各运行入口退出码为 0。各自的 `jdk17/`、`jdk21/` 目录内保留脱敏结果。

| 项目 | 实测与复核路径 |
| --- | --- |
| 根构建 | 41 模块、56 套件和 282 项测试，失败、错误、跳过均为零。详见 `reactor.txt`、`root.tsv` |
| 实际制品 | 41 份 POM 与原件完全一致。28 个 JAR 逐项比较路径与内容，差异限于 ZIP 容器元数据及 Maven `pom.properties` 注释时间戳，未声称整包字节一致。JDK 17、21 各 396、386 个类，均为 major 61。见 `artifacts.tsv`。五份 V1 逐字节核对第一阶段样本、实际候选包和本轮新构建，见 `sql.tsv` |
| 架构及公开制品 | `architecture.txt` 7 项与 `l2.txt` 329 项检查，含版本、依赖方向、制品和 G07 等正反例。预期失败按验证器对失败原因的检查计入 |
| User 独立接入 | `user.txt`、`user/mysql-cases.tsv`。35 项实库含原 24 项、9 项目录和 2 项替换服务，前后核对精确方法集。API-only 运行、旧字节码、引导、重复引导拒绝、回读、C02 与 C09 进程按预期完成。引导重复退出 1 并核对已关闭错误码 |
| IAM 独立接入 | `iam.txt`、`iam/c*-all-cases.tsv`。C03／C06／C07 的 HTTP 组合执行 3／2／2 项，各另有 1 项最终包进程检查。C03 仅 User、Auth，C06 另接 Permission，C07 另接 Tenant 和 Redis。C03、C06、C07 最终运行库依次为 73、75、109 件。校验打包适配器、依赖、租户缓存值与过期、全局未写入及清理 |
| 清单控制 | `controls.tsv`。用独立构造的 32 份输入验证精确清单，User 及 IAM 三组各 1 份正常被接受。分别去掉一项、重复、错类、同编号异名、跳过、失败、错误，全部拒绝。此项只验证检查器 |

**A25 单列。** `AccountIntegrationTest.wp05_a25_profileUpdateDoesNotGrantReadAccess` 使用真实 HTTP 和非本人普通目标。具备 UPDATE_PROFILE 的控制主体 PUT 成功，核对回执、已提交资料、更新人和未变化的资格版本。两条详情读取均不可得，LIST、DIRECTORY 均拒绝。无权主体和受限目标分别 PUT 403，资料、资格和审计字段与原快照一致。服务调用及 SPI 判定序列逐项断言，旧本人修改路径仍保留。岗位编辑需要的双权由 L3 单独负责。

**实库边界和成本。** 45 人样本、同名、精确 ID、组合筛选、20／1／0 分页、溢页与上限 10、Unicode 和字面特殊字符由目录测试逐一断言。缺身份、错误资格、授权异常均未查目录。成功非空代表页同连接 1 条计数和 1 条四列取页，无详情、凭据或资格版本。计划、连接和隔离级别见 `user/directory.txt`。ID 与含 ID 组合命中主键，关键词或状态计数可全表扫描。计划中的 rows 是估计值。计数后另一会话提交改名、停用和新增，原页仍见原 2 人，再读见 3 人。普通及只读外层挂起恢复、未提交开户不可见、回滚、连接释放、存储故障恢复均有实库断言。

**资格读取。** `UserAuthenticationService.findEligibility(long)` 为单 ID 契约。默认实现调用一次即进入独立的 `REQUIRES_NEW + READ_COMMITTED` 只读事务，查 ID、状态和资格版本。目录使用独立的 `REQUIRES_NEW + REPEATABLE_READ`，保持 JDBC 读写模式。目录两条 SQL 的上界只针对已通过授权的代表性非空页，不包含调用方身份、岗位授权、目标保护和成员影响核实。外层持有连接时还需内层连接。管理读取另经 L2 Permission。其 subjectRoles 按主体返回含停用角色和历史资格的已保存绑定，rolePermissions 按角色返回包含停用项的配置。只看当前有效权限会漏掉应受保护的关系。若联合实测主要开销是这两项，应优先评估 L2 Permission 保持原语义的批量读取，逐目标校验权限并明确快照、缺失、故障拒绝与客户替换约束。单人账户资格调用须单独计量。本次未变更公共能力，未减少影响范围，未缓存资格。千级、万级数据和前端等待归联合实测。

## 独立接入反馈

1. **接入与诊断。** 以 `docs/guides/l2/user.md` 全局账户目录示例和 `docs/governance/verification.md` 的 User 增量兼容入口操作。单独的纯 API 消费只需 User API 及 core-common、core-model、core-exception 四件。提取指南原样代码，在源外编译并用受控代理核实 LIST／仅目录／无权三种接线、精确长 ID、NORMAL、1×20 与一次调用，见 `guide-consumer.tsv`。此处记录最后一次探针的编译及进程耗时，临时探针改用每次生成的合成查询后双 JDK 再跑，未输出查询值。真实 SQL、授权和故障由标准客户另外证明。对已有 Starter 客户，无新增生产依赖、开关或迁移。维持原唯一授权 Bean，明确接入一个目录回调。允许主体必须覆盖全局，含系统和停用账户及总数。局部范围客户不能使用全局结果事后过滤。
2. **替换和升级。** 现有方法引用与 8 个 UserAction 保留。旧授权逻辑仅许可 LIST 时，目录默认拒绝。旧管理服务替换实现无论是否传入条件均明确不支持，适配示例在授权后仅读客户目录，拒绝及故障均未回落默认库。Starter 仍会核库，替换客户承担真实数据源、可信身份、授权和一致性成本。外部目录例只覆盖首屏样例及拒绝、故障。未验证任意第三方实现或多主从路由。
3. **兼容证据。** `before.txt`、`after.txt` 和 `checks.txt`。16 个原公开类型的签名保留，新增 2 个记录和 2 个默认方法。对第一阶段 4 个旧依赖重新编译并运行旧源码，生成 2 个类与第二阶段封存字节一致。用封存的旧类优先加载新 API 通过。继承两个同名默认方法的旧样例在旧库运行，换新库后重编被拒，旧类调用报 `IncompatibleClassChangeError`，显式覆盖并拒绝后重编运行通过。分别替换旧 API 和旧 Starter，封存核对均拒绝。切换前排查同名实现和继承冲突，核对同批依赖。仅完整旧栈可用于回退评估，不得把新查询接到旧包或退回全量列表。实际 L3 只写调用、数据恢复和停写条件另验。
4. **证据命名。** 历史 `user/customer-runtime.sha256` 来自 Maven build-classpath，54 件含 8 个 JUnit 及测试辅助库。本轮以 `customer-classpath.sha256` 标明该集合，核对最终包 `C02-delivery.sha256`、`C09-delivery.sha256` 与运行树 `customer-tree.json`，各 46 件依赖一致且不含测试库。以最终包为准。建议后续工具统一命名，保持历史原件不变。

## 复验方法

每个 JDK 单独设置匹配的 JAVA_HOME 和 PATH、东八区、独占临时目录、MAVEN_OPTS 的 `-XX:TieredStopAtLevel=1` 与临时目录属性。安装仓库、架构仓库、客户仓库和证据目录分离。以下命令中 ROOT_REPO 为本轮根构建安装仓，ARCH_REPO 只含第三方，CANDIDATE 在只含第三方的副本中加入第二阶段 `jdk*/repository/` 原件。OLD_CLASSES 来自同 JDK 第二阶段 `legacy/classes/`。工作目录分别为只含平台构建输入的独立副本和当前平台工程根目录。

```sh
mvn -B -o -fae -Dmaven.repo.local="$ROOT_REPO" clean install
python3 -B -u tools/verify-architecture.py -o -Dmaven.repo.local="$ARCH_REPO"
python3 -B -u tools/verify-l2.py --candidate-repo "$CANDIDATE" --evidence-dir "$RUN/l2" -- -o
python3 -B -u tools/verify-user.py --candidate-repo "$CANDIDATE" --legacy-classes "$OLD_CLASSES" --evidence-dir "$RUN/user" -- -o
python3 -B -u tools/verify-iam.py --candidate-repo "$CANDIDATE" --evidence-dir "$RUN/iam" -- -o
```

- 根安装后调用 `tools/t10_support.py` 的 `seal_candidate` 并核对原件。JAR 内容摘要按文件名排序，忽略目录条目，对每项依次追加文件名 UTF-8、一个零字节和文件内容 SHA-256 原始 32 字节后再计算 SHA-256。仅在 `pom.properties` 中把 Maven 生成的日期注释行归一为 `#TIMESTAMP`，其余内容逐项字节比对。
- ABI 复验使用 `javac -proc:none -encoding UTF-8 --release 17`、`java -cp`、`javap -public -s`。原样例取第二阶段 `abi/` 和 `legacy/`。本次独立 `GuideConsumer.java` 与指南的 `DirectoryAccess.java` 单独编译，运行时只提供生成的类及对应 `user/api-only-runtime.sha256` 四件。受控 JVM 代理只验证示例参数，不计入正式客户用例。

## 时间与返工

各计时包括对应验证器的离线副本准备、构建、运行和清理，见 `timings.tsv`。本机同时进行其他验证，JDK 的 CPU 架构也不同。以下时长仅供排期，不宜直接比较运行性能。

- JDK 17，USER，453 秒。
- JDK 17，IAM，572 秒。
- JDK 21，USER，66 秒。
- JDK 21，IAM，99 秒。

未向外部人员求助。环境返工一次，改用完整的第三方缓存。兼容检查临时驱动修正一次。指南接线无需工程改动，实际外部实现仍须客户自行适配、测试。客户切换、正式验收与发布均不在本次范围。
