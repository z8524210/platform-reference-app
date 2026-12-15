# WP02 全工程关键日志、异常处理及精确错误提示执行与验证报告

**2026-12-15 · 上海时间 · 待负责人及 GPT 成果复核**

按 V1.1、20 章实施任务书及最后补充完成 WP02-A/B/C。初判、终判均为 **V3**。公共异常契约、八项 L2、独立接入、实际应用和工具相互影响。T01–T20 适用检查完成，未发现尚阻塞本轮技术复核的问题。**有意改变了部分默认 HTTP 状态**，客户升级前应核对状态分支、同名方法冲突和覆盖策略。候选规范尚未生效。本次不裁定负责人接受、阶段退出或发布。

## 基线与交付范围

沿用[原专项评估](../../../../WP02-PRE-全工程日志、异常处理及精确错误提示专项评估报告.md)的编号。同一原因在契约、源头、应用和真实验证中相互印证。

| 简写 | 仓库及起点（开工均无已有差异） | 成果 |
| --- | --- | --- |
| P | [platform-parent](../../../../platform-parent/) · prod-L2-20261202 · `32b1b76ecd85679bbc5bf4bb57620e93763c8e5c` | A 交付 L0 契约、L1 默认出口与技术日志、L2 源头诊断及输入消息、测试、独立客户夹具与指南。C 含交付脚本和排查指引 |
| R | [platform-reference-app](../../../) · dev · `9140f234d86366237a09085a0e0f77389ee185cb` | B 交付实际平台消费、应用归因、操作反馈与回归。C 含首次开户、打包及验证入口 |
| X | [platform-sql-exporter](../../../../platform-sql-exporter/) · main · `ed87041564ac77ed586ac539fcb03f48ad52c0b5` | C 交付参数、子进程故障、发布阶段与清理提示及验证 |
| 工作区 | `zip_all_projects.command`、[Engineering Assets 隔离候选](../../../../WP02-交付/engineering-assets-candidate/README.md) | C 交付打包结果辨识及 1.1.0 / wp02-candidate-1。有效共享版本及链接未切换 |

[变更路径和内容摘要](changes.sha256)按工作区相对路径列出 P 157、R 64、X 6、工作区脚本 1、候选增量 8 份输入，报告和自身证据另列。已核对变更接口、关键方法及兼容、事务、诊断和 CLI 注释与实现。未改 SQL、业务授权、事务传播、版本、开户成功协议或共享生效源。未使用负责人实践库和生产环境，未执行 Git 暂存、提交、推送、发布、正式关闭或下一任务。原 PRE、V1.1 和 WP01 结论保留。本轮 WP01 仅防回归。

## 决策落实及兼容边界

| 决策 | 交付及需要注意的变化 |
| --- | --- |
| WD01 | `CoreException.withPublicMessage(ErrorCode,String)`、`publicMessage()` 分离默认消息和可信公开消息。原构造含 `(code,null)`、cause 和 `getMessage()` 不变。仅 INVALID_ARGUMENT、CONFLICT 的可信规则可覆盖，限制为单行、有效 Unicode、最多 512 码点。拒绝、隐藏资源、客户扩展或系统错误保持默认 |
| WD02 | `ApiResult.fromException(CoreException,String)` 保留 code、message、data、traceId，失败 data 为 null。子类同名方法不能偷换文案，成功码冒充失败、错误访问器异常按内部错误处理 |
| WD03 | 纯 Java `ErrorCategory` 八项、`ErrorCode.category()` 默认 UNSPECIFIED。D05 的 [107 行契约](../../../../platform-parent/tools/compatibility/wp02/mapping.tsv)与 V1.1 逐项一致，详见下文 |
| WD04 | L0 `SafeExceptionDetails.format(Throwable)` 仅格式化类型与位置，限制 16 KiB UTF-8、8 层原因及每层前 100 帧，保留底层位置。L1 `SafeExceptionLog` 和业务调用处检查级别并保护日志异常。无原始异常消息或 SQL 透传 |
| WD05 | K-ADD01 交付正常业务关键事件，K-ADD02 交付技术与配置生效事件。D02 八能力源头定位、D03 内部区分规则拒绝和技术故障、D04 File 待处理编号及清理阶段见日志清单。原审计可直接核对的事实不再复制 |
| WD06 | D01 应用自有异常按入口和失败阶段归因，商品读取故障可定位到本服务。U01–U06 覆盖真实回执、阶段、编号、字段和停访，详见[办理结果](#办理结果) |
| WD07 | `ApiExceptionHandler` 区分输入绑定、参数校验与返回值校验，保留 Allow、媒体协商等原生语义。响应提交后只诊断。`ApiErrorController`、默认 Bearer 链和 R 自有安全链各守原协议 |
| WD08 | [客户日志指南](../../../../platform-parent/docs/guides/l1/log.md)给出最小配置、请求编号和安全调试。D06 [Auth 指南](../../../../platform-parent/docs/guides/l2/auth.md)区分冷却、重放撤销及排查边界。无需强制文件输出或采集平台 |
| WD09 | 首次开户隔离机器输出，工具提供固定阶段提示。X01 参数与子进程输出收敛，X02 区分发布前失败、产物已生成但清理或回执失败。见 T17、T18 |
| WD10 | 双 JDK、开工前旧客户字节码、独立客户、客户 Advice/Bean 和实际包内制品逐批核对。见[公共契约](../../../../platform-parent/docs/architecture/public-contracts.md#错误码与-http-响应)及 T02、T19 |

**默认 Web 行为**　107 项按 400 / 401 / 403 / 404 / 409 / 500 / 503 分布为 25 / 1 / 18 / 12 / 25 / 6 / 20。原 101 个 L2 码中 77 项从默认 400 改为其他状态，其中 25 项归入 5xx。业务码和批准的默认文案保留。`AUDIT_TRANSACTION_ACTIVE`、`FILE_TRANSACTION_ACTIVE` 仍为 INTERNAL_ERROR，禁止追加内部细节。旧自定义码无分类时回退 400。`AUTH_LOGIN_REJECTED`、`AUTH_SESSION_REJECTED` 默认仍为 400，认证入口按协议处理 401 和 challenge。普通业务 401 不伪造 Bearer 挑战。默认 401/403/404 使用 no-store。R 继续有自己的登录、权限、资源隐藏和 `REFERENCE_STORAGE_FAILURE` 出口。

**依赖**　平台 0.2.0-SNAPSHOT，R 0.1.0-SNAPSHOT。L0 无 Spring、HTTP、日志绑定。Log Starter 显式依赖 core-exception。Log、Web、Security、MyBatis、Redis 及除原有 File 外的七个 L2 Starter、R server 显式声明受管 slf4j-api，未增加生产日志实现或 Maven 模块。独立客户不被强制引入 Web 或 Log Starter。仅测试使用的日志后端不向客户传播。L2 结构检查限本能力存储层使用对应内部日志工具，实体层不额外依赖诊断工具。

**兼容实测**　首次变更前用原始 [6 份输入摘要](original-contract.sha256) 编译旧契约、[旧客户](../../../../platform-parent/tools/compatibility/wp02/LegacyClient.java)和[3 份字节码](legacy.sha256)。升级运行前后字节码一致。运行类路径只用 final21 的 28 个平台 JAR 和必需外部 API，未夹入旧平台。分目录重编旧源码再运行。两条正例均成功。已有同签名异返回类型、多个接口默认方法冲突的两个源码负例按预期编译失败，客户需调整或显式覆盖。同名兼容返回类型也需复查行为。保留 serialVersionUID=1L，**不承诺跨版本 Java 异常对象序列化兼容**，JSON 契约单独验证。

## 关键日志清单

表中 INFO 表示受控事实，DEBUG 用于选定技术配置，WARN 用于风险或未完成阶段，ERROR 用于故障。各行只说明该位置能证明的事实。正常查询、逐条权限详情、密钥、凭据、请求内容及原始 SQL 不作为排查材料。

| 模块与入口 | 事件、级别及能确认的事实 | 处理及证据 |
| --- | --- | --- |
| P Log `FrameworkLogAutoConfiguration.platformRequestTraceFilter`、`RequestTraceFilter` | DEBUG 注册顺序和 REQUEST/ASYNC/ERROR 范围。沿用请求上下文及 MDC 恢复 | 新增配置摘要，保留请求关联。T13 |
| P MyBatis `MybatisInterceptorValidator.validate`、`TenantIsolationInstaller.validate` | INFO 防全表、分页上限及租户隔离检查结果。检查失败仍阻断 | 新增。T06、T13 |
| P Redis `FrameworkRedisAutoConfiguration.platformRedissonCodec` | DEBUG 编解码定制完成，不代表远端连通 | 新增。T06，连通由独立中间件专项另证 |
| P Security `platformSecurityFilterChain`、`SecurityErrors.bearerFailure` | INFO 默认无状态链和公开路径数量，ERROR 认证依赖异常。确认的传输依赖故障收敛 503，认证拒绝保持原挑战 | 调整。T04、T10 |
| P Web `handleCoreRequest / diagnose / handleExceptionInternal`、`ApiErrorController.error` | ERROR 源头已有信息时保留出口摘要，未知失败安全定位，已提交响应不重写 | 调整。T05、T07、T08 |
| R `AuthWebConfiguration.browserSecurity`、`AuthController`、`AdministrationWebAdvice.storageFailure / failure` | INFO 应用自有链配置，ERROR 应用故障入口和安全位置。登录拒绝沿用一致提示 | 新增及调整。T10、T13 |
| R `ProductService / WarehouseService` 创建、编辑及状态变更，`WarehouseScopeService.save`、`PermissionPolicies.change`、`GrantConfirmation` | INFO `BusinessEvents.afterCommit` 仅在提交后报告。策略未变化不记成功。确认事件只证明相应确认事实。确认不符或版本失效另记阶段 | 新增。T09、T15、T16，PermissionPolicyEventsTest |
| R `UserAdministrationService`、`OrganizationService` | INFO 创建账户步骤返回、资料已变、组织停用受仓库限制。未宣称角色已分配 | 新增。T14–T16 |
| R `BootstrapCommand`、`ChildProcess.run`、`BootstrapJob.reportStage` | 固定受控阶段诊断与标准输出隔离。保留 Outcome 裁决，禁止将阶段日志当回执 | 调整。T17 |
| X `export_sql.py / artifacts.py / module_plan.py`、P/R/工作区打包入口 | 命令行固定错误及阶段，成功以产物、摘要及退出语义核对 | 调整。T18 |

### 八项 L2 事件与源头

新增业务及技术摘要，未变项在表中注明。各能力结构检查 INFO，模式装配按实现为 DEBUG 或 INFO，受控技术故障为 ERROR，特定保护和恢复阶段见表。下列两行摘自 `check-user-final/C02-process.log`，只隐去时间、进程、线程及内部编号。

```text
INFO MybatisInterceptorValidator  MyBatis 拦截链校验通过 blockAttack=true pagination=true maxSize=100
INFO UserLogTools  module=user operation=创建账户 变更已提交 result=committed userId=<内部编号>
```

本轮源码定位，根目录为 P 的 `platform-capability/capability-<能力>/capability-<能力>-starter/src/main/java/com/platform/capability/<能力>/internal/`，文件名在各自能力内定位。日志由各模块的 `*LogTools` 和 File 的上传、维护服务按条件输出。此表说明事实与阶段，真实取证以对应验证记录为准。

| 能力 | 正常事件与提交语义 | 初始化、保护与故障诊断示例 |
| --- | --- | --- |
| User | `DefaultUserManagementServiceImpl:91,173,200,223` 首户/创建、停用恢复、自改/重置，`UserLogTools:52–69` 确认提交后 INFO | `UserRuntimeConfiguration:105` 结构、同源事务与映射，`UserCredentialStore:53` 凭据日志保护，`UserPasswords:80,133–148` 策略与凭据，`UserStore:120–123` 并发、存储 |
| Tenant | `TenantStore:121,176,193,217` 创建启停、成员加入移除，`TenantLogTools:52–69` 确认提交后 INFO | `TenantRuntimeConfiguration:88` 库与事务，`TenantAccess:65,79` 授权，`DefaultTenantMembershipManagementServiceImpl:91–95` 目录，`TenantStore:332–350` 存储 |
| Permission | `DefaultPermissionManagementServiceImpl:264,299` 有变更的绑定解绑、授予/资格更新与撤销，`PermissionLogTools:61–78` 确认提交后 INFO。角色维护沿用已有审计 | `PermissionRuntimeConfiguration:87` 库与事务，`PermissionAccess:161–186` 资格，`PermissionStore:141,376–383` 提交前复核未过 WARN、存储故障 |
| Auth | `DefaultAuthAuthenticationServiceImpl:70–120,174,207` 登录及阈值复用已有表，重放先独立提交会话撤销和标志再 WARN 并拒绝，退出/切租户和 `DefaultAuthSessionServiceImpl:77` 撤销在独立事务完成后 INFO | `AuthRuntimeConfiguration:44,67` 模式、签名与库，`AuthStore:72,109,119,227` 事务及结构，`AccessTokens:78–81,174` 签名密钥，`SessionEligibility:53–112` 资格 |
| Organization | `OrganizationOperations:317–318` 组织、岗位、任职变更在审计后登记，`OrganizationLogTools:46–58` 独立事务 afterCommit 输出 INFO | `OrganizationRuntimeConfiguration:115` 模式 DEBUG，`OrganizationSchemaValidator:116–118` 结构，`OrganizationOperations:78` 授权，`OrganizationStore:140,167,337,347` 锁、行数与持久化 |
| Settings | `DefaultParameterManagementServiceImpl:51,72,91` 参数创建更新及状态，`DefaultDictionaryManagementServiceImpl:48,102,199,212` 字典及选项，`SettingsLogTools:47` INFO 仅声明写入完成、待提交 | `SettingsRuntimeConfiguration:124` 模式 DEBUG，`SettingsSchemaValidator:80–82` 结构，`DefaultParameterManagementServiceImpl:149` 校验，`ParameterStore:70,112,123` 和 `DictionaryStore:143–185` 写入回执及存储 |
| File | `DefaultFileManagementServiceImpl:67,123,157,172` 待上传提交、发布事务完成、绑定/逻辑删除待提交，`DefaultFileMaintenanceServiceImpl:89,103–106` 批次分项计数与未完成告警 | `UploadValidation:59–65,114–128,209–222` 限额、暂存和清理，`FileSchemaValidator:46–48` 结构，`DefaultFileManagementServiceImpl:78–93,126` 写入、清理与状态未知，`NioFileStorage:89–343` 对象操作 |
| Audit | 成功追加保留受控业务审计，不逐条复印，也不记录正常查询或详情。异常阻断见 `DefaultAuditRecorderServiceImpl:47,61,89–95` 非成功事件的事务限制、写入和请求编号 | `AuditRuntimeConfiguration:57` 模式 DEBUG，`AuditSchemaValidator:33–35` 结构，`AuditStore:69,114,123` 回执、存储与敏感 Mapper 保护，`AuditDetails:46,85–92` 编解码，`AuditAccess:50,70,81` 资格与授权 |

User、Tenant、Permission 通过 afterCompletion 核对 STATUS_COMMITTED，回滚、状态未知或观察到保存点回滚时抑制成功记录。日志缺失不能用于断定回滚。可按 `module=user operation=创建账户 变更已提交 result=committed userId=<内部编号>` 或 `配置写入完成，待事务提交 operation=parameter.update id=<内部编号> version=<版本> enabled=true` 识别不同事实层级（格式示例）。

### 精确规则与收敛

User 区分用户名、资料字段与可公开密码规则。Auth 对格式及会话参数给出明确条件，登录拒绝、账号状态和节流统一收敛。Tenant 区分主体输入与不可见成员。Permission 区分角色、权限编码及名称说明。Organization 使用结构、版本、任职和范围事实。Settings 区分参数值、字典、配置来源。File 区分名称、类型、实际大小和存储阶段。Audit 区分格式与编码后大小。保留既有精确码、可替换策略及原有合法输入。客户 SPI、无权资源、内部前置条件和依赖故障不采用动态公开覆盖。内部通过阶段、位置及安全分类定位。

## 办理结果

[应用说明](../../architecture.md#wp02-错误提示与办理结果)与 [回执校验](../../../web/src/api/receipts.ts)、[安全反馈](../../../web/src/api/feedback.ts)、[输入规则](../../../web/src/api/input.ts)配套。U01 关系布尔值按动作解释，U02 区分前置、已发送、可信回执和后续读取，U03 保留获准的创建结果，U04 仅采纳匹配目标与动作的公开消息，U05 区分字段、空态和读取失败，U06 保持停访及身份保护。

| 动作 | 本次核对的成功条件和语义 |
| --- | --- |
| A01 登录、A02 续期、A03 退出 | 登录取得有效令牌再查身份。续期核对轮换及会话归属。退出以约定 204 确认，未确认时不承诺全部注销 |
| A04 本人改密 | 204，清除凭据，重新登录。未知不盲试 |
| A05 用户创建、A06 编辑资料 | AccountView。创建核对 ID 和规范化用户名，初始未授角色。编辑核对目标 ID。后续授权、刷新分别判断 |
| A07 账户启停、A08 重置密码 | 各需约定的 204。没有有效回执时不推断已执行或重新重置 |
| A09 角色创建、A10 编辑、A11 启停 | RoleView。创建核对编码，编辑核对 ID，启停另核对 enabled |
| A12 个人授予、A13 绑定权限 | true 分别表示新增角色关系、新增权限关系。false 为未新增 |
| A14 撤销角色、A15 解绑权限 | true 分别表示实际撤销、实际解除。false 为没有相应变化，保留其他角色可能提供权限的提示 |
| A16 权限启停、A17 策略 | 各需约定的 204，保留影响核对与保护 |
| A18 组织创建、A19 编辑、A20 移动、A21 启停 | Saved 必须有有效 ID 和正版本，更新核对目标。结构、并发和仓库占用仍由服务端裁决 |
| A22 商品创建、A23 编辑、A24 启停 | Saved 校验标识和版本。创建可核对 ID，筛选结果不推翻回执，目标状态不能证明新写入 |
| A25 仓库创建、A26 修改、A27 启停 | Saved 校验标识和版本，保持创建资格、行级范围、回读及版本核对。来源不明的 403 不判未提交 |
| A28 仓库授权 | POST 只预览。PUT 的 true 表示实际改变范围，false 表示未变化。保留双范围、版本、敏感确认及防重复 |

非契约 2xx、错误形状、意外 204、代理错误、超时及发送后无法确定的结果均不作为成功。前置失败能证实目标未发送，可信业务拒绝能证实该次未生效，其他按未知引导核对，不自动重发。授权有效且身份未变方可展示具体回执。A05/A22 真实成功后读取失败均停访且未产生重复写，撤权和换号清理旧结果。未知后的同状态回读不证明原提交。

## 统一验证结果

以下为本轮实际结果。行内的文件名对应下方执行批次，定向用例可在[双 JDK 同名用例清单](reactor-cases.txt)查找。等价分支合并取证，明确区分真实运行、故障副本、组件断言和静态核对。

| 编号 | 结果 | 可复核证据及边界 |
| --- | --- | --- |
| T01 | 通过 | `arch.log` 七组正反例，含间接依赖、反向测试依赖、越层、Boot 和 release。`l2online.log` 完整架构和客户门禁含预期拒绝。核对 POM、纯 Java 及未新增模块 |
| T02 | 通过 | 旧二进制、单独重编和两个冲突负例见上。`LegacyClient`、`ErrorResponseTest`、`PublicErrorContractTest` 验证原构造、默认消息和响应，序列化承诺未扩大 |
| T03 | 通过 | 八能力的规则用例和实库拒绝覆盖边界，含 `AuthFailureContractTest`、`TenantInputToolsTest`、`AuditContentTest`。非法覆盖、未知子类、客户策略故障、异常访问器及成功码误用受控。`ErrorResponseTest` 复核 500 与响应一致 |
| T04 | 通过 | `MappingCheck` 逐码检查 107 项。`WebSecurityContractTest`、`BearerProtocolErrorTest`、认证 HTTP 及 R 自有入口验证 400 回退、401 挑战、缓存限制和客户差异 |
| T05 | 通过 | `WebContractTest` 真实 MVC 分别验证输入 400、返回值及序列化 500，已提交响应保持。405 Allow、媒体类型与绑定用例通过。独立 Tomcat `/customer` 返回客户 409，同时 `/missing` 平台 404、类型错误 400。R1–R10 及客户 Bean 覆盖通过 |
| T06 | 通过 | 见下方正常事件和配置实录。真实创建、成员变更、授权、退出重放、组织移动、配置写入、文件发布，Audit 保留原事实。客户运行可见分页、租户、Bearer、数据库检查及请求注册配置 |
| T07 | 通过 | 八能力实库/依赖故障见下。非 Web 客户可直接定位。R 商品表故障只出现一次源头诊断，未错归权限。`UserLogToolsTest` 等定向注入验证诊断失败不覆盖业务异常 |
| T08 | 通过 | `PublicErrorContractTest`、`DiagnosticBoundaryTest`、`UserLogToolsTest` 覆盖环、深链、控制字符、超长栈底层位置、禁用级别与故障后端。响应、CLI、前端合成秘密负例和实测故障日志均按出口检查 |
| T09 | 通过 | `check-user-final` 24 项含 `committedLogFailureNeverChangesTheDatabaseOutcome`，外层回滚 0/0、无提交记录，提交 1/1、回调一次，注入日志异常仍可读取账户。另有 Tenant、Permission 外层回滚，Auth、Organization 独立提交和 R 空变更抑制 |
| T10 | 通过 | `check-auth21`、`check-iam21z`、`check-t07c`、R HTTP 与浏览器。错密、并发计数、有效期、撤销、刷新重放、依赖故障和挑战，平台默认链与自有链分开验证。跨标签退出和迟到轮换受控 |
| T11 | 通过 | File 本地、客户及 S3，明确失败、写入未知、待处理编号、确认/回读、清理告警和实例中断。保留不可见待处理行，无自动重传或误删。详见 R108–116 |
| T12 | 通过 | `solo-business.log`、审计故障回滚、成功与拒绝记录及最终行数。失败和拒绝在允许边界追加，Audit 自身走技术诊断，未递归产生新业务审计 |
| T13 | 通过 | 真实 HTTP 拒绝早退、正常请求、ERROR 派发及单线程 Tomcat `/async` 保持头体和 MDC，复用后清理。中间件专项 19 个不同编号、2 个线程。R 核对实际审计及 DEBUG 配置，前端缺号/冲突单测，敏感 Mapper DEBUG/TRACE 阻断 |
| T14 | 通过 | 全部现有页面按实际接口核对，前端 48 项覆盖输入、身份、未知和错误上下文，服务端码点及字节负例。浏览器代表场景含目录、登录、用户、角色权限、商品、仓库、空态及停访 |
| T15 | 通过 | 上表 28 项及 `receipts.test.mjs / auth.test.mjs / system.test.mjs`，实际浏览器 `browser04.log`。true/false、意外成功响应、未发送、可信拒绝、代理未知、完成后读取失败、跨账号迟到回执按不同方式验证 |
| T16 | 通过 | `matrix02 / business02 / browser04 / r0302`。双范围、旧回执、只读、版本与确认、撤权及用户变化。并发 200/409 仅一次提交审计，版本 2。A25 代理 403 核对指引只显示一次 |
| T17 | 通过 | 原生及工具、受控子进程、真实 MySQL、伪终端、远端 TLS 和 Linux 恢复，见下方终态。早期失败、关闭故障、输出边界和清理规则分开验证 |
| T18 | 通过 | X 单测 8 项、P 交付单测 19 项，X 两套正式验证及 R 实际 5 份 SQL。三套打包入口检查和发布后回执故障副本，验证独占、敏感输出、摘要、已生成产物保留 |
| T19 | 通过 | 双 JDK 根构建、8 个独立客户、组合客户、R 实际 20 个平台嵌套 JAR 与 SQL 比对。见制品段。非 Web 组合、可选组件及客户覆盖不强制无关依赖 |
| T20 | 通过 | [接入指南](../../../../platform-parent/docs/guides/getting-started.md)、[L2 指南](../../../../platform-parent/docs/guides/l2/README.md)、[开户说明](../../../bootstrap-tool/README.md)、[提取说明](../../../../platform-sql-exporter/README.md)、公共映射、应用说明与隔离规范对照。共享生效版本保持原状 |

### P 侧故障、日志与事务结果抽查（T06–T13）

下表取自本轮 JDK 21 独立客户和集成证据。能力行对应 `check-<小写能力名>21`，Settings 使用 `check-settings21z`。日志名后数字为行号，省略时间、身份、请求编号及对象标识。用例号或最终状态文件用于核对结果，单条运行日志不能证明整条业务链已提交。制品一致性以统一报告的批次核对为准。

| 覆盖 | 真实日志节选或故障位置 | 可核对的结果 |
| --- | --- | --- |
| T06 初始化 | User `C02-process.log:12–14` 账户库、同源事务、映射注册检查通过，`blockAttack=true pagination=true maxSize=100`。Permission `customer-mysql.log:379` 隔离开启，`c05-application.log:28` 默认 Bearer 链 `session=stateless publicPaths=1` | 只代表各自运行场景和组件。Auth `customer-mysql.log:40,44` 全局模式签名自检、认证库及独立事务检查均有记录 |
| T06/07/09 User | `C02-process.log:17–20` 可见 `operation=创建账户 变更已提交 result=committed` 及停用、恢复、重置。`customer-mysql.log:1033–1049` 存储异常定位到 `UserStore.updateSecurity`，另见 4177、4439、4887 策略、生成和比较凭据 | `mysql-cases.tsv` 23 项通过，含 U15/17/19 事务回滚与已提交认证视图、P06/10–12 重置回滚恢复、P19 敏感失败输出检查 |
| T06/07/09 Tenant | `cli-probe.log:17–24` 租户创建、成员加入移除与启停提交。`customer-mysql.log:999–1016,1202` 资格读取存储异常与主体目录故障分别归因 | `mysql-cases.tsv` 23 项通过，T35 客户外层回滚撤销租户及成员写入，T23 读取故障不伪装成缺失，T24/25/30 目录故障未新增成员 |
| T06/07/09 Permission | `c04-non-web-run.log:16,21,27` 绑定、授予或更新资格绑定、撤销提交。`customer-mysql.log:1493–1511,2102` 存储异常定位到 `PermissionStore.audit`，另有“提交前的授权或资格复核未通过” | `customer-cases.tsv` 11 项通过。P06 管理变更与审计一起回滚，P12 写后、外层提交前丧失委派资格，授权及审计均回滚 |
| T06/07/09/10 Auth | `customer-mysql.log:275,332,389` 退出、重放撤销、主动撤销分别记录，重放为 `operation=刷新重放撤销会话 独立事务已提交 result=committed`。`http-mysql.log:73,177–179,377–378` 切租户、User 存储原始类型和 Auth 资格阶段，后者仅见收敛后的 CoreException | `customer-cases.tsv` 12 项、`http-cases.tsv` 4 项通过。AT08/09 并发失败与冷却，AT16/17 并发刷新只产生一个后继并撤销整族，AT18 审计故障回滚登录和刷新。HTTP 覆盖资格来源故障、无效声明、密钥轮换及会话变化 |
| T06/07/09 Organization | `ORG-C02.log:27–49,70` 独立事务提交含 `action=MOVE_UNIT`，另有目录与授权源故障。`audit-rollback.log:27–43` `stage=write code=ORGANIZATION_STORAGE_FAILURE`，定位到 `OrganizationStore.audit` | `audit-rollback.log:112` 审计故障用例通过。`ORG-C02.log:166–167` 子树深度、停用与任职并发场景通过 |
| T06/07 Settings | `C10-global.log:27,35,57,85` “配置写入完成，待事务提交”与值校验、存量值、授权故障分开。`C10-read-failure.log:28–48,206` 参数按码读取及字典历史读取均为 `SETTINGS_STORAGE_FAILURE` | `C10-read-failure.log:293–296` S09/12/16 真实 MySQL 读故障通过。待提交记录不作为最终提交证据 |
| T06/07/11 File | `faults-faults.log:126–168` 待上传记录已提交，明确未写入、冲突、外部未知及发布更新异常分流。未知写入和发布异常均为 `FILE_UPLOAD_UNKNOWN`，保留内部编号。`259,350–351,370` 清理失败计数、发布完成、绑定待提交、暂存释放告警 | R108–111 与 F31–35 通过，含成功后的清理告警。`faults-final.tsv` 仍有 1 条待上传。`s3/route-outage.log:6,16,26` 读不可用、写未知。`s3/cluster-timeline.log:3–7` R114–116 确认回执前进程退出，重启后远端内容保留、待处理行不可见，另一个实例上传不受影响。按编号核对，勿盲目重传 |
| T06/07/12 Audit | `contract-startup.log:23` 数据库运行契约检查完成。`solo-business.log:28–46,113,201–203` `AuditStore.append` 存储故障，非成功事件在活动事务内被阻断 | `solo-business.log:200,284–287` A06 捕获追加异常且关闭全局参与失败回滚选项时仍回滚，覆盖失败后记录和拒绝边界。`solo-final.tsv` 成功 4、拒绝 1、失败 2，未从技术日志复制业务详情 |

**补充证据与限制**　`final21/reactor.log:7330` 构建成功。其 `reactor-cases.txt:93–97,115–117,129` 覆盖提交回调中日志后端异常、只在确认提交时记成功、关闭级别、长栈保留原因、异常访问器与 Unicode。此为定向测试，不能外推为八项实库逐一注入日志故障。232–235、250–264 涵盖认证依赖、拒绝、已提交响应、请求关联与真实容器错误派发，130–132 覆盖再派发与异常后 MDC 恢复。User `customer-mysql.log:1437` 和 `final21/reactor.log:6729–6732` 可见凭据与审计 Mapper 安全阻断，后者为测试夹具。

### 请求、浏览器与开户实证

**浏览器**　JDK 21 实际服务和隔离 MySQL。最终版 `wp02-browser-04` 18 项浏览器检查、43 张图。`wp02-r03-02` 5 组、16 张图覆盖目录、角色、成员及批量影响，使用前一前端构建 final2，两个显式集成测试 MySqlConnectionIT、CredentialFailureIT 各 1 项通过。最终前端只调整仓库未知提示，复跑完整仓库及 WP02 浏览器组。保留 `wp02-browser-03` 的 43 张图供对照，不重复计入。[图片索引](screenshots.tsv)给出文件名、字节及摘要。原图仅在 R 本机 `.local/evidence/wp02/<批次>/`，不进入工程包。

最终批次关联摘录，按实测字段节选，省略时间及对象。`wp02-product-storage-fault.png` 的 HTTP 503、头体和页面支持编号与下列诊断一致，未显示 SQL。`wp02-warehouse-uncertain.png` 的代理回传编号仅用于人工核对。另有真实授予 true、重复 false，打开解除确认后另一标签退出，确认框关闭且没有发出 DELETE。

```text
[traceId:2bf123a9920848719620eb8dca3271b1] entry=ProductController.list result=unknown SQLSyntaxErrorException ProductService.list:43
仓库审计 2351af601efa4f2cb205d9d190a8addd
创建账户 c96d900af96c474581e9b1cc3c5b28c5
自行改密 7c26932f4c1f46e483194aebe87664b4
```

**首次开户**　`BootstrapCommand`、`ChildProcess`、`Outcome`、`BootstrapJob` 保留裁决职责，新增阶段信息缺失、异常、解析失败不改变结果。只有正常退出、正确退出码、唯一合法回执、批准编号绑定和完整输出一起满足时才确认成功。

- `sub1/t17/native-final.log` 原生早期配置故障和短密码拒绝退出 1，数据库三项 0/0/0。正常开户退出 0，仅一条有效回执，数据库 1/1/1，再次调用退出 1，数据不变。开启敏感凭据 TRACE 仍受保护。启动早期固定阶段可取回，标准输出未混入诊断。
- 单独的关闭故障副本在回执行出现后触发 CLOSE，实库 1/1/1，原生退出 1，工具退出 5、结果未知、禁止重试。`recovery-final.log` 中断与终止均为 5，子进程已回收，0/0/0。丢失回执时即使已提交 1/1/1 仍为 5。
- `loopback-final.log / remote-final.log` 验证终端、并发 0+4、重复 4、连接与远端安全边界。双 JDK 工具测试与黑盒夹具验证准备/启动失败保持原语义，启动后超时、中断、双流/回执超限、损坏或不完整按未知处理。完整成功后临时授权清理失败为 6，保留已提交事实，其他结果伴随清理失败均为 5，禁止重试。清理失败和超限使用可控故障夹具，未对真实客户环境注入故障。

## 同批制品、实际命令与结果

**环境**　macOS 26.6.2 arm64，JDK 17.0.1 x86_64、Azul 21.0.6 arm64，Maven 3.8.3，编译目标 17，Spring Boot 3.5.16。Docker 隔离 MySQL 8.4.13、Redis 7.4.12，Linux aarch64 JRE 17.0.21.1 用于开户恢复。文件系统及本机 SeaweedFS 4.56 S3 兼容端点（发行包 SHA-256 `46186e35caa72780d563b6f1f6bdb56d4fc0d4f0d6d2fa62085baca29a3e3f62`）。Node 22.16.0、pnpm 10.20、Chrome、Playwright 1.62.1，Python 3.12.6。未连接真实云端客户桶。

**制品链**　P 两次最终根构建使用[同一构建输入](platform-inputs.sha256)，各 41 个工程、28 个生产 JAR、69 个平台文件，278 项测试通过，用例名集合一致。分别按 [JDK 17](candidate-17.sha256) 和 [JDK 21](candidate-21.sha256) 封存，运行时依赖仅取相应批次。R 在独立仓库构建，实际 [17 包内清单](consumed-17.sha256) 和 [21 包内清单](consumed-21.sha256) 各核对 20 个平台 JAR、服务包和 5 份 SQL。SQL 由 21 批正式导出，两个批次包中原件摘要一致。[应用与前端摘要](applications.sha256)含两个服务包、两个开户工具、最终前端 final3 和 R03 使用的 final2，[服务依赖树](server-dependencies.txt)取自 21。R 两个 JDK 各 51 个 server 测试、15 个工具测试及 11 个工具黑盒测试通过。实际浏览器使用 21 服务包 `08f2c9bafbb8b02fc723ab11898d2f0f7d0ebd8d9be4ba47fbe38ca8cfbe4d1c`。

**独立客户**　八能力的独立组合在 final21 的副本上重新构建，按 22 份 classpath 逐项比对[各客户实际解析摘要](clients.tsv)，同一客户同一个 JAR 仅列一次。每次构建后复核全部 69 项。File、Audit、Organization、Settings 在该批再跑 API 和实库，User 另跑最终完整专项，组合链由 IAM、独立 HTTP、R 实际服务交叉验证。早期 `p21` 的独立能力及消费门禁、File 专项仓 `fw` 的 S3 结果用于对应情形。对比早期与最终平台包条目，除生成的 pom.properties 外，差异集中在 Web、Security、Settings。最终重跑受影响的客户、实库与 HTTP 验证。未将早期 reactor 的 276 项结果计作最终 278 项，也未将早期客户构建当作最终同批消费。

**执行记录**　B 指系统临时目录下本轮受限批次 `wp02.Bn7gXYJP`。以下按执行目录分组，使用变量压缩重复参数。`N` 分别代入 17、21，`C` 为 `$B/final21/repository`，`REPO` 为 `$B/r${N}rep`，`DELIVERY` 为 `$B/r21/target/delivery/baseline`，`JAR` 与 `TOOL` 取 [applications.sha256](applications.sha256) 对应路径。CP 仅新候选及 Spring 6.2.19、SLF4J 2.0.18 和 Servlet 6.0.0。隔离目录取受版本管理及本轮新增的必要输入，不带本地私有配置。下列正向命令退出 0，负例子进程按预期非零，由外层断言判定。省略日志重定向及重复的环境设置。

```sh
# P，变更前
javac --release 17 -encoding UTF-8 -d "$B/oldclasses" platform-core/core-common/src/main/java/com/platform/core/common/CodedEnum.java platform-core/core-exception/src/main/java/com/platform/core/exception/*.java platform-framework/framework-contract/src/main/java/com/platform/framework/web/ApiResult.java
javac --release 17 -encoding UTF-8 -cp "$B/oldclasses" -d "$B/legacy" tools/compatibility/wp02/LegacyClient.java
java -cp "$B/legacy:$B/oldclasses" LegacyClient

# P，架构、最终双 JDK 和升级
python3 -B tools/verify-architecture.py -o -ntp "-Dmaven.repo.local=$B/repo"
python3 -B tools/verify-iam-candidate.py --cache-repo "$B/repo" --run-dir "$B/final$N" -- -o -ntp
java -cp "$B/legacy:$CP" LegacyClient upgraded
javac --release 17 -encoding UTF-8 -cp "$CP" -d "$B/newclient-final" tools/compatibility/wp02/*.java
java -cp "$B/newclient-final:$CP" LegacyClient upgraded
java -cp "$B/newclient-final:$CP" com.platform.framework.web.MappingCheck tools/compatibility/wp02/mapping.tsv
# WrongName、Clash 分开 javac --release 17 -cp "$CP" 各退出 1，均命中 category 冲突

# P，按能力代入 CAP 和对应证据目录 E
python3 -B tools/verify-consumer.py --candidate-repo "$B/p21/repository" -- -o -ntp
python3 -B "tools/verify-$CAP.py" --candidate-repo "$B/p21/repository" --evidence-dir "$E" -- -o -ntp
# 上行为 user、auth、tenant、permission。下行为 audit、organization、settings
python3 -B "tools/verify-$CAP.py" --cache-repo "$B/repo" --evidence-dir "$E" -- -o -ntp
python3 -B tools/verify-file.py --cache-repo "$B/repo" --work-dir "$B/fw" --evidence-dir "$B/check-file21" -- -o -ntp
python3 -B tools/file/s3/verify.py --candidate-repository "$B/fw/repository" --weed "$B/weed" --work "$B/s3"
python3 -B tools/verify-user.py --candidate-repo "$C" --evidence-dir "$B/check-user-final" -- -o -ntp
python3 -B tools/verify-l2.py --candidate-repo "$C" --evidence-dir "$B/check-l2online" -- -ntp
python3 -B tools/verify-consumer-runtime.py --candidate-repo "$C" --evidence-dir "$B/check-consumer-runtime21z" -- -o -ntp
python3 -B tools/verify-iam.py --candidate-repo "$C" --evidence-dir "$B/check-iam21z" -- -o -ntp
bash tools/ci/l1-services.sh --candidate-repo "$C" --evidence-dir "$B/check-t07c" -- -o -ntp
python3 -B -m unittest discover -s tools/delivery/tests -v

# X，rcache 为本轮早期隔离副本。R 实际 SQL 使用最终 21 批
sh -n export-sql.sh
python3 -B -m unittest discover -s tests -v
python3 -B tests/verify_sql_delivery.py --repository "$B/rcache"
python3 -B tests/verify_platform_modules.py --repository "$B/rcache"
./export-sql.sh "$B/r21/sql/export.properties" -- -o "-Dmaven.repo.local=$B/r21rep"

# R，两套隔离副本，最后一次 server 定向构建保留配套树和有效 POM
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$B/r$N/bootstrap-tool/pom.xml" clean verify
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$B/finalapp$N/server/pom.xml" clean verify org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$B/finalapp$N-effective.xml" org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree "-DoutputFile=$B/finalapp$N-tree.txt"
python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission --delivery "$DELIVERY"
python3 -B -m unittest discover -s bootstrap-tool/tests -v
python3 -Bu ops/verification/bootstrap_tool.py "$DELIVERY" "$JAR21" "$TOOL21"
python3 -Bu ops/verification/bootstrap_remote.py "$DELIVERY" "$JAR21" "$TOOL21"
python3 -Bu ops/verification/bootstrap_tool.py "$DELIVERY" "$JAR17" "$TOOL17" --recovery --linux
# R/web，前端产物单独输出
fnm exec --using=22.16.0 corepack pnpm typecheck
fnm exec --using=22.16.0 corepack pnpm test
fnm exec --using=22.16.0 corepack pnpm build --outDir "$B/webwork/final3"
# R，SCENE 分别取 matrix、business
python3 -Bu ops/verification/t05.py "$SCENE" "$DELIVERY" "$JAR21" "$TOOL21"
python3 -Bu ops/verification/t05.py r03 "$DELIVERY" "$JAR21" "$TOOL21" --dist "$B/webwork/final2" --batch wp02-r03-02 --it-repo "$B/rbrowser/it-repo"
python3 -Bu ops/verification/t05.py browser "$DELIVERY" "$JAR21" "$TOOL21" --dist "$B/webwork/final3" --batch wp02-browser-04
# 工作区
bash -n platform-parent/zip_pakage.command
bash -n platform-reference-app/zip_pakage.command
bash -n zip_all_projects.command
bash zip_all_projects.command --output-dir "$B/zipfinal"
```

**额外取证**　`python3 -Bu` 通过 runpy 调用 P 现有验证入口的 stage、clients 或 build_clients，以 `mvn -B -o -ntp -Dmaven.repo.local=$B/r4rep` 构建八能力客户，再调用 checked、database 取实际结果，见 `finalclients.log`、`clients/db.log`。R4 在独立目录 `mvn -o -B -Dmaven.repo.local=$B/r4rep package` 后 `java -jar target/r4-1.jar`，见 `r4/actual.log`。T17 原生补证复用 t04_mysql.Lab，另用故障副本模拟关闭异常。三套打包脚本使用隔离目的地，真实生成后注入输出故障，退出非零且已生成文件保留。工作区清洁包只作验证。包内现行资产照常保留，隔离候选独立交付。核查到 P 的空 .local 目录项，无 .local 文件、私有截图、密钥或 application-local 配置。未发布制品。

**失败与复验**　初次 L2 依赖检查发现 Settings 实体到诊断工具的反向引用，已将诊断移至存储层，规则精确限定同能力 store 调用。离线 G10 缺负例使用的 3.5.15 BOM，改有网络的完整入口复验。直接运行中间件测试缺隔离配置，改用正式 l1-services 入口，并按真实精确分页和类型提示更新旧断言，最终受控恢复通过。R 初始隔离输入缺 SQL 或配套密钥脚本，补齐核验后的源码输入。策略测试改用实际调用计数。浏览器首次失败涉及改密事件名称、测试页面复用，纠正验证逻辑后重跑，随后合并仓库重复文案并补单次展示断言。以上失败批次均未作通过凭据。

## 规范、证据及复核边界

- 仅候选的 JD06、SH02、EV03 增补本次验证过的异常与日志、脚本恢复、回执及真实证据边界，另更新入口标识与维护说明，共 8 份差异。用隔离 HOME 和 CODEX_HOME、Codex CLI 0.177.4 执行 `codex debug prompt-input '只读检查当前工程的诊断和回执验证'`，工作区及三工程各一次，核对全局与适用工程指令、三项 Skill 唯一来源、9/3/4 份引用。对照事务日志故障、开户 CLOSE、身份停访与不重发场景检查条款。验证范围为隔离加载与内容一致性，未切换当前安装或声称真实全局自动路由已变。
- [取证文件摘要](validation.sha256)以 B 为根，便于本机复核。旧基线、兼容夹具和两批平台 Maven 文件各有 R 本机受限副本 `.local/evidence/wp02/compatibility-01`、`candidate-17-01`、`candidate-21-01`。报告保留必要的事件、断言和索引，不转存含本机运行细节的全部控制台输出。临时原始日志可能由系统回收。自动审批拒绝递归回收本轮临时第三方 Maven 缓存，原因是未单独授权删除。保留在 B 下，未覆盖负责人原仓库或制品。
- 浏览器使用本轮本地环境和代表性流程，等价分支由组件、实际 HTTP 及数据库结果补足，未逐个动作重复浏览器故障组合。日志后端抛错的实库验证聚焦 User，其他能力按事务职责分别核验，未逐个注入相同后端故障。Vite 主块约 636 kB 有体积提示，构建成功，未扩展至性能改造。未执行真实云端、生产部署、远程 CI、发布验收或负责人体验。
- 复核可优先查看用户创建提交与分页配置、商品 503 同号诊断、重复授予未变化、仓库未知提示，以及开户出现回执后关闭失败的裁决。**本轮停止在负责人及 GPT 成果复核节点。**
