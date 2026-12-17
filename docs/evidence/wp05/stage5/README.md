# WP05 · 第五阶段联合验证与交付复核

2026-12-17，上海时间。**已完成本轮 V3 联合验证，建议保留用户检索成果，暂缓无条件交付和专项关闭。** 在一万户、一千成员的合成样本中，普通目录授权只提交一次，页面约 10 秒提示结果未确认，约 115 秒后数据库才确认绑定及审计。已生效的授权在原窗口仍显示未配置。该问题影响实际办理，建议先评审修正范围，再作技术退出判断。未执行正式验收、负责人接受、发布或客户切换。

- [A01–A27 逐项结果、旧断言去向、岗位演练及恢复决定](acceptance.md)
- [资格读取、授权时延、并发等待和改进顺序](cost.md)
- [平台独立接入、兼容性和复验方法](platform.md)
- [L3 制品比对](artifacts.txt) · [类级测试](tests.tsv) · [新装及第一跳](new-install.txt) · [升级与错版](upgrade.txt) · [HTTP 和事务](http.txt) · [真实页面和时序](workflows.txt) · [截图索引](screenshots.sha256)

## 基线与范围

任务书为工作区《WP05 用户检索专项评估与实施任务书》v2.2，SHA-256 为 `86dcadb6be98b18b215778f1c3b75f47a8c6fee24b7ea94ea5afc2b3c8555dde`。负责人已确认前四阶段，仅授权本阶段。按完整工作树、实际制品、跨仓授权、迁移与恢复风险，初判及终判均为 V3。此次新增验证入口和脱敏证据，更新状态、路线、限制和办理说明。未改生产实现、公共契约、SQL、依赖、前端构建输入或部署表。未暂存、提交或推送。

| 输入 | 复核 |
| --- | --- |
| 平台 | prod-L2-20261202，`193850589bf34d6300862c8fba4467b44dae185d`。进入时 32 项工作树差异，本阶段仅更新治理状态的 WP05 行 |
| L3 | dev，`9e752337fc65326a11a19746adf1e162e26fedd4`。进入时 113 项工作树差异。与平台一起在开工前复核已有改动、未跟踪文件和空暂存区。第五阶段续改 7 份说明，新增 5 份验证入口与 19 份报告、数据和索引，完整工作树共 137 项差异。新增和续改见[差异清单](changes.sha256)，相对本轮入口，不含清单自身 |
| 受限原件 | 工作区 `.local-archive/wp05/` 下 [第一阶段](../stage1/README.md) 001、第二阶段 002、[第三阶段](../stage3/README.md) 001、[第四阶段](../stage4/README.md) 001，均为 20261217。分别全量回读 237、259、113、103 件，另核第三、四阶段截图。原批仅作输入、旧基线和历史比较。下称 S1–S4 |
| 本轮归档 | `stage5-20261217-001`，123 件，[清单副本](archive.sha256) SHA-256 为 `910744349e2007e6999b8a726faafafb8229c7f85a07eb842ba6c355d5f2c0ed`。baseline 含两仓进入时全部可见文件及差异摘要，provider 含平台实跑和客户证据，l3 含重建工具、探针、原始分组数字及依赖树，upgrade、timeout 含独立演练说明和复验入口。未放入测试密钥、账户凭据、截图库或个人配置 |

**证据适用性。** L3 各用一份独立离线仓库，先隔离旧平台坐标，再按 JDK 加入 S2 的 69 件原件，核对服务中 20 个平台 JAR、129 个应用类及五份 V1。两套服务和前端 42 件资源分别与 S4 对应文件逐字节一致。平台重新构建的 JAR 比较另见[平台复核](platform.md)。独立客户和 L3 运行以封存制品为准。开户工具首次整包比对失败，双 JDK 分别核验 1,542 个同名解压条目、内容和 CRC，差异在封装元数据。重建版用于本批开户、恢复和授权 IT，其他 L3 路径按 S4 封存工具复测，两种摘要均存档。错版组合只在隔离反例中使用。

## 本轮实测

- **L2 及独立客户**每套 JDK 都通过 41 模块、282 测试、7 项架构门禁、329 项 L2 检查、35 项 User 实库用例。C03、C06、C07 共 7 项 HTTP 和 3 项最终包验证。核对默认实现、替换服务、旧签名和字节码、装配拒绝和精确用例清单。公开契约及独立客户指南继续适用。
- **L3**每套 JDK 各 73 服务测试和 15 开户工具测试，JDK 21 另有 3 项独立 IT，共 179 项。两套 vue-tsc、94 项前端测试、生产构建、预览代理验证通过。以上测试失败、错误及跳过均为零。构建保留大分块提示。MySQL 8.4.13 单主库使用独占容器、临时数据、随机回环端口。UTC 和上海时区分别运行。未操作个人实践库。
- **办理与升级**Chrome 159.0.8154.60、Playwright 1.62.1、Node 22.16.0、pnpm 10.20.0、Vite 7.3.8，Python 3.12.6。15 批 147 张原件限 `.local/evidence/wp05/s5-*/`，目录 0700、文件 0600。既有四类回归入口的固定输出按本次独立批号归位后逐件复核。已查看同名长 ID、长昵称、移动确认、停办、收权、旧服务和超时前后等图。截图和演练为合成岗位资料，不代表实际客户反馈。
- **修正与重测**平台缓存和 ABI 驱动问题见平台报告。首轮同岗查找未还原普通头像，补齐头像、空联系方式和逐码策略核验后整批重跑，取 comparison-002。JDK 17 旧列表对照的首版辅助分类将表名中的 count 误作聚合，修正为匹配 SELECT COUNT 并交叉核对，改用 compare17b 结果。初版只供追溯。授权监测与超时偏差见[原始分组](grant.txt)，主机调试轮解除绑定超时后终态未知，不计入完整通过。独立新实例全组和补测均完成，产品页面的等待与未决状态问题仍然存在。
- **交付限制**实测范围为单实例、单主库、合成数据和有限并发。未验证跨主机灾备、任意外部目录、客户自定义路由、持续峰值、真实操作人员效率或客户现场恢复能力。不能承诺容量。关键路径超时风险应另行决策。客户仍须按[岗位交接单](../../../administration.md#升级与岗位分权交接单)、[装配要求](../../../getting-started.md#wp05-装配核对)及[恢复前提](../../../../sql/upgrade/README.md#提交核对与恢复)核实旧只写调用、授权策略、审计身份、版本配套及在途写入。

## 执行与复验

从 L3 根执行，使用全新私有输出目录和全新批号。平台与应用均用 JDK 17.0.1 和 21.0.6、Maven 3.8.3。按[平台命令](platform.md#复验方法)、[第三阶段入口](../stage3/README.md)和[第四阶段入口](../stage4/README.md#复验入口)执行两套离线构建、SQL 提取、原件核对、开户、矩阵、独立 IT、真实 HTTP、两套时区、生产构建及各浏览器场景。matrix 使用 S3 封存入口并从当前 ops/verification 导入，附加核对部署表。原件升级命令见归档 upgrade/upgrade.md。各成功入口退出 0，预期拒绝由相应检查器校验错误语义。新装日志中 DB_AUTH_FAILED、DB_CONNECTION_TIMEOUT、DB_TLS_FAILED 等为专门验证的诊断反例。实际复验包和截图需使用独立新批号，不能覆盖封存批次。

以下为增量入口。S1、S4 指对应绝对目录，JAR、DELIVERY、TOOL、DIST 用 S4 的 jdk21 服务、baseline、工具和 dist。OUT 是本次新建私有目录，BATCH 未使用。无头浏览器按第四阶段准备。授权对照使用本机已有 Linux JRE 和 Python 镜像，不拉取新镜像，具体要求见 grant.txt。

```sh
umask 077
python3 -Bu ops/verification/wp01_upgrade.py "$S1/search21/baseline" "$S1/upgrade/old/server/target/reference-server-0.1.0-SNAPSHOT.jar" "$S1/upgrade/verify21/server/target/reference-server-0.1.0-SNAPSHOT.jar"
python3 -Bu ops/verification/wp05_directory_cost.py "$DELIVERY" "$JAR" "$TOOL" "$OUT/reads.json"
python3 -Bu ops/verification/wp05_grant_cost.py "$DELIVERY" "$JAR" "$TOOL" --linux
python3 -Bu ops/verification/wp05_grant_cost.py "$DELIVERY" "$JAR" "$TOOL" --linux --repeat
python3 -Bu ops/verification/wp05_handoff.py "$DELIVERY" "$JAR" "$TOOL" "$DIST" "$BATCH"
```

JDK 17 旧列表对照以该 JDK 的环境运行归档 l3/compare17b.py，传 S4/jdk17，PYTHONPATH 指向 L3 的 ops/verification。首轮与补测的授权驱动分别在 l3/first-scan 和 l3，三处共用函数的语法树一致。超时原件按 timeout/timeout.md 核实，当次引用的授权夹具为 first-scan 版本。l3/reverse.py 为 S1 真实旧栈复核，运行副本须另指定未用的截图批次，配套 reverse.mjs、APP 绝对路径和已核过的 S4 dist。归档内整理报告用的辅助脚本依赖当时临时输出，仅供追溯。

**停止点**　等待负责人复核本轮结果及是否授权后续修正。未推进 WP04、L3-T06 或其他任务。
