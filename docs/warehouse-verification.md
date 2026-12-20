# 仓库授权验证 · L3-VERIFY-01

本机隔离新装，单次只选一例。以下表同时是维护入口。规则依据见[用户仓库授权](administration.md#用户仓库授权)、[授权与审计](architecture.md)及[原同名仓复核](evidence/f019-f020/README.md)。[本批证据和缺口](evidence/l3-verify-01/README.md)。

| 业务问题或缺陷 | 可复用入口 | 保护范围与缺口 |
|---|---|---|
| 员工仅可查东仓，西仓隐藏 | WH-01 [范围和员工探针](../ops/verification/wh_cases.py) | 指定东、维护 NONE，查西及空尾页、隐藏与不存在详情、两仓拒写。未覆盖启停 |
| 读两仓，仅东可改 | WH-02 同上 | 东写成功，西拒写。单例不能排除固定授首行 |
| 读两仓，仅西可改 | WH-03 同上 | 同序交换可改仓，核对写入人及拒写终态。和上一例配对判定 |
| 同名仓跨页、并发冲突、保存回执丢失，重读吻合后误报成功 | WH-04 [浏览器](../ops/verification/wh_browser.mjs)及同一范围观察 | 两会话、旧确认、重读不可用、草稿、单次提交、结果仍未知、员工视图。只覆盖规定桌面时序 |
| A16 键盘辨认对象 | [布局](../web/tests/ux-layout.mjs#L81) | 内存回填，未证系统剪贴板与其他确认窗 |
| A22 作废与两次发送边界 | [收权](../web/tests/wp05-revocation.mjs#L241)和[关窗](../web/tests/wp05-reliability.mjs#L298) | 旧收权分支只核 PUT，登记观察待迁移 |
| R10 查证与停止交叠 | [在途单测](../web/tests/grant-desk.test.mjs#L1174)、[时序](evidence/wp05/reliability-stage5-supplement/verification.md#L7) | 缺两种独立时序驱动，不能据单测推断实包结果 |

后三组只定位旧保护，本入口不执行。WH 属于 L3 客户规则。依赖 User、Auth、Permission、Organization、Audit 五项和仓库装配，文件不参与。客户经批准未选某项才可按实际调用链说明不适用。无组织须重新判断仓库归属，替代登录须验证等价身份和会话。装配不符、必要输入缺失、观察失败均不得跳过。平台维护公共契约，本仓维护适配和业务预期，首期只验证本应用复用。

研发先按业务动作、契约及调用方定位保护。已有方法直接调用，换数据改样本，规则按批准依据更新，独有场景或可重现缺陷补断言，一次性调查留批次。改共用环境或初始化核四例，改页面提示按影响查组件与 WH-04，改 User 实包须核对来源、解析和嵌入，按消费影响补身份、授权与联合验证。测试失败先辨别环境、测试错误、已批规则变化和回归。保留原断言去向，移除、契约及验收变化另审。交付简报复用、改动、新增和缺口，变更入口时同步本页，普通复跑不改表。

## 从独立副本开始

1. 取可信交付方的 L3 干净副本及[验证程序清单](evidence/l3-verify-01/program.sha256)。保留 ops、server、bootstrap-tool、sql、web 和 docs 原结构，不复制 Git、个人配置、旧批次或构建输出。使用独立可写目录，工程根不得经符号链接。若有 Git，同时核对 HEAD、暂存、工作区与新增文件。核对交付方清单后才运行，禁止自行给未知候选重算基线。原工作树若有个人配置，请另取干净副本。
2. 从[本批封存来源](evidence/f019-s4/jvm/s06/summary.tsv)取得 JDK 21 S06 的 server.jar、tool.jar；将[嵌入清单](evidence/f019-s4/jvm/s06/embedded.tsv)中 21 对应的 20 份 C01 消费仓库 JAR 平铺入 platform/。将 [SQL 交付](../README.md#数据库交付)的 baseline 原目录内容放入 sql/，含 manifest.txt、checksums.sha256、README.md 及五个编号目录。以上三组放在同一个独立候选目录，位置可换。仅本轮核准组合可用，预检会比对实际嵌入和各 Starter 内 SQL。
3. 本机 Python 3.11+、JAVA_HOME 指向 21.0.6、OpenSSL、Docker 本机 Unix 上下文、预装 mysql:8.4.13（镜像及制品摘要见 [wh_inputs.py](../ops/verification/wh_inputs.py)）。禁用个人运行覆盖，脚本固定上海时区。每例沿用双库新装及短期开户，2 CPU、2 GiB MySQL 配额，回环随机端口。运行预制包不需 Maven、pnpm 或同级仓库，不替代独立构建门禁。
4. WH-04 另从[四项整改交付](evidence/f019-f020/README.md)取 page/{dist/,inputs.sha256,dependencies.sha256,web.sha256}，在副本 web/ 准备本批锁定的 node_modules（含 Vite），PATH 提供 Node 22.16.0，PLAYWRIGHT_MODULE 和 BROWSER_EXECUTABLE 分别指定 Playwright 1.62.1 的 index.mjs 和 Chrome 159.0.8154.108 的绝对路径。HTTP 三例可不带 page/ 和前端工具。

在工程根执行，CANDIDATE 为上述独立目录的绝对路径。

```text
python3 -B ops/verification/verify.py --help
python3 -B ops/verification/test_wh_cases.py -v
python3 -B ops/verification/verify.py run --case WH-02 --candidate "$CANDIDATE" --data ops/verification/warehouse.json
```

[样本](../ops/verification/warehouse.json)可另存至 ops 与 .local 以外的普通文件。只收 employee（qa. 加 3～12 个小写字母，排除 qa.first）、east 和 west（2～6 个大写字母加两位数字，互异，不使用 BUFFER 前缀）。按东、西创建，列表按 ID 降序。WH-04 插入 21 个过渡仓。其他用例号、动作、期望、跳过开关不可写进样本。直接调用 [run_one](../ops/verification/verify.py) 传相同用例号、候选目录和样本绝对 Path，沿用同样预检与回收。各例独立使用非系统员工，仅有仓库查看和敏感修改动作，从双 NONE v0 扩权一律要求 CHECK。权限办理及平台公共契约的其他路径不在覆盖范围内。

## 读结果和恢复

- 从 BEGIN 的相对路径读 summary.json。退出 0 且 passed、released 均为 true 才是该例通过。inputs 分清生产、程序和样本，scope 用 Q 表示仅查、W 表示可改，audit 是本批范围成功事件数。writes 记录合法变更的响应、版本及最后修改者。WH-04 查 window、images 和 proof。proof 相对于摘要所在目录，原图仅在独立副本的 .local/evidence/wp05/l3-verify-01-批次号/。交付只带脱敏记录。
- REFUSED 退出 2。缺提供方需补 C01 原件，同坐标错包应重新配套，个人配置应换干净目录。预检不写库、不产生已执行批次。运行失败退出 1，先读 phase、first 和 window.failure，再看 observed、connectionError、cleanupError 和 released。强制中断可能来不及写 first。请求不明先按对象、版本、审计和资料独立查证，查不到保留未知，不自动续写或重提。
- 仅在获准回收且原进程及同组子进程已停时执行 `python3 -B ops/verification/verify.py recover --batch 原批次号`。检查唯一标签、镜像、私有归属及实际挂载后回收，保留原失败和 recovery。归属不明、记录冲突或进程仍在时保留现场，禁止批量清理或凭端口杀进程。私有工作区不可外发。
- 回退时停止使用新入口，确认本批残留为零，历史流程继续用各自封存副本及清单。原 T05、WP05 与整改专项保护仍保留，不把旧流程缺失的增量断言视为已验。若只新增浏览器断言，核查 web 构建输入（含配置、锁、依赖、静态资源）、产物清单和脚本依赖。脚本在 ops，不参与页面打包。由交付方对审核后的验证目录重新封存摘要，重跑受影响断言，无需为换样本更新程序清单。
