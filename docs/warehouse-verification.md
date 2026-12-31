# 研发验证与资产复用 · L3-VERIFY-01

## 从改动找到测试

获准研发时，AI 按 EV03「测试维护」主动发现和维护相关测试。满足 EV01 纯文档或注释条件且无额外要求时，跳过推荐和 `--after`。涉及生成、打包、运行、测试、契约或门禁的改动仍按实际影响验证。

需要查找或复核测试时，从 L3 工程根目录执行。普通复跑不写表、不提交运行记录。见[复用与降本复盘](evidence/l3-verify-01/reuse.md)及[对账增强和实测](evidence/l3-verify-01/p0.md)。

1. **发现**　开工可传计划修改的文件。改完默认对比 HEAD 和工作树，含暂存、未暂存及未忽略的新文件。并行任务的无关改动不纳入本轮应验范围，共用输入仍要核对。跨提交用上次有效验证的提交作 `--base`，把当时尚未提交的差异、配置及实际制品变化另纳入。来源不明不猜基线。只传文件时不包含其余 Git 差异。
2. **研发**　先看[入口用途和调用线索](#入口用途和调用线索)，再按原测试预期、契约和调用方筛选推荐。双 JDK、实库、架构及阶段门禁按[本仓分级验证与退出](../AGENTS.md#分级验证与退出)判断。示例命令里的 Maven 仓库、前端依赖及候选仍须按本批配置。
3. **维护**　新功能补独有断言，缺陷用可重现样本先证明原问题，再复验修复。规则变化按批准依据更新预期。失败先区分回归、规则调整、测试错误和环境问题。公共夹具改动或准备退役时用 `--all-callers` 并核对其他调用、文档、旧版本和独有断言。先迁移仍有效保护并实测，确认功能撤销或完全替代且已获移除授权后，AI 在任务内清理过期脚本及当前引用。保留历史原件。无法确认就列为待核。
4. **沉淀**　稳定保护放在对应工程测试或原业务入口。下次自动扫描直接引用。跨层关系无法识别时，在测试正文用一行 `// covers: web/src/views/admin/GrantDialog.vue` 或 Python 的 `# covers: 工程相对文件路径`。每行一个实际文件。改名同步关联，更新验证程序时按已有方式核准封存。一次性调查仅留本地。按本轮最终差异用 `--after` 复核未定位项、失效关联和测试增量。已核实相同输入及范围的上述结果时直接复用。交付简报基线、复用/更新/移除、实测、未覆盖及后续处理。

```text
python3 -B ops/recommend.py web/src/api/warehouseScope.ts
python3 -B ops/recommend.py --base HEAD^
python3 -B ops/recommend.py --after --base HEAD^
```

在独立副本可用 `--candidate "$CANDIDATE"` 只读核验来源、实际嵌入及配套 SQL。仅核当前匹配范围，运行时仍有前后检查。副本无 Git 时显式传文件。单独核对指定业务证据可在 `--after` 后加 `--need WH-02 --summary "$SUMMARY"`，按应验且已选处理，多个摘要逐个传。应验与已选不同、演练或多轮复验用下方原对账入口。退出 0 仅表示所查项目没有待核标记。未提供证据时不能证明已经运行。结果不修改脚本，也不批准删除。

### 入口用途和调用线索

日常改动先选命中的单测和业务入口。改公共夹具时用 `python3 -B ops/recommend.py --all-callers web/tests/wp05-browser-base.mjs` 展开引用。普通输出每个路径最多列六个常规引用，另报历史专用和原批驱动引用数。展开时还会单列推荐器自测样本。静态扫描只识别直接引用、已知的场景名拼接、同名脚本和业务映射，不读取私有批次，不能证明实际运行或断言等价。见[脚本治理验证记录](evidence/l3-verify-01/recommend.md)。

- **多处引用**　核对哪些分支共用本次变更的方法。例如 `wp05_grant_cost.py` 的连接观察仍被选跑入口使用。只改计量分支时不据此跑全部业务。
- **已有引用，待核覆盖**　已有调用方，尚未定位到匹配的测试或业务规则。沿调用核实原断言。**待定位或补测** 则先找人工、动态或旧版入口，确认缺口才补测试。两类都保留 `--after` 待核状态。显式传入历史入口或原批驱动依赖项也要单独核实。普通推荐退出 0 不代表覆盖充分。
- **开户工具**　`bootstrap-tool/tests/terminal.py` 同时服务终端单测和实库编排。先准备同批 `bootstrap-tool/target/bootstrap-tool.jar`、JDK 和 PTY。在 L3 根执行 `python3 -B -m unittest discover -s bootstrap-tool/tests`，仅核终端输入时加 `-p test_runtime.py`。核对实际用例数，直接执行这两个测试文件不会运行测试。开户恢复实库专项按影响另选。
- **封存范围**　`ops/verification` 对应 [program.sha256](evidence/l3-verify-01/program.sha256)，排除顶层 `__pycache__` 和独立样本 `warehouse.json`。`server`、`bootstrap-tool` 和 `sql` 对应 [S06 输入](evidence/f019-s4/jvm/s06/inputs.sha256)。浏览器还核 `web` 的 `page/inputs.sha256`。移动、增删或修改测试均可能使集合或摘要失配。提示只按路径分类，候选仍由 [wh_inputs.py](../ops/verification/wh_inputs.py) 实核，不能按待验目录反推清单。

**历史专用入口留在原位**　下表只限定入口用途，共享方法和同名浏览器脚本分别判断。复验先确认原制品、原样本和历史义务。

| 历史入口 | 使用条件及现行选择 |
|---|---|
| [t04_http.py](../ops/verification/t04_http.py)、[t04-browser.mjs](../web/tests/t04-browser.mjs) | [原 14 项权限](archive/verification-history.md)及 [T04 HTTPS 管理流程](evidence/t04/web.md)。现行新装按[当前状态](status.md#现行新装验证)选择五模块、28 项权限入口。保留撤权、改密及启停断言。 |
| [ux_r2_manual.py](../ops/verification/ux_r2_manual.py)、[ux_r3_browser.py](../ops/verification/ux_r3_browser.py) | review-03 人工复核及 [UX-R3 版本对照](evidence/ux-r3/README.md)。`--previous` 核对并使用封存副本。同名导入不代表执行工作树版本。`ux-r3-history.mjs` 仍被 F019 调用。 |
| [wp05_compat.py](../ops/verification/wp05_compat.py) | 限 SEARCH-R01 原版 42 个页面文件。[新旧组合](../ops/verification/wp05_reliability_browser.py)仍启动 `wp05-compat.mjs`，须分核保护标记、资料及角色终态。 |
| [wp05_reliability_cost_protocol.py](../ops/verification/wp05_reliability_cost_protocol.py) | 限 3.2 与 3.3 同协议诊断。[Linux 复核](evidence/wp05/reliability-stage5/linux/README.md)沿用事务和指纹校验。性能判定暂缓。 |

**需要原批驱动**　以下两组没有随仓独立启动命令。缺原件时保留待核，不单跑 Node，不把历史结果当作本批通过。

- [仓库编辑](../web/tests/ux-grant-edit.mjs) 按[前端四项复核](evidence/f019-f020/README.md)核对 S06 与 W22 或整改页。原驱动在独占新库准备三岗，经 `f019_browser.browse` 指定 `script='ux-grant-edit'`，核对两次保存、仓库审计及办理计数。该脚本不在 `ux_browser.py` 的场景列表内。
- [浏览器计量](../ops/verification/f019_s4_web_cost.py) 按[原计量批次](evidence/f019-s4/performance.md#浏览器实际办理)核对同批服务、页面、独占库和千户或万户样本。原驱动调用 `measure` 启动[同名浏览器脚本](../ops/verification/f019_s4_web_cost.mjs)，核对主库再汇总。

## 同一候选选跑独立业务

采用下节配套制品及独立副本，按影响选择，不整组默认执行。每例沿用原方法及断言，独占容器、开户、密钥和数据，`batch` 只建业务库 t04matrix。原 `run` 默认双库，选 `--single-db` 才只建业务库。双库、实库 IT、故障矩阵、兼容升级或预定逐批实测仍用原入口。每例重新核实输入，禁止混用新源码和旧包。

```text
python3 -B ops/verification/verify.py batch --candidate "$CANDIDATE" WH-02 WP05-SCOPE
python3 -B ops/verification/verify.py batch --candidate "$CANDIDATE" --a22 "$SAMPLE" A22-02 A22-03
```

WH 默认用工程样本，可传 `--warehouse`。A22 需要 `--a22`，WP05 使用原夹具。重复编号拒绝执行。每例自动留外层退出记录，首败停止，按选择项对账。先处理缺证及未回收状态，再单列未执行和受影响项。程序只复用制品和方法，不自动从旧 PASS 免验。

已有独立应验范围时，在 `batch` 中按项传 `--need WH-02 --need WP05-SCOPE`，仅位置参数指定的用例会执行。批末会列出漏选和额外选项。省略 `--need` 时只核已选项。遇到首败先查该例的退出及摘要，后续各例标明未执行。涉及跨批复用时，按实际要跑的部分选跑，再按完整范围做一次下方只读对账。

| 新入口 | 同源旧入口 `wp05_reliability_http.py` | 覆盖及边界 |
| --- | --- | --- |
| WP05-GOV | `--governance` | 七项固定查询、系统岗位和最终权限、同名员工、登记终态。新入口不含 Maven IT |
| WP05-SCOPE | `--scope` | 多来源、指定仓库、范围变化与失效确认 |
| WP05-DENSE | `--dense` | 高关联成员容量边界、停止与收权 |

已按同一候选、环境和时点执行旧入口并取得充分证据时，不重复选对应的同源业务。同一 JDK、候选、样本前提及断言一致且无独立执行要求时，旧 `t05.py wp05` 与 `--governance` 两边的 `--it-repo` 共用连接、凭据、用户授权三项 IT，核实报告后仅在一端指定。其他普通 T05 场景只含前两项。保留两种协议各自的断言和必要复验。

## 请求授权与并发

按[独立副本](#从独立副本开始)的隔离原则准备本次源码和同版 install 原件，另核[实际制品](evidence/plat-auth-01/artifacts.tsv)。本命令不使用 S06 固定候选。使用已批准的本地 Docker、空闲资源和本批隔离仓库。以下命令从副本根目录执行。

```bash
python3 -B ops/verification/plat_auth.py "$DELIVERY" server/target/reference-server-0.1.0-SNAPSHOT.jar \
  bootstrap-tool/target/bootstrap-tool.jar --it-repo "$REPO"
```

[验证入口](../ops/verification/plat_auth.py)只建临时 MySQL。用行等待证明其他资料与不同账号可独立提交。分别验证只改西仓、撤销东仓时的在途编辑和后续请求，核组织启停交错、已删、错域、损坏祖先及异常名称。带 `--it-repo` 时用服务同一批隔离仓库核[选人示例](../server/src/test/java/com/platform/reference/warehouse/CandidateSelectionIT.java)。`t05.py business` 验范围治理版本竞争、回滚与数据可见性。现行授权岗位用 `wp05_reliability_http.py --governance`，旧 `t05.py wp05` 仅配历史协议。`--queue` 验治理读写排队，不要求普通写产生全局锁事件。[首轮程序](evidence/plat-auth-01/program.sha256)和[收尾实测](evidence/plat-auth-01/finish/README.md)按各自服务包核对。

## 仓库与办理场景

规则依据见[用户仓库授权](administration.md#用户仓库授权)、[授权与审计](architecture.md)及[原同名仓复核](evidence/f019-f020/README.md)。[首期证据](evidence/l3-verify-01/README.md) · [A22 与只读对账复盘](evidence/l3-verify-01/v0.5.md)。

| 业务问题或缺陷 | 可复用入口 | 保护范围与缺口 |
|---|---|---|
| 员工仅可查东仓，西仓隐藏 | WH-01 [范围和员工探针](../ops/verification/wh_cases.py) | 指定东、维护 NONE，查西及空尾页、隐藏与不存在详情、两仓拒写。未覆盖启停 |
| 读两仓，仅东可改 | WH-02 同上 | 东写成功，西拒写。单例不能排除固定授首行 |
| 读两仓，仅西可改 | WH-03 同上 | 同序交换可改仓，核对写入人及拒写终态。和上一例配对判定 |
| 同名仓跨页、并发冲突、保存回执丢失，重读吻合后误报成功 | WH-04 [浏览器](../ops/verification/wh_browser.mjs)及同一范围观察 | 两会话、旧确认、重读不可用、草稿、单次提交、结果仍未知、员工视图。只覆盖规定桌面时序 |
| A16 键盘辨认对象 | [布局](../web/tests/ux-layout.mjs#L81) | 内存回填，未证系统剪贴板与其他确认窗 |
| A22-01 个人授予确认后失去角色目录读取再恢复 | [授权办理](../ops/verification/a22_cases.py)及[浏览器窗口](../ops/verification/a22_browser.mjs) | 登记、执行业务均未发，原身份获知作废，关掉的确认不复活，未授予 |
| A22-02 角色配置权限，登记前关闭确认子窗 | 同上 | 登记、执行业务均未发，父窗提示未登记，无新增办理 |
| A22-03 登记成功、执行业务前关闭子窗 | 同上 | 登记一次，业务零次，重开仍是同号待核，冲突添加不可重提 |
| R10 查证与停止交叠 | [在途单测](../web/tests/grant-desk.test.mjs#L1174)、[时序](evidence/wp05/reliability-stage5-supplement/verification.md#L7)、[W22/S06 实包记录](evidence/f019-s4/web/browser.tsv) | 按 [observe 和 inflight](evidence/f019-s4/browser.md#L29) 分别核查证已返回与仍在途。普通停止、stop-check 和 A22 均不能替代。未接入批量入口 |

A16、R10 仅定位旧保护。A22 只覆盖列出的三种时点，保留原[收权](../web/tests/wp05-revocation.mjs#L241)和[关窗](../web/tests/wp05-reliability.mjs#L298)专项。WH 属于 L3 客户规则。依赖 User、Auth、Permission、Organization、Audit 五项和仓库装配，文件不参与。客户经批准未选某项才可按实际调用链说明不适用。无组织须重新判断仓库归属，替代登录须验证等价身份和会话。装配不符、必要输入缺失、观察失败均不得跳过。平台维护公共契约，本仓维护适配和业务预期，首期只验证本应用复用。

研发先按业务动作、契约及调用方定位保护。已有方法直接调用，换数据改样本，规则按批准依据更新，独有场景或可重现缺陷补断言，一次性调查留批次。改共用环境或初始化核四例，改页面提示按影响查组件与 WH-04，改 User 实包须核对来源、解析和嵌入，按消费影响补身份、授权与联合验证。测试失败先辨别环境、测试错误、已批规则变化和回归。保留原断言去向，移除、契约及验收变化另审。交付简报复用、改动、新增和缺口，变更入口时同步本页，普通复跑不改表。

## 从独立副本开始

1. 取可信交付方的 L3 干净副本及[验证程序清单](evidence/l3-verify-01/program.sha256)。保留 ops、server、bootstrap-tool、sql、web 和 docs 原结构，不复制 Git、个人配置、旧批次或构建输出。使用独立可写目录，工程根不得经符号链接。若有 Git，同时核对 HEAD、暂存、工作区与新增文件。核对交付方清单后才运行，禁止自行给未知候选重算基线。原工作树若有个人配置，请另取干净副本。
2. 从[本批封存来源](evidence/f019-s4/jvm/s06/summary.tsv)取得 JDK 21 S06 的 server.jar、tool.jar；将[嵌入清单](evidence/f019-s4/jvm/s06/embedded.tsv)中 21 对应的 20 份 C01 消费仓库 JAR 平铺入 platform/。将 S06 原交付包中 `baseline/` 的内容放入 `sql/`，含 manifest.txt、checksums.sha256、README.md 及五个编号目录。该复验固定历史摘要，不能混入 SQL02 新包。以上三组放在同一个独立候选目录，位置可换。仅本轮核准组合可用，预检会比对实际嵌入和各 Starter 内 SQL。
3. 本机 Python 3.11+、JAVA_HOME 指向 21.0.6、OpenSSL、Docker 本机 Unix 上下文、预装 mysql:8.4.13（镜像及制品摘要见 [wh_inputs.py](../ops/verification/wh_inputs.py)）。禁用个人运行覆盖，脚本固定上海时区。每例独占新装及短期开户，库数按上节入口确定，2 CPU、2 GiB MySQL 配额，回环随机端口。运行预制包不需 Maven、pnpm 或同级仓库，不替代独立构建门禁。
4. WH-04 另从[四项整改交付](evidence/f019-f020/README.md)取 page/{dist/,inputs.sha256,dependencies.sha256,web.sha256}，在副本 web/ 准备本批锁定的 node_modules（含 Vite），PATH 提供 Node 22.16.0，PLAYWRIGHT_MODULE 和 BROWSER_EXECUTABLE 分别指定 Playwright 1.62.1 的 index.mjs 和 Chrome 159.0.8154.108 的绝对路径。HTTP 三例可不带 page/ 和前端工具。

在工程根执行，CANDIDATE 为上述独立目录的绝对路径。

```text
python3 -B ops/verification/verify.py --help
python3 -B ops/verification/test_wh_cases.py -v
python3 -B ops/verification/verify.py run --case WH-02 --candidate "$CANDIDATE" --data ops/verification/warehouse.json
```

[样本](../ops/verification/warehouse.json)可另存至 ops 与 .local 以外的普通文件。只收 employee（qa. 加 3～12 个小写字母，排除 qa.first）、east 和 west（2～6 个大写字母加两位数字，互异，不使用 BUFFER 前缀）。按东、西创建，列表按 ID 降序。WH-04 插入 21 个过渡仓。其他用例号、动作、期望、跳过开关不可写进样本。直接调用 [run_one](../ops/verification/verify.py) 传相同用例号、候选目录和样本绝对 Path，沿用同样预检与回收。各例独立使用非系统员工，仅有仓库查看和敏感修改动作，从双 NONE v0 扩权一律要求 CHECK。权限办理及平台公共契约的其他路径不在覆盖范围内。

## 运行授权办理

三例使用上述 WH-04 的完整候选和浏览器工具。把合成样本 `{"employee":"qa.leaf","role":"qa-field"}` 另存为仓外受限普通文件。两个前缀固定，其后各 3～12 位小写字母，员工排除 qa.first。SAMPLE 和 CANDIDATE 均给出无链接、无 .. 的绝对路径。按表选一例，不依赖其他批次。

```text
python3 -B ops/verification/verify.py run --case A22-02 --candidate "$CANDIDATE" --data "$SAMPLE"
```

操作使用新装库合成管理员，首例沿用原专项的临时失权夹具并恢复。观察器对照两次空请求由浏览器拦截，不送达服务。window 中 control 为对照，registration 和 business 为实际窗口内发起数，pausedAt 为准备时点。delta 顺序为权限审计、确认、审计事件、登记、终态增量。active 为当前活动数，unchanged 为独立回读关系仍为空。第三例另核原号、主体、角色和权限。时序或终态缺证先查首败，未知结果不重发。

## 读结果和恢复

- 从 BEGIN 的相对路径读 summary.json。退出 0 且 passed、released 均为 true 才是该例通过。inputs 分清生产、程序和样本，scope 用 Q 表示仅查、W 表示可改，audit 是本批范围成功事件数。writes 记录合法变更的响应、版本及最后修改者。WH-04 查 window、images 和 proof。proof 相对于摘要所在目录，原图仅在独立副本的 .local/evidence/wp05/l3-verify-01-批次号/。交付只带脱敏记录。
- REFUSED 退出 2。缺提供方需补 C01 原件，同坐标错包应重新配套，个人配置应换干净目录。预检不写库、不产生已执行批次。运行失败退出 1，先读 phase、first 和 window.failure，再看 observed、connectionError、cleanupError 和 released。强制中断可能来不及写 first。请求不明先按对象、版本、审计和资料独立查证，查不到保留未知，不自动续写或重提。
- 仅在获准回收且原进程及同组子进程已停时执行 `python3 -B ops/verification/verify.py recover --batch 原批次号`。检查唯一标签、镜像、私有归属及实际挂载后回收，保留原失败和 recovery。归属不明、记录冲突或进程仍在时保留现场，禁止批量清理或凭端口杀进程。私有工作区不可外发。
- 回退时停止使用新入口，确认本批残留为零，历史流程继续用各自封存副本及清单。原 T05、WP05 与整改专项保护仍保留，不把旧流程缺失的增量断言视为已验。若只新增浏览器断言，核查 web 构建输入（含配置、锁、依赖、静态资源）、产物清单和脚本依赖。脚本在 ops，不参与页面打包。由交付方对审核后的验证目录重新封存摘要，重跑受影响断言，无需为换样本更新程序清单。

## 按需核对证据

一次局部研发直接看原入口即可。多批次、候选更换或待核反例时再使用 [reconcile.py](../ops/verification/reconcile.py)。仅从可信副本读取显式指定的材料，不启动环境，不写报告，不执行输入中的命令。先按本次批准范围和工程门禁确定应验项，另列实际选择项，不能用已找到的记录代替范围。以下是独立示例，按需选用。

```text
python3 -B ops/verification/reconcile.py --before --need A22-02 --selected A22-02 --candidate "$CANDIDATE"
python3 -B ops/verification/reconcile.py --need A22-02 --selected A22-02 "$BATCH/summary.json"
python3 -B ops/verification/reconcile.py --need 17:server --need 21:server --selected 17:server --selected 21:server --jvm docs/evidence/f019-s4/jvm/s06
python3 -B ops/verification/reconcile.py --need WH-02 --need WH-03 --selected WH-02 --reuse "$OLD/summary.json" "$BATCH/summary.json"
```

- `--need` 和 `--selected` 可分别重复，未提供应验来源不判断完整性。执行前无已关联记录表示留待核查。明确未执行用 `--not-run`，获批排除用 `--excluded` 并在简报引用依据。工具不会裁剪门禁。WH-02/03 组合须分别列入。未接入的条款仍由原流程核实。
- `--reuse` 逐份给出经调用方确认复用的历史业务摘要，不将其列入本轮选跑。同一用例不能同时以两种方式抵扣。工具复核用途、退出、回收、固定输入、运行环境和必要观察。遇到清单差异，先看影响和原始证据，不能直接推导出重跑整个批次。另核样本、时序和适用范围。跨版本已确认的等价依据另在交付中注明。
- `--candidate` 核对 S1 固定服务、工具、SQL 清单、20 个 C01 实包及按需页面清单。运行仍须完整检查实际装配、SQL 和静态文件。可传 `--previous-program` 对比旧版 program.sha256。整体不同只定位差异，AI 沿调用链核累计变化，分别判断程序、制品和结果能否采信。
- 需要事后核对时，在原 `verify.py run` 命令末加 `--record-exit`。外层等同一子进程退出后仅在本地 BEGIN 目录（上例 BATCH）追加 exit.json，绑定批次、真实退出码和摘要 SHA-256。默认不加此参数。已有可信调用方可用 `--exit-record` 提供同结构 JSON。历史摘要缺用途或退出事实时查原交付记录，不回填模拟值。恢复会更新摘要，原退出记录不能证明恢复后的状态。
- 按用例及批次号定位。重复引用提示后只计一次，同批不同摘要或退出冲突时整批不采信。不同批次同一用例保留各次结果，有明确时间才列顺序。历史 S06 只核双 JDK 的 server 和 missing-user 步骤、两张原表的来源及退出值，按 `17:missing-user` 等选取。负例必须回到原依据核实拒绝原因，不用退出码推导。其他批次即使步骤同名也不能直接关联。
- 退出 0 表示所查字段未见差异，1 表示有差异或待核项，2 表示输入无效或核对未完成。结果不证明业务通过或许可复用。另核样本、版本、环境、实际断言、截图原件和必要人工项。历史失败及演练与业务结果分开。命令输出默认留在终端，必要时保存在受限的 `.local/verify-review/`，不能放入运行批次目录。日常运行不更新 Git。正式专项按工程归档要求单独提交脱敏材料。

### 只读查历史异常与输入变化

以下命令均从本工程根执行，无须启动服务或准备数据库。

```text
python3 -B ops/verification/reconcile.py --wp05-checks docs/evidence/wp05/reliability-stage5-supplement/checks.tsv
python3 -B ops/verification/reconcile.py --baseline docs/evidence/f019-s4/jvm/s06/inputs.sha256 --scope server --scope bootstrap-tool --scope sql
```

- 第一条只接入 [WP05 第五阶段补证原表](evidence/wp05/reliability-stage5-supplement/checks.tsv)。统计全部行，非零退出逐行列出，按原表摘要关联[历史处置](evidence/wp05/reliability-stage5-supplement/verification.md#L73)。原表有历史失败和样式建议，预期退出 1。来源不同不关联处置，结构错误退出 2。
- 第二条用受信的 SHA-256 清单核对稳定副本。每行由摘要、两个空格和工程相对路径组成。多个 `--baseline` 分别核对，同一路径本次只取一次内容摘要。用 `--scope` 指定查新增的目录，按清单并集报告新增或漏列。没有指定目录时只比清单内条目，提示未核新增。常规扫描跳过目录下的构建输出、依赖和缓存，制品按清单逐份核对。
- 对带 `platform-reference-app/` 前缀的工作区清单只核本仓，其他条目计入未核。不要在复制或构建期间比较。个人配置会使工作树与干净副本不同，保留原文件并使用独立副本。此入口只定位差异，候选执行的前后校验仍各自进行。
