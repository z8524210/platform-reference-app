# L3-VERIFY-02 脚本治理与推荐验证

2026-12-21，承接 L3-VERIFY-01。基线为 L3 `dev@174bc8bb76d8` 加开工时工作树差异，含原 P0 对账工具和集中收口。按 Engineering Assets 1.2.0 EV01–04 初判、终判均为 V2。P0 更新[入口选择](../../warehouse-verification.md#入口用途和调用线索)，P1 仅修改 [recommend.py](../../../ops/recommend.py) 及[对应测试](../../../ops/test_recommend.py)。[负责人状态](../../status.md#l3-verify-02-脚本治理)独立记录。

## 同一批输入的变化

用 Git 已跟踪和未忽略新增的 144 个 Python、MJS 工程路径，分别送入修改前后的 `discover`，各用对应版测试正文。此项检验定位能力，不能推算日常命中率或节省的时间。

- 原有 68 项统一提示待定位或补测。现有 51 项已找到引用、仍需核实覆盖，10 项待定位或补测，6 项限历史版本，3 项需原批驱动。合计待核 70 项。多出的两项是 `f019_s4_web_cost.py` 及同名浏览器脚本，原来只靠文件名命中通用查询规则。全部原待核项继续保留。
- 22 个路径新增 32 条引用线索，包含开户、动态浏览器与封存副本。原两条指向推荐器自测的前端样本分列，不再当作业务测试。10 个选跑编号的并集不变。未把新增引用计作新增覆盖。
- 路径提示与现存清单逐项对照。程序 97、浏览器页面 41、S06 开户 3，交集内路径及摘要相符。余下是推荐器、自测和 T02 原件。程序仍为 [98 项](program.sha256)，含一个 Java 夹具，清单摘要前缀 `ca4d3b0c9263`。未重算封存基线。

## 定向实测

在 L3 工程根目录使用 Python 3.12.6。

| 入口 | 观察 |
|---|---|
| `python3 -B ops/test_recommend.py` | 18 项通过。新增测试先在旧实现复现 5 项失败。补查时发现原批脚本的关联可能抵消待核、开户 Java 夹具缺 Python 引用，扩展反例并修正。直接用模块路径运行 unittest 时未带 ops 导入目录而加载失败，改用左列原入口。 |
| `python3 -B ops/recommend.py --all-callers web/tests/wp05-browser-base.mjs` | 展开 22 个常规及 2 个原批引用。自测样本独列。加 `--after` 时仍待核覆盖，退出 1。 |
| `python3 -B ops/recommend.py web/tests/wp05-compat.mjs` | 日常可见可靠性入口，另提示历史引用。加 `--all-callers` 能查到原版入口。 |
| `python3 -B ops/recommend.py --after bootstrap-tool/tests/terminal.py` | 两个 Python 测试和实库编排均能定位。用标准库 TestLoader 按推荐目录发现 11 项，限 test_runtime.py 时 3 项。只核发现，不执行开户。 |
| `python3 -B ops/recommend.py --after ops/recommend.py ops/test_recommend.py` | 退出 0，定位工具自测。另用 `--after --need WH-02` 不给摘要，原对账明确待核并退出 1。 |

本轮只涉及只读推荐输出与指南。未改生产、业务测试或候选预检和执行代码，不重跑双 JDK、实库、页面及 WP05 验收。未验证原批环境可恢复，未启动 P2。
