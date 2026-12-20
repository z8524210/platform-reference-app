# L3 人工验收反馈与 UX 问题清单

## 体验整改决策与顺序

**2026-12-19 · review-04 本轮人工核验收尾**　[新增待办及截图](evidence/ux-r3/manual-results.md)包括 F020 的 2 项近期整改和 7 项未来待办。F020 剩余场景随整改复验，见[本轮结论](status.md#授权与复核)。

[本轮核验结论](status.md#授权与复核)以岗位实际操作为准。原 14 项中，8 项纳入 review-04，6 项按后续节点安排。核验主要场景不代表正式关闭反馈，也不改变 WP05 验收条件。

| 查哪一批 | 对应问题和结果 | 证据 |
| --- | --- | --- |
| review-04 原 8 项 | F019、F021、F023～F027 主要场景符合预期。F020 尚有范围切换和按钮状态待复验 | [逐项操作](evidence/ux-r3/manual.md)和[整改前后对照](evidence/ux-r3/coverage.md) |
| F020 近期整改 | 一次编辑中分别记住两套名单，有修改时可恢复原授权。负责人认可方案，待实施授权。切回丢失勾选的瞬间待补图 | [两项决定及现有截图](evidence/ux-r3/manual-results.md) |
| review-04 后续建议 | 停止申请的对象与影响、可见总数及跳页、授予说明、被授权人辨认、账户 ID 报错位置、查询时清除旧成功提示、IT 转办说明 | [7 项原反馈及截图](evidence/ux-r3/manual-results.md#未来待办) |
| 其余 6 项 | F011-B 在 WP05 正式验收后考虑，F022、UX07 和 UX10/15 延伸随 T07，UX17 在 T08 前决策，F004 在整体成型后复核 | [F011-B 已决范围](ux-r2-directory-order.md#现行决策)和[阶段依赖](roadmap.md#跨阶段体验待办) |

F019 已处理无效翻页。F019-01 按负责人决定保留开放。[F019-A](evidence/wp05-f019-a/README.md)增加当前页、条数、末页、首页和有效位置回访。单次完整首页才可显示确数。B 的多页总数、总页数和指定页直达仍未交付，C 的日期及动作查询仅做规划。F026 的回执复查与新增停止确认文案也应分开复核。

**ROLE-02 · 辨认被授权人。** [原反馈](evidence/ux-r3/manual-results.md#未来待办)保留。增量页在八类动作中就近列出适用对象、完整 ID 与登记时间，员工取当前可读目录，角色和权限沿用 F025。仅有账户 ID 时仍能按号查证。新旧图与异常恢复见[工程对照](evidence/role02/README.md)，待人工体验。此项未改变 F026 停止确认或 F020 范围编辑。

### 授权办理历史信息

**F025 · 历史展示选 C，留存范围选 A。** 首次登记时，服务端只新增保存当次涉及的角色名称、角色编码、权限名称、权限编码。保留原有 ID，沿用原流水的留存期限及本人按当前权限查阅的规则，不增加用户名、昵称等人员资料。重复登记或后续改名不覆盖原值。旧记录缺少可靠来源时标明「历史名称未留存」，不得用现名代填。

2026-12-18 决策时，[WP05R 最小回执](evidence/wp05/reliability-stage1/operations.md)和流水存储尚未包含这四项展示信息。2026-12-19 的 review-04 在登记行留存适用的名称与编码，由[本人记录列表](administration.md#授权办理与查证)单独展示，原最小回执保持兼容。见[新装与存量升级](../sql/upgrade/UXR3.md)及[操作对照](evidence/ux-r3/coverage.md)。若纳入正式候选，按实际变更补充验证。

## 人工验收反馈

按复验版本定位，上一批的建议与观察保留在对应记录中。

| 批次 | 问题来源 | 处理与复验 |
| --- | --- | --- |
| 首次产品评估 | [UX01～UX18 与专项 D01～D10](archive/delivery-history.md#产品专项评估候选索引) | [评估报告](evidence/product-review-20261214.md)、[后续处理](status.md#产品专项评估候选索引) |
| review-02 | [F001～F003 与原问题复核](archive/feedback-history.md#人工验收反馈) | [16 项记录](#本轮整改记录)、[操作单](evidence/ux-review/manual.md) |
| review-03 | [F004～F018 原反馈](ux-feedback-review-02.md) | [四批整改对照](evidence/ux-r2/coverage.md)、[22 项本地记录及缺口](evidence/ux-r2/manual-results.md) |
| review-04 | [F019～F023](evidence/ux-r2/manual-results.md#本轮待办)与 [F024～F027](#wp05-岗位核验追加待办) | [工程报告](evidence/ux-r3/README.md)、[本轮新增反馈](evidence/ux-r3/manual-results.md) |

## WP05 岗位核验追加待办

2026-12-18 负责人确认 05-1～05-18 通过。查[逐项观察和 F024～F027 原文](archive/feedback-history.md#wp05-岗位核验追加待办)。四项当时仅登记，后续纳入 review-04。WP05 的正式验收与关闭仍待独立决定。

## 本轮整改记录

[review-02 逐项处理及相邻建议](archive/feedback-history.md#本轮整改记录)和[工程复验](evidence/ux-review/README.md)保留当时结果。F003 当时采用的可见提示由 F005 取代，查询仍需主动提交。

## 后续建设边界

[岗位交接、综合权限及应急恢复](roadmap.md#跨阶段体验待办)按各自阶段处理。当前管理操作以[办理与值守说明](administration.md#办理结果与值守)为准。保留原经办人核对、现权限制与 F025 的历史留存边界。
