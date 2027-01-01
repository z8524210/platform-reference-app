# platform-reference-app

这是面向中小微企业和个体经营者的单企业、单实例参考应用。通过真实 Maven 制品和公开 API、SPI，验证开户、登录、商品、组织和仓库管理的完整流程。客户可参考装配、交互、部署和实库验证做法，按实际岗位和业务差异裁剪。当前范围不包括完整 ERP 或 WMS。

**开始一项业务设计**　先读[标准参考应用建设原则](docs/architecture.md#标准参考应用建设原则)，了解没有客户样单时如何推进、哪些事由企业决定，以及怎样区分标准验证与客户交付。任务权限查[当前授权与复核](docs/status.md#授权与复核)。

**认证与查询**　[请求授权与业务事务](../global-specification/development/request-authorization.md) · [普通请求何时获准](docs/architecture.md#普通资料请求如何核权) · [跨模块查询与业务条件判断](../global-specification/development/cross-module-queries.md) · [接线与升级](docs/getting-started.md#认证授权与资料查询)。平台表仍由对应能力写入。

**库存台账**　[库存专项文档索引](库存专项需求/README.md) · [库存台账联动原型](库存专项需求/库存台账联动原型/库存台账交互原型.html) · [详设评审决定](库存专项需求/技术设计/inventory-detail.md#已确认的业务规则)。第 4 步[业务与原型修订稿](docs/evidence/inventory-baseline/README.md#第-4-步业务和交互修订稿)保留试走记录。已交补记权限与凭据细则已确认。第 5 步[总体与详细技术方案](库存专项需求/技术设计/inventory-detail.md#负责人集中评审)待评审，[正式定稿及实施](docs/roadmap.md#库存建设顺序)另批。

[F019、前端四项及 L3-VERIFY-01 已交付范围的关闭决定与限制](docs/status.md#20261221-集中收口)

**日常研发验证**　AI 按[从改动找到测试](docs/warehouse-verification.md#从改动找到测试)判断何时使用 `python3 -B ops/recommend.py` 发现测试、用 `--after` 复核。命令只读，场景执行另用独立环境。

[仓库授权、办理作废与只读对账](docs/warehouse-verification.md) · [L3-VERIFY-01 首期证据](docs/evidence/l3-verify-01/README.md) · [v0.5 后续验证及成本](docs/evidence/l3-verify-01/v0.5.md)

实践中发现的共性缺口按[职责和复用价值](docs/architecture.md#复用评估与核对入口)反馈给平台。标准客户模板待完整实践后提炼。

**我的授权办理 · 独立专项已关闭**　[三版对照、员工目录接入与验证](docs/evidence/role02/README.md) · [本机体验](docs/evidence/role02/README.md#本机体验) · [A 版快速分页与调查](docs/evidence/wp05-f019-a/README.md) · [授权与复核](docs/status.md#授权与复核) · [如何操作](docs/administration.md#从页面找回和处理)。[WP05 已正式关闭](docs/status.md#wp05-实施与复核)。a05 与 ROLE-02 分别封存，均未纳入正式候选。

**review-04 人工核验已收尾。** [新增待办及截图](docs/evidence/ux-r3/manual-results.md) · [八项对照及验证](docs/evidence/ux-r3/README.md) · [当批操作单](docs/evidence/ux-r3/manual.md) · [后续安排](docs/ux-feedback.md#体验整改决策与顺序)。历史入口按对应批次的源码、制品和临时库复看，勿混用 A 版工作树与旧清单。

当前组合限隔离验证。页面、服务、平台制品和数据库须按[同一批次](docs/status.md#现行制品基线)配套，禁止混装或单独上线。遇到授权结果不明，从「我的授权办理」[查原项](docs/administration.md#办理结果与值守)，不要重新提交。

**工作台按当前权限提供商品、仓库和系统管理入口。** 点击顶栏用户名进入个人中心。管理员可维护用户、角色及其授权。普通用户可修改本人密码。获授权的人事、运维人员还可按目标保护规则管理普通账户，详见[管理后台使用说明](docs/administration.md)。User 核验账户，Auth 在线核验会话，Security 建立可信主体，Permission 在每次受保护操作时读取当前授权。

**用户管理**　可按用户名或昵称、账户 ID 和状态检索。先按[岗位与预览说明](docs/administration.md#给同事开通职责)核对读取范围和独立动作。交付前核验[服务、页面、主库与页长](docs/getting-started.md#用户目录启用核对)，仅目录岗位无需补授完整读取。历史对照见 [WP05 第五阶段联合复核](docs/evidence/wp05/stage5/README.md)，修正版按[本人回执与值守要求](docs/administration.md#办理结果与值守)核对。

**第一次试用业务功能**　用首账户新增组织和仓库。在「用户管理」给同事分配所需角色，打开「仓库授权」，一次设置仓库查看范围和已有仓库维护范围。例如王五可查看全部仓库，只有北京仓库允许维护。新仓可查，不能维护。见[配置案例](docs/administration.md#给同事开通仓库)及 [WP01 验证](docs/evidence/wp01/README.md)。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 首次开户、本机与远程 TLS、密钥准备及自动化 | [独立 Java 开户工具](bootstrap-tool/README.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 追溯人工反馈、整改和复验 | [按批次查找](docs/ux-feedback.md#人工验收反馈) · [WP05 收口记录](docs/status.md#wp05-实施与复核) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) · [T07、T08 后续待办](docs/roadmap.md#跨阶段体验待办) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

后端和前端入口为 `server/pom.xml`、`web/package.json`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

使用配套的 `platform-sql-exporter` 读取实际 Maven 制品。先看[交付批次与成功清单](docs/getting-started.md#客户这次要执行什么)和[同版 SQL 规范](../global-specification/engineering/sql-management.md)。下例用于当前五模块全新安装。原样归档用 `full`，老客户增装或升级用 `upgrade --baseline`。

在 L3 根目录执行以下命令，生成 DBA 可审核的 SQL、执行顺序、来源清单及 SHA-256。已有交付目录须另选新批次名。

```sh
../platform-sql-exporter/export-sql.sh sql/export.properties --mode install
```

**先确认数据库版本。** [标准部署 Checklist](标准部署Checklist.xlsx)第 1 步分流。T05 单范围库和 WP01 双范围库从 U1 起按[分段升级指南](sql/upgrade/README.md)到原 WP05，从 T05 开始时在 U1 停写后先备份原库和运行授权，再执行 WP01 增量。到达或已经处于 WP01 时，在 U2 另建恢复点。逐跳处置旧调用，核实旧授权、目录和实际办理。原 WP05（26 表、28 项）从 U5 起，重新停写、核清在途、备份，按 [WP05R 增量与恢复](sql/upgrade/WP05R.md)单独增加登记表及运行列授权。已完成 WP05R 的 24 列库含 UX-R2，从 U7 按 [UX-R3 存量增量与恢复](sql/upgrade/UXR3.md)增加四个登记字段并追加必要列权限。使用支持目录批读的同批 Permission API 和 Starter。存量库跳过新装。

**以下只适用于全新 MySQL 8.4 库。** 在独占窗口按主表 22 步执行一次，数据库操作对照「账号授权模板」和「数据库检查SQL」。

1. [核对部署时间](docs/getting-started.md#部署时间约定)、制品和摘要。核对[首用复核 SQL](sql/upgrade/UXR3__review_grant_labels.sql)及其[变量说明](sql/upgrade/UXR3.md)。按本次实际导出目录（默认 `target/delivery/baseline/`）的清单依次执行 User、Auth、Permission、Organization、Audit 各一份最终版 SQL，再执行 [V001](sql/initialization/V001__create_reference_tables.sql)，核验 19 张平台表与 8 张应用表，共 27 张。
2. 一次申请，由 DBA 一次创建并分权授予 bootstrap（临时开户）、runtime（日常运行）两个数据库账号。使用 bootstrap 通过[独立 Java 工具](bootstrap-tool/README.md)或原生作业完成首次开户。
3. 通过[授权前检查](docs/t04-deployment.md#2-首次开户与授权前检查)后，获批 DBA 在专用连接直接执行[零参数 V002](sql/initialization/V002__init_system_permissions.sql)。禁止自动重连，首错停止并回滚或断开。
4. 核验系统角色、28 项权限及策略和实际首账户的查看、维护范围均为显式 `ALL`。核对 runtime 连接、登记表列授权和[首用前空表检查](sql/upgrade/UXR3.md#运行授权与复核)的 `UXR3_FRESH_CHECKED` 回执后关闭临时连接、锁定 bootstrap，回收临时授权和批准材料。
5. 待全套版本核准后再执行第 18–22 步。[配置 Spring Boot YAML](docs/getting-started.md#5-部署密钥首次开户与日常启动)，安全注入 runtime 密码，启动后端。按[前端指南](docs/getting-started.md#6-启动前端及浏览器登录)核对 Node.js、pnpm，登录并验证授权、撤权和审计。

[完整部署说明](docs/t04-deployment.md) · [独立工具使用说明](../platform-sql-exporter/README.md) · [参考应用启动条件](docs/getting-started.md#4-核对参考应用的数据库就绪条件)

## 项目评审包

使用完整工作区时，在工作区根目录运行 `./zip_all_projects.command`，macOS 也可双击该文件。脚本需要 Bash 和 Python 3.8+，默认在工作区根目录生成包含四个工程的 `platform-workspace-clean.zip`。加 `--full` 生成 `platform-workspace-full.zip`，同时收录本应用 `docs/` 下的 ZIP 附件。两种模式均排除本应用的 Git、开发缓存、构建产物、运行日志、本地环境文件和浏览器原始证据。使用 `--output-dir "../评审包"` 可指定各工程之外的目录。校验成功后会替换该目录下同名的旧包。
