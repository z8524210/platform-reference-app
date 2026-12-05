# L3-T03-P01 数据库迁移工具通用化与模块自描述验收报告

## 1. 完成结论

2026-12-05，技术验收 **PASS**。初判、终判均为 **V3**。跨两个独立 Maven 工程的资源契约、真实部署锁、历史升级和独立交付均有本轮实测证据。M01–M18 全部达到技术退出条件，P01 待负责人复核。正式应用当前迁移范围为空。

## 2. 实际研发基线

| 工程 | 分支 | 开工及交付时 HEAD | 项目版本 |
| --- | --- | --- | --- |
| platform-parent | prod-L2-20261202 | `1030d5a04c1c30173e4ec0a7ade9c309051b475c` | 0.2.0-SNAPSHOT |
| platform-reference-app | dev | `aad29518886e3a424f1b94f7d3b71108b15f015e` | 0.1.0-SNAPSHOT |

开工时两处工作树及暂存区均干净。Maven 3.8.3，Java release 17，JDK 17.0.1 和 21.0.6。Spring Boot 3.5.16，独立迁移作业使用 Flyway Core/MySQL 11.20.3、Connector/J 26.10.0；server 的 Boot 管理驱动为 9.7.0。实库为 MySQL 8.4.13。两套 JDK 各自从无平台制品的隔离库安装平台，再单独验证 server。平台每套 241 项、server 每套 2 项，失败、错误、跳过均为零。[平台及 SQL 取证](platform.txt)

## 3. 改造前问题

开工 HEAD 的 `MigrationJob` 按字面值 user 获取 `platform.user.` 锁，又以模块名判断 SQL 位置、固定历史表和对象分支。`SchemaChecks` 维护三张 User 表、各个约束名，直接查询 User 历史，使用 V1、V2 成对出现决定是否拒绝升级。其他模块无法用该路径表达自己的对象或合法升级。`plans/user-verification.properties` 由应用维护来源、位置、历史表及脚本摘要；平台制品尚未携带机器可读的迁移描述。已有全库锁、Flyway 校验、显式共库审批、凭据和导出保护作为本次回归基线。

## 4. 实际架构

1. 模块在原始 Maven JAR 的 `META-INF/platform/migration.properties` 声明模块名、所有权及确有需要的覆盖。默认 SQL 位置为 `db/platform/<模块>`，历史表为 `flyway_<模块>_history`（连字符转下划线），模块锁为 `platform.<模块>.` 加库名 SHA-256 的前 40 个十六进制字符，默认等待 15 秒。
2. 应用选择文件只写 `modules=` 或逗号分隔的标识。构建从真实应用薄 JAR 和 Maven 解析的运行依赖中逐件读取原始描述和 SQL，再按前置依赖和选择顺序生成确定性候选。候选列出生效策略、GAV、版本、文件名和摘要。
3. 研发查看差异、审核资源和数据库策略，显式接受锁定文件。正式构建重算计划并逐字节比对批准锁。Shade 前保留原始来源，整包中为各模块分别保存描述及许可。作业启动时核对批准计划、描述与 SQL 后，再进入实库或导出路径。
4. 实库写操作取得数据库及全部所需模块锁后，先预检整批，再按拓扑顺序调用原生 Flyway，逐模块核验实际历史与对象。离线导出直接读同一 JAR 的已批准原始 SQL。

## 5. 两个工程的修改

| 工程 | 实际文件与职责 |
| --- | --- |
| 平台 | 新增 User/Auth Starter 的两份同路径描述及 `tools/migration-descriptor/verify.py`。更新 `docs/guides/l2/{development,user,auth}.md`、`docs/governance/{status,l2-roadmap}.md`。 |
| L3 构建 | 更新 `ops/migration/build-delivery.sh`、`pom.xml`、`build/{prepare_resources,verify_inputs}.py`；新增 `build/module_plan.py`。现有两份选择清单精简为模块标识，新增组合选择和三份审核锁。 |
| L3 运行及验收 | 更新 `MigrationPlan.java`、`MigrationJob.java`、`SchemaChecks.java`、`SqlExport.java`、`distribution/README.md`、`verify_mysql.py`、`verify_export.py`、`src/test/python/fixture_packages.py`。客户夹具文件见第 10 节。 |
| L3 文档与评审包 | 更新根 README、`docs/{architecture,getting-started,roadmap,status}.md`、`.gitignore`、`zip_pakage.command`，增加本报告及同目录证据。评审 ZIP 保留公开模块描述，继续排除部署连接配置。 |

两仓均无删除。平台业务 Java、公共 API/SPI、BOM、历史专项、四份既有 SQL，以及 L3 的 server、web、数据库配置解析器和部署 Shell 均无源码差异。新增模块使用已有 Maven、Python 标准库、Flyway 和 JDBC。[完整 Git 文件清单](git-files.txt)

## 6. 负责人使用方式

从 L3 根目录执行。已获取本轮平台制品的开发机可以直接构建，使用旧 SNAPSHOT 的开发机先按[接入指南](../../getting-started.md)将当前平台安装到同一个本地仓库。

```sh
cd ops/migration
cat plans/application.properties
./build-delivery.sh
./target/delivery/migration/migrate.sh
./target/delivery/migration/migrate.sh export --output ./customer-sql
```

实际引入模块后，在应用 POM 登记对应依赖，编辑 `plans/application.properties`。例如获准装配两项能力的客户写 `modules=user,auth`。每轮选择新的候选路径。先执行以下两条，查看 SQL、来源和结构策略差异。首次生成新批准锁可与空文件比较。

```sh
./build-delivery.sh plan application target/plans/review-1.properties
diff -u plans/application.lock.properties target/plans/review-1.properties
```

研发明确批准本轮差异后再运行以下命令。候选生成和正常构建均保留原批准文件，已有输出目录应另起新名。

```sh
cp target/plans/review-1.properties plans/application.lock.properties
./build-delivery.sh application target/delivery/review-1
```

非空交付包进入其目录后，执行 `cp migration.properties.example migration.properties`，用实际部署值填写 `migration.schema`、`migration.url`、`migration.username`。执行下列命令时终端无回显读取密码。自动化通过密钥管理注入 `MIGRATION_PASSWORD`。普通安装、状态和校验命令分别为 `./migrate.sh`、`./migrate.sh info`、`./migrate.sh validate`。如是全新库首次安装多个模块，填写实际审批号，再运行 `./migrate.sh baseline-0 "$APPROVAL_ID"`。已有客户对象的库须分模块审批，按 `./migrate.sh 模块名 baseline-0 "$APPROVAL_ID"` 安装。失败后保留现场供 DBA 核对。客户模块接入见第 10 节及[完整开发和部署命令](../../getting-started.md)。

## 7. 最终交付目录

本次使用独立输出路径，保留此前交付包。以下路径均相对 L3 根目录。部署时交付包含 JAR、可执行 Shell、配置示例、说明与第三方声明的整个目录。

| 范围 | 本轮真实交付目录 | 本轮真实 SQL 导出目录 | SQL 数量 |
| --- | --- | --- | ---: |
| 正式 server（空清单） | `ops/migration/target/p01/delivery/migration/` | `ops/migration/target/p01/exports/migration/` | 0 |
| User 专项 | `ops/migration/target/p01/delivery/user-verification/` | `ops/migration/target/p01/exports/user-verification/` | 2 |
| 独立 User、Auth、客户组合 | `ops/migration/target/p01/delivery/fixture-verification/` | `ops/migration/target/p01/exports/fixture-verification/` | 5 |

验收的 JAR SHA-256 和批准锁 SHA-256 均逐包记录。导出目录均含说明、manifest 与 checksums。正式空包可直接运行，数据库连接数增量为零。[制品及锁摘要](build.txt) · [导出终态](delivery.txt)

## 8. M01–M18 逐项验收

| 编号 | 结果 | 本轮实测及依据 |
| --- | --- | --- |
| M01 | PASS | 两个 JDK 的实际 Starter 都包含描述；实库按每个版本核对所有表、已声明对象、约束归属及类型、索引和 Auth V2 列。[平台](platform.txt) |
| M02 | PASS | 四份冻结 SQL 均逐字节比较了开工 Git 对象、旧 JAR、工作树、两份新 JAR，各自摘要一致。[四个 SHA-256](platform.txt) |
| M03 | PASS | 复核执行路径及源码检索；Java 和通用资源准备层按模块数据操作。新增模块上线时编译的运行类与稳定基线相同。[源码及编译](export.txt) · [实库](mysql.txt) |
| M04 | PASS | User/Auth 默认目录和历史名保留；客户覆盖目录、默认历史与锁生效，数据库实际记录了锁名及顺序。[构建](build.txt) · [实库](mysql.txt) |
| M05 | PASS | 缺失和重复描述、非法名称或属性、无效路径、同源歧义、跨制品 SQL、对象所有权、环和错误升级契约均有拒绝用例。[构建负例](build.txt) · [包内负例](export.txt) |
| M06 | PASS | 两套 JDK、不同仓库重建所得候选逐字节相同。依赖排序将输入 user,demo-business,auth 解析为 user,auth,demo-business，变更可直接 diff。[候选记录](build.txt) |
| M07 | PASS | 未经批准的 SQL、描述和来源变化拒绝构建。产生候选、构建成功或拒绝后，原批准锁摘要均保持；独立客户版本获批后才可增量执行。[构建](build.txt) · [实库](mysql.txt) |
| M08 | PASS | 与真实 server 运行装配交叉验证；空正式包无业务 SQL，选装遗漏及无描述 SQL 被拒绝，两个专项分别只携带 2、5 份 SQL。[装配负例](build.txt) · [独立交付](export.txt) |
| M09 | PASS | MySQL 8.4.13 全新库经显式审批，User 2、Auth 2、客户 1，三份独立历史，含历史共 11 张表。[实库](mysql.txt) |
| M10 | PASS | 同组合重跑 0/0/0，validate 通过，历史与业务对象符合预期。JDK 17、21 均实际连接数据库。[实库](mysql.txt) |
| M11 | PASS | 原 Auth V1 真实历史 checksum=703780151。V1 尚无 V2 的列和约束，结构匹配时只执行 V2，原会话、审计数据和校验和保留。[结构依据](platform.txt) · [实库](mysql.txt) |
| M12 | PASS | 原冻结脚本真实创建的 User V1 在通用入口被拒绝，原历史保留；平台专项接管与数据审核仍独立。[实库](mysql.txt) |
| M13 | PASS | 同一库中新工具持锁时，并发运行原 UserMigration 与 AuthMigration，两者均真实等待并按原生 15 秒超时。实测四把命名锁随持有会话释放。[实库](mysql.txt) |
| M14 | PASS | 表、同名视图、历史、异主约束及错误校验和拒绝；Auth V1 六类结构漂移均在写入前阻断，包括同名索引改列序、未来版本对象提前存在。[实库](mysql.txt) |
| M15 | PASS | 可预知后序冲突使待升级 Auth 零写入。真实 Auth V2 权限故障保留 User 已完成、Auth 失败、客户未执行及失败历史，重试仍拒绝。共库审批与锁排序均实测。[实库](mysql.txt) |
| M16 | PASS | 独立客户 Maven 制品成功发现、排序、首装、幂等、导出；资源或归属冲突拒绝。新增 V2/V3 仅改模块材料及批准锁，继续使用同一执行器。[构建](build.txt) · [实库](mysql.txt) · [原始字节](export.txt) |
| M17 | PASS | macOS 拒读源码、Maven 库和原制品并禁止联网；Linux 只读容器仅挂载交付目录。Shell 与 java -jar 均独立运行，五份 SQL 与原件相同。[离线](export.txt) · [Linux](delivery.txt) |
| M18 | PASS | 实库配置、账号授权、密码及退出、读操作零写入、历史冲突、运行中失败、独立交付、数值版本顺序、原始字节、覆盖保护和 INCOMPLETE 标记均在本轮最终包重验。[实库](mysql.txt) · [导出](export.txt) · [配置与 Shell](delivery.txt) |

## 9. 安全机制复核

数据库连接核对 schema、专用账号和 MySQL 8.4。全局锁 `ref.` 加库名摘要前 60 位（共 64 个字符），随后按模块锁前缀排序获取所需模块及其传递依赖的锁。同一连接在全批预检、Flyway 执行及事后核验期间持锁。info 和 validate 同样尊重锁并保持只读。版本链、脚本 checksum、对象归属、对象生效版本与获准升级起点共同约束写操作。

Auth V1 的四张表依据冻结 SQL 在独立实库得到 DDL 指纹。完整匹配后才可升级。User V1 仍走有专项结构和数据审核的原入口。后续模块仅有可预检故障时整批零写入；真实 DDL 故障按已提交状态报告，须人工恢复和重新审批。未引入自动 repair、clean 或历史重写。[实库正反例](mysql.txt)

SQL 和描述在合并前核验 GAV、字节与归属，正式构建对照批准锁，运行前复核包内资源。离线导出使用新目录，拒绝覆盖和危险路径，中途失败保留 INCOMPLETE。已批准的 SQL 原始字节可由交付的校验文件复核。[构建](build.txt) · [导出](export.txt)

## 10. M16 客户模块接入证明

客户测试模块只提供下列材料（相对 `ops/migration`）。

| 文件 | 职责 |
| --- | --- |
| `src/test/fixtures/demo-business/pom.xml` | 客户薄 JAR 的 GAV 与真实 Maven 装配 |
| `src/test/fixtures/demo-business/src/main/resources/META-INF/platform/migration.properties` | 声明 demo-business、自有对象、requires=auth 和自定义 SQL 目录 |
| `src/test/fixtures/demo-business/src/main/resources/db/customer/demo/V1__create_demo_item.sql` | 创建客户自有表 |
| `src/test/fixtures/fixture-verification.project` | 将专项模式定位到该 Maven 工程 |
| `plans/fixture-verification.properties`、`plans/fixture-verification.lock.properties` | 应用选择及经核对的实际来源、SQL 和策略 |

客户 JAR 的 GAV 是 `org.example.customer:demo-business:0.1.0-SNAPSHOT`，原件整包 SHA-256 为 `8268f9de06226bb9f5d6e012a97fc81de74bbc52a5da44dcbb07b2b8f96df015`。导出的 V1 与原件相同，摘要为 `554498accd8f6a005a81ef266b6320af7feaf4226d796a8ac7ca8345dfb0c30c`。执行器稳定后接入上述材料；后续客户演进夹具又直接核对执行器字节码相同。真实库验证前置 Auth、历史 `flyway_demo_business_history`、首次执行 1、重复 0 及独立 V2/V3 演进。客户在自己的应用中将描述和 SQL 放入真实 Maven 薄 JAR，在应用选择文件登记模块，再按第 6 节接受审核锁即可。[构建及冲突](build.txt) · [实库](mysql.txt) · [客户原件独立重建](export.txt)

## 11. 限制

本次覆盖 MySQL 8.4，实测补丁版 8.4.13。描述采用一个薄 JAR 对应一个模块，所有权字段支持按起始版本新增对象；改名、删除或依赖业务数据的旧库接管须专项审核。Auth 的获准结构含引擎、字符集及排序规则，DDL 呈现不同会保守拒绝。表定义摘要未覆盖触发器和业务数据，DBA 仍需按场景检查。未对其他六个 L2 模块作推断。

构建需使用含新描述的真实 Maven 制品。普通构建锁定来源 GAV、迁移原始字节及生效策略，原始 JAR 整包摘要另随本次交付归档。同版本 SNAPSHOT 重新打包可能改变整包摘要，比较候选文件可区分迁移契约有无变化。部署只需要适用 Java 和经审核的交付目录。MySQL 的不同模块和多条 DDL 不提供整批事务回滚。

## 12. 治理、Git 和临时环境

2026-12-05，负责人接受并正式关闭 T02、T02-R01，取消 T02-R02。MD01–MD09、T03-D02 及 P01 单项授权已登记。P01 技术验收后停在负责人复核；T03 主任务及 T04–T10 尚未授权。既有验收档案保留在原路径。

两个 Git 仓库均停留在开工分支与 HEAD，改动在工作树，暂存区为空，未提交、推送、合并或远程发布。临时测试数据库、构建环境和开发者已有环境的处理见[交付及清理记录](delivery.txt)。本次可用的三个交付目录及三个导出目录保留于本地 target，二进制未加入 Git。[文件明细](git-files.txt) · [L3 状态](../../status.md)
