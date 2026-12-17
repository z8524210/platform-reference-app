# 确认指纹与固定样本

[第一阶段](README.md) · E1、S03、S04、R04、R11。冻结规范与合成向量。现行 [GrantService](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantService.java#L238) 用 grant-account-v3，规则遍历涉及 Set.copyOf，摘要使用对象字符串和 Java 字符长度。[现有页面](../../../../web/src/api/administration.ts#L90) 要求 NONE 严格为 null，其余为 64 位小写十六进制。[现有确认](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantConfirmation.java#L35)逐字比对答案及指纹。

**版本决策**　修正版计算改用 `grant-account-v4`。版本放入受保护输入及新协议元数据，不加在 64 位指纹前。NONE 无摘要，绝不发空串、零摘要或把前序当确认值。旧读路径保持原形状和业务意义。旧写由协议门禁拒绝。同版新写夹带旧预览或当前事实冲突返回 409，结束原项后重新核对，禁止自动改签、双版本尝试和重用答案。历史确认原值不动。未改变仓库范围自身的指纹算法。

## 一、规范输入

全程逐字节拼接，标记为 ASCII。缺省分支 x，显式 null 为 n，布尔为 b0 或 b1。整数 i、字符串 s 后接无前导零的十进制字节数、一个 ASCII 冒号、原始内容。整数内容为非负十进制 ASCII，无正号、无前导零，零为 0。字符串严格 UTF-8，不转义、不补 BOM、不做大小写、空白或规范化改写，非法代理项拒绝。空串为 `s0:`。序列以 `[` 起、`]` 止，元素依次直接写，无额外分隔，空序列为 `[]`。字段内括号不参与分界。摘要 SHA-256 小写十六进制，不含换行。可按角色和主体流式写入，禁止为了总指纹再做一次全员读取。

[固定向量](vectors.tsv) 的 canonicalInput 用 JSON 数组仅作无损展示，唯一特殊对象 `{"absent":true}` 表示 x。大整数按精确 Long 读取，不进入浮点数。bytesHex 是规范输入预期字节。行名用于对照，不入摘要。kind 为 codec 仅验编码，role 为独立角色摘要，其余为确认类型。NONE 行展示事实便于比较，预期指纹为 null。

| 顺序 | 名称 | 类型与生成规则 |
| --- | --- | --- |
| 1～3 | version、actor、target | 固定字符串、正 Long、[原动作名,subjectId,roleId,permissionId]。目标三维缺项均为 null |
| 4 | definition | 有目标定义取 [code,enabled]，否则 null。定义 ID 已在 target |
| 5 | roles | 受影响角色按 ID 数值升序，每项 [id,code,name,enabled,definitions]。定义按权限 ID 数值升序，每项 [id,code,enabled,rule]。角色、定义启停均保留 |
| 6 | rules | 按本次涉及编码升序取 [code,configuredDelegable,additionalSensitive]，绑定和目录启停按目标编码，个人授予或角色恢复按配置编码全集。保留[策略原标志和强制规则](../../../../server/src/main/java/com/platform/reference/iam/authorization/PermissionPolicies.java#L67) |
| 7 | people | 主体 ID 数值升序，每人 [id,相关角色 ID 列表,status,eligibilityVersion,revision,added,before,after]。角色 ID 数值升序，个人授予沿用单目标语义填 []。状态用枚举名。revision 为 [readMode,writeMode,version]。缺主记录且无明细用 [NONE,NONE,0]，仍须校验明细，停用者不略过 |
| 8 | memberHashes | 对需按角色扫描的每个角色，取 [字符串 role-members-v4,roleId,按数值升序的不同主体 ID 列表] 的摘要，再按角色 ID 升序写入 [roleId,摘要字符串]。空角色也有独立输入。无扫描或单人授予为 []。适用的锁内匹配用同一角色编码规则 |
| 9～13 | label、kind、sensitive、descriptions、disclose | 原文、枚举名、有序敏感编码、同序逐项说明、仓库披露布尔值。保留停用标识与对象标签 |
| 14～16 | accountImpact、accounts、effective | [方向名,verified,codes,protectionMayDecrease,subjectId,roleId,permissionId]，再接两个非负 Long。codes 沿用[账户固定业务顺序](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantService.java#L94)，未核实时为空。人数分别按关联主体和新增有效主体去重 |

其余编码集合与规则均按编码的 Java String.compareTo 自然序，区分大小写，不依赖地区或数据库排序。多来源按 (角色,主体) 保留归属，人数按主体去重。重复行和失联配置视为故障。角色、成员和增量均按完整事实重新排序，不按分批完成顺序。按 P3 各角色有序页合并，逐人向总摘要写 people，同时向每个所属角色独立追加 ID。所有页核准后先结束 people，再按角色顺序写入已完成的 memberHashes。内存只留有界批、角色归并游标与各角色摘要状态，超预算中止，禁止落盘人员或漏算。

**增量和披露**　遵循[原 include 分支](../../../../server/src/main/java/com/platform/reference/iam/authorization/GrantService.java#L451)。正常且需仓库计算或候选生效编码非空时，added 是候选减已有的编码集合，恢复角色在记录该增量后再按敏感交集计 effective。未进入此分支为 x，进入但无新增为 []。仅允许仓库计算时记录 before 和 after，否则各为 x。未核实影响不能转成无影响。任一人的仓库主从记录、标记、数量、模式或版本有误即中止必要计算。

## 二、验收对照

| 向量 | 按旧业务逻辑预期 | 最小区分 |
| --- | --- | --- |
| types | 编码专用 | x、n、空串、空集合、布尔、零、大 ID、中文、冒号、方括号与补充字符 |
| D | 普通绑定，0/0，NONE | 不进入扫描，无确认指纹仍须前序 |
| empty | 资料权空角色，0/0，NOTICE | 空角色有摘要，不能当成跳过角色 |
| two、swap | 各 2/1，TEXT | 换一人保持数量不变，角色摘要和总指纹都须变化 |
| revision | 2/1，TEXT | 仅停用成员资格版本从 2 到 3，角色摘要不变，总指纹变化 |
| one | 单人授予，1/1，CHECK | 配置 D 与 R，规则和增量重排，只有 R 附加敏感 |
| merge | 恢复业务写，3/3，CHECK | 两个角色各两人，一人重叠，保留两个角色摘要，不能报四人 |

以上为按源码构造的合成事实，非真实客户数据。第一阶段只核对编码、预期字节和摘要。第三阶段分别以旧版事实及新实现对照确认类型、成员归属、增量、人数和披露，另验仓库可披露、剩余来源、每一类空值和非空前后集合、无新增恢复、全局系统角色例外。按批长 1、2、99、100 和换序输入，JDK 17/21 各跨进程重启比较 v4 字节、每角色与总摘要。v3 只比较可比业务事实和旧摘要拒绝，不要求异版本摘要相同。对用户的确认指纹可跨进程复算，新登记仍须重新签发有效前序。

## 三、操作参数和前序

[操作协议](operations.md)复用上述字段编码，独立用途标记。资源规范元组 [scopeId,family,key1,key2]。签发前序保护 [grant-pre-v1,域与资源元组,actor,action,期望方向,确认类型,指纹版本,适用指纹或 null,最近终态标识或显式初值,签发时刻,截止,随机数]。登记参数摘要绑定 [grant-register-v1,协议,actor,资源元组,动作,期望方向,确认类型,指纹版本,适用指纹或 null,原前序凭据]。执行校验保护 [grant-execute-v1,操作号,登记参数摘要,服务端当前登录会话标识]。处置绑定独立用途、处置人、资源、当前操作与状态或空闲前序、有效期。时间用服务器毫秒整数，枚举用固定名称，二进制标识按固定长度小写十六进制字符串。所有校验基于可信上下文重新核对，不把客户端给出的散列当授权。
