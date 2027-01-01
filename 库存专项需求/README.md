# 库存台账专项 · L3-T06

[打开 HTML 联动原型](库存台账联动原型/库存台账交互原型.html) · [查看 PRD](PRD-库存台账.md) · [查看总体设计](技术设计/inventory-design.md) · [查看最新评审决定](技术设计/inventory-detail.md#已确认的业务规则) · [当前状态](../docs/status.md#库存建设安排)

**2027-01-01 · 第 5 步总体与详细设计已统一修订，待负责人集中评审。** 先读[三项评审决定](技术设计/inventory-detail.md#负责人集中评审)与[出库时的人员核验](技术设计/inventory-integration.md#正式提交的目标核验)，按[第四步试走](../docs/evidence/inventory-baseline/README.md#第-4-步业务和交互修订稿)对照[十二组推演](技术设计/inventory-review.md)。沿用[标准版原则](../docs/architecture.md#标准参考应用建设原则)及[第三步交付边界](../docs/status.md#plat-auth-01)。

> 建议先试「办理 L-001」选人，再切陈明「查单 L-090」核对[已交整笔漏记](PRD-库存台账.md#已交整笔漏记)。原型按第四步送审时点保留。上述补记的权限和凭据要求已在[决定 G](技术设计/inventory-detail.md#已确认的业务规则)确认。旧截图只对应原批次。库存沿用业务枚举，WP04 保持取消。

## 需求与原型

| 要看什么 | 入口 |
| --- | --- |
| 企业现场怎么做、哪些假设还要核实 | [业务梳理 v0.6](库存专项需求业务梳理-v0.6.md) · [待核实假设](PRD-库存台账.md#待核实的假设) |
| 首版做哪些事、哪些留到以后 | [库存台账 PRD v0.2](PRD-库存台账.md) · [首版交付边界](PRD-库存台账.md#首版交付边界) |
| 按岗位逐步评审 | [文字评审稿](库存台账交互评审/库存台账交互原型-评审稿.md) · [网页评审稿](库存台账交互评审/库存台账交互原型-评审稿.html) |
| 切换岗位，用模拟数据试走同一笔业务 | [HTML 联动原型](库存台账联动原型/库存台账交互原型.html) |

## 技术设计

总体设计保留 2026-12-28 收口事实。以下八份为同一轮评审稿，原技术候选已由本轮方案更新。详细设计正式定稿、工程实施和正式验收分别另批。

| 要看什么 | 入口 |
| --- | --- |
| 详设评审稿及决定 | [主稿及已确认规则](技术设计/inventory-detail.md) · [设计推演与反查](技术设计/inventory-review.md#详细设计反向复核) |
| 实施时要核对的候选细节 | [数据与并发](技术设计/inventory-data.md) · [办理接口](技术设计/inventory-actions.md) · [权限、接入与交付](技术设计/inventory-integration.md) |
| 总体架构、业务对象和数据模型 | [总体技术设计与依赖评估](技术设计/inventory-design.md) |
| 总体设计中的接口编号与办理原则 | [办理、事务与查询设计](技术设计/inventory-operations.md) |
| 平台能力、风险、调整原因与负责人决策 | [依赖评估](技术设计/inventory-dependencies.md) · [调整原因与批复快照](技术设计/inventory-dependencies.md#调整原因与批复快照) |
| 逐笔核对数量、交接和异常恢复 | [岗位推演与反向复核](技术设计/inventory-review.md) |

## 基线与关联资料

- [定稿基线和文件摘要](../docs/evidence/inventory-baseline/README.md) · [需求与原型修订记录](../docs/evidence/inventory-revision/README.md) · [查询与列表修订记录](../docs/evidence/inventory-query/README.md)
- [库存建设顺序](../docs/roadmap.md#库存建设顺序) · [技术复核结果](技术设计/inventory-detail.md#技术复核清单)
