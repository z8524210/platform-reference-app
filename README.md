# platform-reference-app

这是单企业、单实例的客户参考工程。它用真实 Maven 制品和公开 API、SPI 演示从首次开户、浏览器登录到商品、组织与仓库管理的完整接入。业务代码、部署步骤和实库验证可作为客户项目的起点。库存台账仍在规划中，当前范围不包括完整 ERP 或 WMS。

**当前入口包括工程概览、个人中心和按权限显示的系统管理。** 管理员可维护用户、角色及其授权。普通用户可修改本人密码。获授权的人事、运维人员还可按目标保护规则管理普通账户，详见[管理后台使用说明](docs/administration.md)。User 核验账户，Auth 在线核验会话，Security 建立可信主体，Permission 在每次受保护操作时读取当前授权。

**第一次试用业务功能**　用首账户新增组织和仓库。在「用户管理」给同事分配所需角色，打开「仓库授权」，一次设置仓库查看范围和已有仓库维护范围。例如王五可查看全部仓库，只有北京仓库允许维护。新仓可查，不能维护。见[配置案例](docs/administration.md#给同事开通仓库)及 [WP01 验证](docs/evidence/wp01/README.md)。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 首次开户、本机与远程 TLS、密钥准备及自动化 | [独立 Java 开户工具](bootstrap-tool/README.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

后端和前端入口为 `server/pom.xml`、`web/package.json`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

SQL 由同级独立工程 `platform-sql-exporter` 从客户实际 Maven 装配提取。部署方按清单执行 SQL 并记录实际版本。后端与前端可独立构建和运行。

在 L3 根目录执行以下命令，生成 DBA 可审核的 SQL、执行顺序、来源清单及 SHA-256。已有交付目录须另选新批次名。

```sh
../platform-sql-exporter/export-sql.sh sql/export.properties
```

**先确认数据库版本。** [标准部署 Checklist](标准部署Checklist.xlsx)第 1 步分流。已有标准 T05 库请按 U1–U6 和[增量升级说明](sql/upgrade/README.md)停写、备份试恢复、核对资格、升级并切换前后端，保留原执行记录和时间解释。不得直接启动新服务、重复开户或执行初始化。其他基线先核对差异。

**以下只适用于全新 MySQL 8.4 库。** 在独占窗口按主表 22 步执行一次，数据库操作对照「账号授权模板」和「数据库检查SQL」。

1. [核对部署时间](docs/getting-started.md#部署时间约定)、制品和摘要。按 `target/delivery/baseline/` 的清单依次执行 User、Auth、Permission、Organization、Audit 各一份 V1，再执行 [V001](sql/initialization/V001__create_reference_tables.sql)，核验 26 张表。
2. 一次申请，由 DBA 一次创建并分权授予 bootstrap（临时开户）、runtime（日常运行）两个数据库账号。使用 bootstrap 通过[独立 Java 工具](bootstrap-tool/README.md)或原生作业完成首次开户。
3. 通过[授权前检查](docs/t04-deployment.md#2-首次开户与授权前检查)后，获批 DBA 在专用连接直接执行[零参数 V002](sql/initialization/V002__init_system_permissions.sql)。禁止自动重连，首错停止并回滚或断开。
4. 核验系统角色、27 项权限及策略和实际首账户的查看、维护范围均为显式 `ALL`。验证 runtime 连接后关闭临时连接、锁定 bootstrap，回收临时授权和批准材料。
5. [配置 Spring Boot YAML](docs/getting-started.md#5-部署密钥首次开户与日常启动)，安全注入 runtime 密码，启动后端。按[前端指南](docs/getting-started.md#6-启动前端及浏览器登录)核对 Node.js、pnpm，登录并验证授权、撤权和审计。

[完整部署说明](docs/t04-deployment.md) · [独立工具使用说明](../platform-sql-exporter/README.md) · [参考应用启动条件](docs/getting-started.md#4-核对参考应用的数据库就绪条件)

## 项目评审包

在 macOS 双击根目录的 [zip_pakage.command](zip_pakage.command)，或在项目根运行 `./zip_pakage.command`，即可在项目父目录生成 `platform-reference-app-clean.zip`。脚本需要 Bash 和 Python 3.8+。加 `--full` 生成包含 `docs/` 下 ZIP 附件的完整包；两种模式均排除 Git、开发缓存、构建产物、运行日志和本地环境文件。使用 `--output-dir "../评审包"` 可指定源外目录。校验成功后会替换该目录下同名的旧包。
