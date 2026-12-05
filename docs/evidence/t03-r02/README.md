# L3-T03-R02 执行与验收报告

2026-12-05，**L3-T03-R02 技术验收 PASS，待负责人复核**。初判、终判均为 **V2**，A01–A24 通过，达到技术退出条件。负责人已接受 R01 的原 V2 结论并正式关闭 R01。R02 的关闭与下一专项的授权仍由负责人决定。[治理状态](../../status.md) · [原 R01 验收](../t03-r01/README.md)

## 实施基线与结束状态

下表的目录均相对本次 `platform-workspace/`，三个都是独立 Git 工作树。开工核对两仓规范、架构与路线、V1–V4 验证规则、L2 资源描述与 User/Auth 接入约束，以及 P01、T03、R01 原始证据。P01 已关闭，T03 的原 V3 已通过、人工复核暂停。R01 在原状态表为技术 PASS 待复核，本次按负责人决定登记 CLOSED 并单项开展 R02。

| 工程目录 | 开工基线 | 结束状态 |
| --- | --- | --- |
| `platform-parent/` | `prod-L2-20261202`，`7f1a838a81643b7f652dc12c76f6fce006ff4299`，工作树及暂存区干净 | 同 HEAD，3 份文档修改，暂存区为空 |
| `platform-reference-app/` | `dev`，`17399e6dafaa23818bfdb3735128f96af397f753`，工作树及暂存区干净；另有 Git 忽略的本机旧交付物 | 同 HEAD，8 份已有文件修改，42 份旧路径删除，新增本报告和 4 份证据，暂存区为空 |
| `platform-sql-exporter/` | 目标目录不存在 | 已初始化独立本地 Git，初始分支 main，无 HEAD、提交或远端。21 份工程文件未暂存，测试结果在忽略的 target 内 |

平台制品版本为 0.2.0-SNAPSHOT。参考服务为 com.platform.reference:reference-server:0.1.0-SNAPSHOT，Boot 3.5.16、release 17。实际运行树含平台 Web、MyBatis、Security、User、Auth 与应用用 Connector/J 9.7.0。原迁移工程单独锁定 Flyway Core/MySQL 11.20.3 和 Connector/J 26.10.0。构建环境为 macOS arm64、Maven 3.8.3。成功导出使用 JDK 17.0.1 与 21.0.6；JDK 8 用于拒绝验证。没有升级依赖、修改 BOM 或发布制品。

## 工程、文件及职责

```text
platform-sql-exporter/
├── AGENTS.md、README.md、.gitignore
├── export-sql.sh、sql-export.properties
├── configs/{reference-app,erp}.properties
├── build/{export_sql,artifacts,module_plan}.py
└── tests/
    ├── verify_sql_delivery.py、test_publication.py
    └── fixtures/{customer-erp,demo-business}/
```

[逐文件变更清单](files.txt)列出三个工程的新增、修改、删除，以及跨工程迁移对应关系。两个客户夹具的 POM、描述和原 SQL 按字节迁移。参考应用原 server 和 web 下无文件变动。旧执行器的 `V1__verify_reference_location.sql` 是仅执行 SELECT 1 的测试探针，随其专用测试退出；基线 Git 可查。

**保留的 R01 能力。** Shell 定位入口，Properties 选择客户 POM、模块、输出。Maven effective-pom 和完整 runtime dependency:list 解析实际制品，临时 POM 按真实资源配置生成客户本次资源 JAR。内嵌 GAV、模块 ID、资源路径、对象归属、依赖与版本数值顺序均须核对。输出保留原名与原始字节，生成顺序、来源、执行说明和 SHA-256，拒绝覆盖。正式实现仅位于新工具。

**拆分依据。** 原 export_sql.py 调用 prepare_resources.py 中的 artifacts、scan_assembly、check_sql_owners、is_migration_sql，并复用 module_plan.py 的描述解析与排序。原 build-delivery.sh 也调用这两份模块生成和校对候选锁。新 artifacts.py 仅保留 Maven 原件读取及 SQL 归属检查。module_plan.py 保留通用字段，剥离计划序列化、历史表、锁前缀、等待时间、批准升级起点和结构指纹校验。

**旧字段的使用者。** 原构建、计划与 Java 执行器使用 history、lockPrefix、lockWait、upgradeFrom、schema.*。现有 Auth 描述确实携带 upgradeFrom 和四个 schema.1.*。平台 `tools/migration-descriptor/verify.py` 仍核对声明的结构指纹，各 Starter 的历史检查仍按各自代码执行。新工具可读只有通用字段的描述，也可读带旧字段的原件；旧字段的值不影响导出结果。

**L3 清理。** 移除 ops/migration 源目录、Java 作业及其 SQL 导出分支、专用 POM、打包与执行脚本、迁移凭据配置、候选与批准锁、指纹预检、专用测试。T03 制品检查改为只比较服务 Boot JAR 与实际平台原件；T03 MySQL 夹具保留隔离容器、开户和回收，移除迁移操作及 migrator 账号。今后复跑该开户夹具前，须在其自行创建的两套隔离库中准备满足 Starter 条件的真实业务结构及历史。业务认证、首次开户批准机制、平台侧独立 Flyway 作业均保留。

**本机既有成果。** 按负责人本轮确认，将旧目录下 Git 忽略的 target 整体移至工作区的 `.local-archive/L3-T03-R02/target/`。私有归档父目录权限为 0700；20 份文件同卷移动前后的 inode、长度及权限完全一致。含本机配置的归档不进入任何工程或证据包。历史报告和截图保持基线字节，原报告中的旧命令只对应当时修订。负责人另行确认清理工作区根的 3 个 IDEA XML：移除旧 Maven 导入、专属编译 profile 和两条失效编码路径，其余两个 Maven 导入目标均存在；IDE 操作历史与数据源配置保留。

## 实际使用与验收样本

从工作区根目录执行。以下 macOS 命令选择已安装的 JDK，依赖使用客户的 Maven 仓库。Linux 将 JAVA_HOME 设为本机支持的 JDK，校验命令可用 sha256sum。

```sh
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
cd platform-sql-exporter
./export-sql.sh
(cd target/delivery/reference-app && shasum -a 256 -c checksums.sha256)
./export-sql.sh configs/erp.properties
(cd target/delivery/erp && shasum -a 256 -c checksums.sha256)
```

`./export-sql.sh configs/reference-app.properties` 是默认参考配置的显式等价调用，用在新目标上。每个客户可另存配置，POM 与 output 均相对该文件，模块来自实际装配。工具 README 说明资源接入、环境和 Maven 参数。[参考应用接入说明](../../getting-started.md)

本轮成功样本已保留在工具工程 `target/acceptance-r02/reference-app/` 和 `target/acceptance-r02/erp/`，同级 originals/ 保存用于比对的三个原始 JAR。默认及 ERP 示例目标留给下一次实际导出。验收后已释放本轮临时 Maven 仓库副本，原有 Maven 缓存未变更。源码内持久证据见[命令、退出码和测试结果](verification.txt)、[原件与新旧包逐文件对比](comparison.txt)、[两份实际 manifest](manifests.txt)。

## A01–A24 逐项判定

| 项 | 结果 | 实际检查 |
| --- | --- | --- |
| A01 独立工程 | PASS | 工具目录及 Git 根独立，工程文件、入口、配置、文档与客户夹具齐全。 |
| A02 独立使用 | PASS | 平台根 POM 无新增模块。将工具复制到含中文和空格的新路径，从外部目录运行 ERP 验收；只装配客户自有 SQL、完全移除平台依赖的配置也成功。 |
| A03 离线于数据库 | PASS | 正式入口仅运行 Python 标准库和 Maven 资源目标，配置仅三键；客户导出进程关闭 stdin，无数据库环境或凭据。工具工程没有生产 POM、Flyway、JDBC 或 SQL 执行入口。 |
| A04 默认入口 | PASS | 工具根目录无参数运行，产生 4 份参考 SQL；4/4 摘要通过。 |
| A05 显式配置 | PASS | configs/reference-app.properties 由命令行位置参数加载，完整结果与默认包相同；L3 指南命令也实际执行通过。 |
| A06 多客户与路径 | PASS | 两份正式客户配置、ERP 夹具配置、相对 POM/输出、同级目录及绝对路径成功。 |
| A07 异地、中文与空格 | PASS | 外部目录以绝对脚本路径执行，独立工具、客户项目和交付路径包含中文与空格。 |
| A08 参考应用 | PASS | com.platform.reference:reference-server 实际解析 User/Auth，结果为两个模块各 V1、V2。 |
| A09 独立 ERP | PASS | org.example.erp:order-entry:1.4.0 使用自有 erp-backend POM 和兄弟资源目录。客户 JAR 和两个 Starter 共交付 7 份。 |
| A10 新 SQL | PASS | 客户副本从 6 份开始，恢复 V10 和索引声明后交付 7 份，无需批准锁。 |
| A11 三方字节 | PASS | 删除旧代码前，R01 和 R02 分别导出两个客户。4/4、7/7 均逐字节匹配本轮 Maven 原件，清单及摘要文件也分别相同。 |
| A12 排序 | PASS | ERP 配置先列 demo-business，但它依赖 auth，实交顺序 user、auth、demo-business；客户脚本顺序 1、2、10。 |
| A13 来源与摘要 | PASS | 逐行检查 GAV、原始路径、顺序、输出、SHA-256；完整包通过系统校验，修改测试副本后校验非零。 |
| A14 非法装配 | PASS | 重复或非法模块、集合不匹配、缺前置模块、缺描述的同坐标旧 JAR、客户占用 User 路径及未声明 SQL 均失败，回归断言对应诊断。 |
| A15 已有成果保护 | PASS | 再次导出被拒绝，原包复验成功；原子发布时预先存在的空目录也保留原 inode。 |
| A16 并发与失败 | PASS | 同目标两个真实 CLI 分别退出 1/0，胜出的整包与基准相同，无暂存遗留。模拟写入一份 SQL 后存储失败，目标不存在、旧包保留，可重试成功。macOS 和 Linux 各通过两项文件系统用例。 |
| A17 双 JDK | PASS | 本批制品下 JDK 17.0.1、21.0.6 的参考应用完整包 diff -r 为零；真实 JDK 8 被入口提前拒绝。 |
| A18 旧执行器清理 | PASS | L3 无原目录、专用 POM、生产或测试迁移 JAR、锁或可运行兼容入口；现行脚本无旧调用。服务实包无 Flyway 依赖。 |
| A19 唯一实现 | PASS | 工作区内三个工程仅独立工具维护正式导出入口与 Python 实现；L3 和平台均不复制实现。 |
| A20 工具说明 | PASS | 核对命令、三键、路径、安全、描述、来源、首装/升级与限制；实际运行默认、显式及 ERP 示例和 README 的测试入口。 |
| A21 有效文档 | PASS | 核对变更文档链接、L3 操作指南、工程规范、平台指南、构建和 CI 引用。历史架构决定标明时代与替代关系。 |
| A22 历史 SQL | PASS | 平台冻结 SQL 与 HEAD 相同，两个客户夹具全部 POM、描述和 SQL 与 L3 基线逐字节相同；参考应用无生产业务 SQL 文件被删除。 |
| A23 平台公共契约 | PASS | 平台差异限 3 份文档。八个 L2 Starter、所有 POM/BOM、API、数据库启动及平台校验工具无源码变化。 |
| A24 治理授权 | PASS | 两仓治理已对齐。R01 CLOSED，R02 V2 技术 PASS 待复核。T03 人工核验暂停，T04、L2-T15 及后续解耦专项均未获本轮开工授权。 |

## 验证范围与剩余限制

V2 涵盖真实 Maven 装配、独立消费、双 JDK 导出、路径/资源/并发负例、L3 独立构建和依赖检查。平台由当前 HEAD 在预先排除 com/platform 的隔离库重新 install。本轮 L3 离线构建初次缺 Surefire provider，补件后还缺 JUnit launcher；从已有第三方验证缓存补齐，同版本重跑成功。测试共 13 项，失败、错误、跳过均为 0。14 个嵌套平台 JAR 与同批原件相等。平台 CI 文档策略 17 项通过。

本轮未改变或操作业务数据库、认证实现和共享运行机制，未连接 referencelocal，未重跑八项 L2 MySQL 实库、完整浏览器或 V4 客户交付验收。Linux 只验证 Python 3.8 文件系统发布，两套 JDK 的端到端 Maven 导出在 macOS 执行。现有 Starter 对真实历史和业务对象的要求仍阻止仅手工建表的新库直接启动 T03。下项 **L2/L3 数据库迁移机制解耦与 Flyway 全面移除专项** 仅列候选，等待单独授权。没有执行 Git 提交、推送、合并或发布。
