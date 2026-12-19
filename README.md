# platform-reference-app

**WP05 人工验收准备 · review-04**　[八项对照及验证](docs/evidence/ux-r3/README.md) · [启动和人工核验](docs/evidence/ux-r3/manual.md) · [决策和后续安排](docs/ux-feedback.md#体验整改决策与顺序) · [当前授权](docs/status.md#授权与复核)。复看 review-03 时将启动示例中的 `--more` 换成 `--previous`。两版分别校验自己的整套制品、页面和 SQL，独占临时库。

**上一轮人工核验**　[本地核验结果与待办](docs/evidence/ux-r2/manual-results.md)记录负责人实际操作及未覆盖场景。尚未正式验收或关闭。[22 步操作指南](docs/evidence/ux-r2/manual.md)中的命令对应原修订。工程取证见[反馈逐项对照](docs/evidence/ux-r2/coverage.md)和[技术验证报告](docs/evidence/ux-r2/README.md)。

这是单企业、单实例的独立客户参考工程。通过真实 Maven 制品和公开 API、SPI，从首次开户、浏览器登录到商品、组织与仓库管理，检验平台能力能否减少未来客户项目的开发、部署和维护工作。库存台账仍在规划中，当前范围不包括完整 ERP 或 WMS。

客户项目可以参考本工程的装配、交互、业务实现、部署步骤和实库验证。实践发现的共性缺口按[职责和复用价值](docs/architecture.md#复用评估与核对入口)反馈给平台。仓库授权等具体策略需要结合客户岗位重新判断，标准客户模板待完整实践后提炼。

**上轮记录**　review-02 的[当时操作单](docs/evidence/ux-review/manual.md)、[整改和验证记录](docs/evidence/ux-review/README.md)及[问题清单](docs/ux-feedback.md#本轮整改记录)供追溯。

**WP05R 第五阶段补充复核与人工验收准备，限隔离环境。** 页面和服务已配套接入 [grant-v1 授权办理](docs/administration.md#授权办理与查证)。授权结果不明时从「我的授权办理」[核对原项](docs/administration.md#办理结果与值守)。[第五阶段首轮](docs/evidence/wp05/reliability-stage5/README.md)发现的明确停止及未发送提示问题已修正。见[补充复核与交付限制](docs/evidence/wp05/reliability-stage5-supplement/README.md)和[当时的练习指南](docs/evidence/wp05/reliability-stage5-supplement/manual.md)。WP05 尚未正式验收、关闭或批准客户切换。禁止单独上线或混装。原批次用原 SQL、检查表和制品。

**工作台按当前权限提供商品、仓库和系统管理入口。** 点击顶栏用户名进入个人中心。管理员可维护用户、角色及其授权。普通用户可修改本人密码。获授权的人事、运维人员还可按目标保护规则管理普通账户，详见[管理后台使用说明](docs/administration.md)。User 核验账户，Auth 在线核验会话，Security 建立可信主体，Permission 在每次受保护操作时读取当前授权。

**用户管理**　可按用户名或昵称、账户 ID 和状态检索。先按[岗位与预览说明](docs/administration.md#给同事开通职责)核对读取范围和独立动作。交付前核验[服务、页面、主库与页长](docs/getting-started.md#用户目录启用核对)，仅目录岗位无需补授完整读取。历史对照见 [WP05 第五阶段联合复核](docs/evidence/wp05/stage5/README.md)，修正版按[本人回执与值守要求](docs/administration.md#办理结果与值守)核对。

**第一次试用业务功能**　用首账户新增组织和仓库。在「用户管理」给同事分配所需角色，打开「仓库授权」，一次设置仓库查看范围和已有仓库维护范围。例如王五可查看全部仓库，只有北京仓库允许维护。新仓可查，不能维护。见[配置案例](docs/administration.md#给同事开通仓库)及 [WP01 验证](docs/evidence/wp01/README.md)。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 首次开户、本机与远程 TLS、密钥准备及自动化 | [独立 Java 开户工具](bootstrap-tool/README.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) · [T07、T08 后续待办](docs/roadmap.md#跨阶段体验待办) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

后端和前端入口为 `server/pom.xml`、`web/package.json`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

SQL 由同级独立工程 `platform-sql-exporter` 从客户实际 Maven 装配提取。部署方按清单执行 SQL 并记录实际版本。后端与前端可独立构建和运行。

在 L3 根目录执行以下命令，生成 DBA 可审核的 SQL、执行顺序、来源清单及 SHA-256。已有交付目录须另选新批次名。

```sh
../platform-sql-exporter/export-sql.sh sql/export.properties
```

**先确认数据库版本。** [标准部署 Checklist](标准部署Checklist.xlsx)第 1 步分流。T05 单范围库和 WP01 双范围库从 U1 起按[分段升级指南](sql/upgrade/README.md)到原 WP05，从 T05 开始时在 U1 停写后先备份原库和运行授权，再执行 WP01 增量。到达或已经处于 WP01 时，在 U2 另建恢复点。逐跳处置旧调用，核实旧授权、目录和实际办理。原 WP05（26 表、28 项）从 U5 起，重新停写、核清在途、备份，按 [WP05R 增量与恢复](sql/upgrade/WP05R.md)单独增加登记表及运行列授权。已完成 WP05R 的 24 列库含 UX-R2，从 U7 按 [UX-R3 存量增量与恢复](sql/upgrade/UXR3.md)增加四个登记字段并追加必要列权限。使用支持目录批读的同批 Permission API 和 Starter。存量库跳过新装。

**以下只适用于全新 MySQL 8.4 库。** 在独占窗口按主表 22 步执行一次，数据库操作对照「账号授权模板」和「数据库检查SQL」。

1. [核对部署时间](docs/getting-started.md#部署时间约定)、制品和摘要。核对[首用复核 SQL](sql/upgrade/UXR3__review_grant_labels.sql)及其[变量说明](sql/upgrade/UXR3.md)。按本次实际导出目录（默认 `target/delivery/baseline/`）的清单依次执行 User、Auth、Permission、Organization、Audit 各一份 V1，再执行 [V001](sql/initialization/V001__create_reference_tables.sql)，核验 19 张平台表与 8 张应用表，共 27 张。
2. 一次申请，由 DBA 一次创建并分权授予 bootstrap（临时开户）、runtime（日常运行）两个数据库账号。使用 bootstrap 通过[独立 Java 工具](bootstrap-tool/README.md)或原生作业完成首次开户。
3. 通过[授权前检查](docs/t04-deployment.md#2-首次开户与授权前检查)后，获批 DBA 在专用连接直接执行[零参数 V002](sql/initialization/V002__init_system_permissions.sql)。禁止自动重连，首错停止并回滚或断开。
4. 核验系统角色、28 项权限及策略和实际首账户的查看、维护范围均为显式 `ALL`。核对 runtime 连接、登记表列授权和[首用前空表检查](sql/upgrade/UXR3.md#运行授权与复核)的 `UXR3_FRESH_CHECKED` 回执后关闭临时连接、锁定 bootstrap，回收临时授权和批准材料。
5. 待全套版本核准后再执行第 18–22 步。[配置 Spring Boot YAML](docs/getting-started.md#5-部署密钥首次开户与日常启动)，安全注入 runtime 密码，启动后端。按[前端指南](docs/getting-started.md#6-启动前端及浏览器登录)核对 Node.js、pnpm，登录并验证授权、撤权和审计。

[完整部署说明](docs/t04-deployment.md) · [独立工具使用说明](../platform-sql-exporter/README.md) · [参考应用启动条件](docs/getting-started.md#4-核对参考应用的数据库就绪条件)

## 项目评审包

使用完整工作区时，在工作区根目录运行 `./zip_all_projects.command`，macOS 也可双击该文件。脚本需要 Bash 和 Python 3.8+，默认在工作区根目录生成包含四个工程的 `platform-workspace-clean.zip`。加 `--full` 生成 `platform-workspace-full.zip`，同时收录本应用 `docs/` 下的 ZIP 附件。两种模式均排除本应用的 Git、开发缓存、构建产物、运行日志、本地环境文件和浏览器原始证据。使用 `--output-dir "../评审包"` 可指定各工程之外的目录。校验成功后会替换该目录下同名的旧包。
