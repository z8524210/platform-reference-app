# L3-T02-R01 技术验收

**V2 技术验收 PASS，RA01–RA26 全部通过，达到技术退出条件。** T02 和 R01 均待负责人复核。

2026-12-05。范围为 L3 独立迁移工具、交付脚本、文档及专项验收。负责人的开发库与既有账号均未参与。

## 研发基线与变更

| 工程 | 分支和真实 HEAD | 开工状态 |
| --- | --- | --- |
| platform-parent | `prod-L2-20261202` · `1030d5a04c1c30173e4ec0a7ade9c309051b475c` | 工作树、暂存区均干净 |
| platform-reference-app | `dev` · `89652509c43751a6688adcd2592274c637ae5878` | 工作树、暂存区均干净 |

平台 0.2.0-SNAPSHOT，应用 0.1.0-SNAPSHOT，Boot 3.5.16，Java release 17。构建用 Maven 3.8.3、Zulu 21.0.6、Python 3.12.6。Flyway Core/MySQL 11.20.3、Connector/J 26.10.0。真实 MySQL 8.4.13。Compiler 3.13.0、Dependency 3.8.1、Jar 2.4、Shade 3.6.0。额外以 macOS JDK 17.0.1、无网络 Linux Temurin JRE 17.0.21.1 跑交付入口。

核对平台根 POM、BOM、L2 数据规范、治理状态及八个独立作业。各能力位置为 `db/platform/<能力>`、历史表为 `flyway_<能力>_history`。当前平台 HEAD 与 T02 所用修订 `32787e3c…` 之间仅变动两个治理文档，复用的原 User Starter SHA-256 与 T02 留档相同。L3 原作业按所有者显式选择路径和专属历史，支持 migrate、validate、经审批的 baseline-0；库锁、平台 User 锁、直接 SELECT 元数据可见性、对象冲突和旧 V1 拒绝均保留。server 只直接选装 Web、MyBatis 和 MySQL 驱动。本期无业务 SQL。原 B01–B12 仍为历史验收记录。

L3 修改现有 README、docs/{architecture,roadmap,status,getting-started}.md、.gitignore、zip_pakage.command、ops/migration/pom.xml、MigrationJob.java 及 verify_mysql.py。新增文件分工如下。

| 新增位置（除说明外相对 ops/migration） | 内容 |
| --- | --- |
| build-delivery.sh、build/{prepare_resources,verify_inputs}.py | 独立构建、合并前来源冲突检查、输入与许可证复验 |
| plans/{application,user-verification}.properties | 正式空清单与专项审核清单 |
| distribution/{README.md,migrate.sh,migration.properties.example,THIRD-PARTY-NOTICES.txt} | 面向部署方的交付文件 |
| 源码包 DatabaseSettings、MigrationPlan、SchemaChecks、SqlExport | 配置、发现、数据库元数据保护、离线文件交付 |
| verify_config.py、verify_export.py、src/test/python/fixture_packages.py | 口令/配置、文件/进程隔离、演进和失败夹具 |
| L3 docs/evidence/t02-r01/ | 本报告与 build.txt、config.txt、export.txt、mysql.txt |

无文件删除。平台仓库无改动。server、web 生产代码与依赖均未变更。迁移工具沿用原运行依赖；Shade 和 Python 标准库服务于研发打包。

## 实现及交付

应用构建将两个 Maven 阶段串起。在 Shade 前，根据真实解析结果核实 Maven 坐标、原始归档、正式路径、冻结字节及来源唯一性。只将获批 SQL 放入最终 JAR，保留 SPI 并按原坐标存放许可及输入摘要。清单由应用研发维护，部署连接文件不能指定模块、SQL 或批准路径。运行时先读取自身 JAR、枚举登记目录、核对 SHA-256 并按 Flyway 版本排序。

数据库操作随后读取连接配置。环境变量逐项优先于 JAR 旁的 properties；可指定 MIGRATION_CONFIG。密码只接受专用环境变量或无回显控制终端。空清单直接退出。持有目标库和适用的平台锁时，预检所有相关模块后串行执行；Flyway 校验历史和 checksum。显式批准多个模块的全新空库安装时，首模块普通迁移，后续模块写入单独的 0 基线并执行 V1 起所有脚本。已有库只允许按模块审核新增历史。导出路径完全独立于 JDBC，创建专用新目录、独占写入原始字节，并在完成前保留 INCOMPLETE 标志。

使用方法及 DBA 授权见[研发和交付指南](../../getting-started.md)。真实生成目录相对 L3 根目录如下。交付 JAR 的原始第三方声明在 `META-INF/migration/licenses/`，GAV 对应的输入摘要在 `META-INF/migration/artifacts.sha256`。

```text
ops/migration/target/
├── delivery/
│   ├── migration/
│   │   ├── migration.jar
│   │   ├── migrate.sh
│   │   ├── migration.properties.example
│   │   ├── README.md
│   │   └── THIRD-PARTY-NOTICES.txt
│   └── user-verification/         同样五项，仅供 User 专项
└── exports/
    ├── application/
    │   ├── README.md
    │   ├── manifest.txt
    │   └── checksums.sha256
    └── user-verification/
        ├── README.md
        ├── manifest.txt
        ├── checksums.sha256
        └── 01-user/
            ├── V1__create_user_accounts.sql
            └── V2__document_user_schema.sql
```

README 说明前提与执行顺序，manifest 把模块、来源、版本、路径与 SHA-256 关联，checksums 直接供校验命令使用。正式空包的 checksums 无条目。SQL 导出是按版本的原件；手工执行后的数据库须经结构和基线审核才可切换到 Flyway。

## RA01–RA26

本表引用的 B、C、E、M 分别对应[构建取证](build.txt)、[配置与跨系统实跑](config.txt)、[离线与文件取证](export.txt)、[真实 MySQL 取证](mysql.txt)。记录内有命令、退出状态、候选摘要和实际终态。

| 编号 | 结果 | 实测与依据 |
| --- | --- | --- |
| RA01 | PASS | 正式与专项均能直接 java -jar 运行。B/E/M |
| RA02 | PASS | 4 份合并后的 SPI、提供者类、原许可、SQL 逐项核验；用真实 MySQL 加载驱动与 Flyway。B/M |
| RA03 | PASS | 同级文件有效、环境覆盖和显式缺文件按预期失败。C/M |
| RA04 | PASS | 真实 PTY 无回显，非交互缺密码退出；显式 root、URL/文件密码键和额外参数均拒绝，未出现随机哨兵值。C/M |
| RA05 | PASS | 对照 server POM、空清单、包内容；在正式包显式选择 User 会失败。B/E/M |
| RA06 | PASS | 正式 migrate/info/validate 成功；实库连接审计增量为 0，空库没有对象。M |
| RA07 | PASS | 合并前拒绝来源冲突/缺件/内容漂移/假坐标；运行时拒绝语义重版及未知脚本。B/E |
| RA08 | PASS | macOS 与 Linux 的独立调用目录及含空格路径实跑；补测无 JAR、旧 Java、非法动作、进程状态 37 的透传。B/C/E |
| RA09 | PASS | 专项空库真实执行 2 个 SQL，三张业务表和独立历史，22 个 User 列带注释。M |
| RA10 | PASS | 实际执行形成 V1，再以审核演进包执行 V2、V3；原校验和与业务行保留。M |
| RA11 | PASS | User 和受控多模块均可重入，待迁移数归零。M |
| RA12 | PASS | 空库 info 报待执行 1/2、validate 非零，已安装后均成功；general_log 未观察到迁移账号 DDL/DML。M |
| RA13 | PASS | 错库、对象/视图/约束、权限、错误校验和、失败历史及未经审核的 User V1 均拒绝，检查存储终态。M |
| RA14 | PASS | 验证库锁与平台 User 锁竞争、并发 2/0、预检零写入、显式整批首次安装及 first 完成/middle 失败/last 未动。M |
| RA15 | PASS | 禁读工程、原仓库及构建路径后运行真实迁移；Linux 无网络容器仅挂载交付目录亦可运行。C/M |
| RA16 | PASS | 既有单模块、显式基线、精确授权、对象保护及分权回归。验证指南空库运行身份和实际构建、部署命令。B/C/M |
| RA17 | PASS | Shell 与 JAR 支持默认和指定输出目录。E |
| RA18 | PASS | 网络被禁、未注入数据库配置；JVM 未加载数据库配置/JDBC/Flyway 引擎/Socket；另以实库连接审计交叉验证。C/E/M |
| RA19 | PASS | 正式包 0 条业务 SQL，专项只含 User；未登记夹具未导出。B/E |
| RA20 | PASS | Starter、专项 JAR 与三次导出逐字节相同；V1 2346 字节、V2 4199 字节。C/E |
| RA21 | PASS | 保留模块、原名和版本；跨模块按清单，模块内顺序为 V1、V2、V10。E |
| RA22 | PASS | README、manifest 与 checksums 经内容断言，macOS/Linux 校验命令均成功。C/E |
| RA23 | PASS | 资源缺失/重版/冲突/异常路径、链接与输出冲突失败；在 V2 写入故障后保留失败标记。B/E |
| RA24 | PASS | 同机进程隔离探针获 EPERM；独立 Linux 运行环境无源码、Maven、MySQL 或可用网络仍导出。C/E |
| RA25 | PASS | 正式产物与导出目录均无 User SQL，目录内仅三份交付说明与校验文件。B/E |
| RA26 | PASS | 同一 User 候选先真实迁移，再导出、校验与查询，数据库历史与只读约束有效。M |

## 风险、治理与验证边界

初判与终判均为 V2，影响局限于独立部署与文件导出。使用已选工具的构建、受影响依赖、安全负例、双系统交付入口和真实 MySQL 取证。已验收 T02 的前端和平台公共层没有本轮运行行为变更，旧 B01–B12 的其余回归没有记为本轮执行。

MySQL DDL 可能部分提交；失败模块需要人工核对现场，后续模块不执行。多模块新装的审批语义区别于普通 migrate。未知存量路径、手工建库后的自动接管都保持拒绝。自定义 JDBC URL 选项受单实例连接边界约束。导出目录要求父路径受信，文件系统 ACL 由部署方控制。将来的能力接入需要审核模块专属锁、表/约束、可升级起点及 SQL 摘要，再更新清单和实库验证。

T01 已正式关闭。T02 保留原 V2 技术 PASS，待负责人复核。R01 未正式关闭。T03–T10 和 L2 后续建设均未启动。两个仓库均未提交、推送、合并或发布制品。平台工作树干净，L3 保留本轮未暂存的改动，两个暂存区均为空。
