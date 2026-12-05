# L3-T03-R01 SQL 提取与交付验收

2026-12-05，初判及终判 **V2**。A01–A24 技术验收 **PASS**，R01 待负责人复核。负责人已暂停 T03 人工核验，T03 尚未关闭，T04 尚未授权。

本次交付物位于 `ops/migration/target/delivery/sql/`。其中四份 SQL 来自实际 User/Auth Starter，目录内另有客户执行说明、来源清单和每份 SQL 的 SHA-256。该目录是本机实际导出物，按工程惯例由 Git 忽略。在新检出中运行默认入口即可生成。[研发使用指南](../../../ops/migration/README.md) · [逐项验收命令及退出码](tests.txt) · [MySQL 初装与增量升级](mysql.md)

## 基线及变更文件

| 工程 | 开工及交付核对的分支和 HEAD | 范围 |
| --- | --- | --- |
| platform-reference-app | `dev`，`3b670fdb0ab1a8a4193cade065dec59d67c51b45` | 新增 SQL 导出、客户夹具及验收，更新相关现行指南 |
| platform-parent | `prod-L2-20261202`，`d3a61738f9dc8cc4686189b366ac219453295a73` | 仅更新 `docs/governance/status.md` 和 `docs/governance/l2-roadmap.md` 两份治理文档 |

开工时两仓工作树及暂存区干净。原 T03 已在基线提交中，未发现需要保留或处置的旧 R01 实施差异。对照两仓 AGENTS、当前架构和治理、P01/T03 历史验收、实际依赖解析及启动检查后，按能力级验证执行。操作系统为 macOS，Maven 3.8.3，平台 Java 基线为 17。默认终端的 Maven 使用 Java 8，正常导出在当前命令环境选择已安装的 JDK。平台生产代码、公共 API/SPI、BOM、已有迁移 SQL 与描述契约均无修改。

| 类别 | L3 实际文件或目录 |
| --- | --- |
| 新入口 | [export-sql.sh](../../../ops/migration/export-sql.sh)、[sql-export.properties](../../../ops/migration/sql-export.properties)、[build/export_sql.py](../../../ops/migration/build/export_sql.py) |
| 共享代码 | [build/prepare_resources.py](../../../ops/migration/build/prepare_resources.py) 提取原有未声明 SQL 和归属检查，两个入口共用；模块描述、拓扑与版本解析继续使用既有实现 |
| 客户夹具、回归 | [customer-erp](../../../ops/migration/src/test/fixtures/customer-erp/) 中的 POM、导出配置、模块描述、V1/V2/V10 三份 SQL，以及 [verify_sql_delivery.py](../../../ops/migration/src/test/python/verify_sql_delivery.py) |
| 文档 | 根 README，`docs/{architecture,getting-started,roadmap,status}.md`，`ops/migration/README.md`、`ops/migration/distribution/README.md`，本目录的报告、tests.txt、mysql.md |

## 实现及交付判断

| 负责人关注项 | 本轮结果 |
| --- | --- |
| 一次命令能否获得 SQL，是否还要构建 migration.jar？ | 一次 `./export-sql.sh` 直接生成完整目录。正式入口只需要应用资源和 runtime 依赖，不编译应用或执行器，不构建 migration.jar。 |
| 导出要连接数据库或维护批准锁吗？新增 SQL 能否重新导出？ | 无数据库配置项、连接或凭据输入，无批准锁、候选或审批。合法新增版本进入相应 Maven 装配后，在新输出目录直接导出。客户 V10 已验证。 |
| 是否写死客户路径，能否跨工程复用？ | 应用 POM、模块和输出都来自一个配置。只有参考配置选用本工程的 server。独立 ERP 的目录为 erp-backend，坐标、主资源布局和输出位置均不同，使用同一脚本。 |
| 是否使用真实 Maven 装配，是否保留原始内容？ | 对原 POM 执行 effective-pom 和 runtime dependency:list，以生效模型核对构建边界和应用 GAV，以 Maven 实际解析的 JAR 路径查找依赖原件。用同目录临时 POM 保留原始父模型、profile 与相对资源位置，将构建输出重定向到新建临时目录。仅运行标准 resources 和 jar 目标，用本次资源 JAR 取得应用打包后的资源与坐标。扫描原始 JAR，按字节复制每个 SQL。 |
| 模块、SQL 顺序是否正确？ | 先满足 requires，无依赖先后的模块按配置顺序。User、Auth 均无前置依赖；客户 demo-business 依赖 Auth。模块内按数值版本排序，实测 V1、V2、V10。目录按模块隔离。 |
| 能否直接交给 DBA？是否有真实数据库证据？ | 目录含顺序、来源、版本、原始和交付路径、SHA-256 以及首装/升级说明，可整目录交付审核。MySQL 8.4.13 客户端直接执行四份默认 SQL，产生 7 张表、49 列、16 个索引。另一个存量库仅执行客户 V10 后新增索引，已有数据与客户字段保持一致。 |
| 旧工具如何处理？平台契约是否修改？ | P01 的执行器、Flyway、历史锁、部署路径及已有测试保留并冻结。旧入口仍核对锁，新入口复用同一资源归属检查。平台仅两处治理文档更新。 |
| 有无新增依赖、框架或系统？ | 未新增生产依赖或独立插件。使用 Shell、Python 标准库及 Maven 现成目标。没有客户库探测、自动挑选增量或自动化部署。 |

## 验证结果

| 验收范围 | 实际结果 |
| --- | --- |
| A01–A08 配置与环境 | 默认输出、从不同目录指定配置、中文及空格、绝对路径及相对于配置的路径均通过。非法配置、错误 POM、无效参数、重复输出、缺少所需工具及 Maven 实际运行于 JDK 8 均按预期失败。 |
| A09–A16 装配与安全 | 独立 ERP 两次导出 6、7 份 SQL，逐一与独立 Maven package 生成的客户 JAR 和实际 Starter 比对。旧 SNAPSHOT 缺描述、集合不匹配、重复模块、缺前置依赖、未声明 SQL、非法资源和不可信输出路径均被拒绝。 |
| A17–A24 可交付性 | 一次调用直接完成离库导出；新增 V10 直接进入新交付。清单、顺序、说明和 SHA-256 完整；完整包校验成功，测试副本更改一个字节后校验失败。原有成功交付保留。详细退出码见 [tests.txt](tests.txt)。 |
| 扩展 Maven 行为 | 额外用相对父 POM、活动 profile 和开启 filtering 的独立 ERP 副本，分别执行 `mvn -B -o -Prelease-batch -Dmaven.test.skip=true -f "$POM" package`、`./export-sql.sh -f "$CFG" -- -o -Prelease-batch`，均退出 0。V10 内的父版本和 profile 属性展开为相同文本，包内 SQL 与独立 JAR 逐字节相同。自定义 generate-resources 向普通应用 JAR 增加 V11 的另一夹具被导出入口拒绝。 |
| 参考应用原件与稳定性 | 在默认结果中运行 `shasum -a 256 -c checksums.sha256`，4/4 OK，退出 0。逐一使用 manifest 的 GAV 与 resource 在实际依赖 JAR 中读取条目，四项均与 output 的字节相同。等价配置指定新目录，JDK 17 和 21 各离线重新导出，分别与默认包执行 `diff -r`，四条命令均退出 0。 |
| 并发与依赖筛选 | 两进程对同一新目录同时执行 `./export-sql.sh -f "$CFG" -- -o`，退出码分别为 1、0，最终目录内每个文件均与默认包一致。独立客户导出指定 `-- -o -DexcludeGroupIds=com.platform` 后报出影响运行依赖的属性，退出 1，无正式输出。 |
| 真实数据库 | 仅使用隔离、无发布端口的临时容器。参考应用初装和客户存量增量均通过；两项约束负例被 MySQL 拒绝。验证后容器已回收。命令、摘要、返回码与对象结果见 [mysql.md](mysql.md)。 |
| 旧 P01 受影响路径 | 在 ops/migration 下以 JDK 21 执行 `./build-delivery.sh application "$NEW/legacy" -- -o`，再用 `java -jar "$NEW/legacy/migration.jar" export --output "$NEW/legacy-sql"` 离线导出，均成功。两模块 SQL 子目录与新入口逐文件 `diff -r`，退出 0。以下命令复跑原有锁差异、资源归属、依赖、冲突负例，退出 0。 |

```sh
cd ops/migration/build
python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from verify_inputs import policy_checks
with TemporaryDirectory() as directory:
    policy_checks(Path(directory))
PY
```

两仓 `git diff --check`、暂存区检查、Shell 语法、变更 Python 源码解析与变更文档本地路径检查均通过。L3 共 21 个变更文件，平台 2 个。未提交、推送、合并或发布制品。

终判维持 V2。改动集中在离线资源交付和旧入口所共用的检查，故验证两个真实 Maven 工程、实库初装和增量、拒绝场景及旧执行器离线兼容。本轮没有变更服务认证、浏览器、执行器数据库执行行为或公共契约，未复跑 T03 全量浏览器和 P01 全量数据库专项。

## 使用边界与下一次实际操作

1. 日常在 `ops/migration` 执行 `./export-sql.sh`。本轮已生成默认包；要再次导出，保留当前目录并在配置中选择新 `output`。同一 SNAPSHOT 坐标可对应不同内容，应先确认实际仓库和交付修订。
2. 导出器面向 macOS/Linux 和可独立解析的标准 Maven JAR 应用。首次可能需要从 Maven 仓库解析依赖及插件。自定义装配及生成资源的支持范围见[研发使用指南](../../../ops/migration/README.md)。摘要用于内容一致性，DBA 仍需审核脚本、存量结构和数据。
3. 使用 Navicat 前先核验整包。首次安装按包内 README 的顺序执行；已有库先备份并核对历史及结构，仅执行经审核的增量。MySQL DDL 可能隐式提交。
4. **手工导入只完成业务结构。** 实库查不到两张 Flyway 历史表；现行 User 和 Auth Starter 启动检查需要真实历史。首次安装且计划运行 T03 时，要在手工 DDL 前选择能够产生真实历史的部署流程。已手工建表但缺历史的库须单独评估接管；本轮保留公共契约和数据校验。
5. 本轮没有连接或操作 `referencelocal`。负责人决定恢复 T03 人工核验后，可按[快速启动指南第 4 节](../../getting-started.md#4-核对参考应用的数据库就绪条件)在 Navicat 先只读核对。既有历史、业务对象和版本均满足条件，再继续密钥、开户状态和服务启动步骤。
