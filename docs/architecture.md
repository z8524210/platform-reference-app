# L3 参考应用架构设计

## 建设目的与决策

参考应用通过真实业务检验独立客户工程接入 L0–L2 的开发、部署和维护成本。T05 选取商品资料、仓库归属和用户授权，让开发者可以从一个 HTTP 请求追到权限判断、数据库写入与必要的成功审计。未来客户可参考这些接线、事务和页面做法。提炼客户模板、抽取行业资产或扩展平台能力均须根据实际需求单独决定和授权。

**当前可用范围。** 单企业应用接入 User、Auth、Permission、Organization 和 Audit。组织只开放节点管理，Audit 仅追加仓库范围变更。商品与仓库可独立维护，未建立商品与仓库的库存关系。File、库存业务、任职管理和审计查询仍属后续设计。参考应用未选装 Settings。操作入口见[管理后台使用说明](administration.md)。

以下为负责人已认可、在 T01 正式登记的总体决策。登记依据为《L3 标准客户应用整体架构设计与实践建设规划》v1.0 和当时授权的工程归属调整。平台契约对应的源码基线和各任务验收状态见[任务状态](status.md)。

| 编号 | 决策 | 取舍及约束 |
| --- | --- | --- |
| LD01 | 先建设参考应用，再提炼标准客户模板 | 用落地成本与复用证据决定抽象范围，避免预建通用 L3 平台。 |
| LD02 | L3 工程独立 | 与平台同级，保有独立 Git 仓库，始终位于平台生产 reactor 之外。 |
| LD03 | 导入平台 BOM，按需显式消费制品 | 仅经公开 API、客户 SPI 和受支持配置接入，独立核验制品来源。 |
| LD04 | 模块化单体 | 一个主要后端 Maven 工程和一个运行应用，先按业务职责分包。 |
| LD05 | 首版实践商品与库存台账 | 验证真实库存增减及追溯，控制进销存范围。 |
| LD06 | 单企业非租户 | 采用各能力公开的全局作用域，首版不选装 Tenant。 |
| LD07 | 菜单管理在 L3 | Permission 拥有角色和授权，L3 拥有导航与受控路由。 |
| LD08 | 资源权限先落实到仓库 | 用户分别持有查看和已有仓库维护范围。组织与岗位不自动授予仓库资格。 |
| LD09 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Element Plus | 复用成熟后台布局，T02 的模板选型与接入决策见 TD04。 |
| LD10 | 组合 User、Auth、L1 Security | 第一方浏览器请求先在线认证，再建立可信身份和进行业务授权。 |
| LD11 | 单体、MySQL、私有文件持久存储 | 首版同源、单实例运行，额外基础设施由具体需求触发。 |
| LD12 | 实践驱动能力回流 | 缺陷按契约归属处理，共性按复用收益评估，平台变更另行授权。 |

## 工程边界与独立消费

L0 提供纯 Java 身份、分页、错误等契约；L1 提供 Web、Jackson、Security、MyBatis 等技术机制；L2 拥有通用业务数据及生命周期。L3 只向下依赖所选公开契约。跨能力桥接由 L3 提供，禁止平台反向引用客户代码、循环调用、复制源码，或以平台内部包、Mapper、表结构作为接入接口。

后端导入 `com.platform:platform-bom:0.2.0-SNAPSHOT`（`type=pom`、`scope=import`），在自身 dependencies 声明所需的 `capability-*-starter`、L1 Starter 和运行驱动。BOM 管理平台制品版本，不会安装全部能力，也不会继承平台的编译插件或架构门禁。客户自行管理 Spring Boot 构建、插件和 Java release 17，基线为 Boot 3.5.16。独立构建时使用隔离的制品仓库，记录平台来源提交及未提交差异、POM/JAR 摘要，对照 effective POM、依赖树和实际打包内容；仅有同名 SNAPSHOT 无法识别构建来源。

## T02 实施决策（历史）

2026-12-04，负责人接受 T01 的 V1 技术验收，批准 LD01–LD12 及下列实施决策。TD03、TD05 记录当时的部署作业，现行工具职责见下文 R02。

| 编号 | 实施决定 | 工程落点 |
| --- | --- | --- |
| TD01 | 独立 Maven 消费 | `server/pom.xml` 直接继承 Boot 官方父 POM，导入平台 BOM。后端坐标为 `com.platform.reference:reference-server:0.1.0-SNAPSHOT`。 |
| TD02 | 通过 Maven 仓库解析 | 日常使用 Maven 本地仓库，验收从当前平台源码安装到排除了旧平台制品的隔离仓库，从独立应用目录构建并核对 POM、依赖树和包内 JAR 摘要。 |
| TD03 | 独立前端、模块化单体及部署作业 | `web/`、`server/`、`ops/migration/` 分别构建。Java 包按实际业务职责建立，T02 仅提供 system 状态查询。 |
| TD04 | 采用 pure-admin-thin 非国际化精简版 | 复用管理后台布局、路由及标签页。T02 开发首页公开显示实际 API 状态，使用本机同源代理。 |
| TD05 | 独立 Flyway 原生作业 | 正式作业按随包清单加载已选装能力；T02 正式清单为空，T03 选装 User、Auth。专项作业从 User Starter 加载 `db/platform/user`，使用 `flyway_user_history`。L3 的 `db/reference` 使用 `flyway_reference_history`，本期只有测试资源。 |
| TD06 | 按业务需要逐期装配 | T02 后端消费 Web、MyBatis 与运行驱动。User 迁移与运行进程分离。T03–T07 的能力及前置条件见[研发路线](roadmap.md)。 |
| TD07 | 保留现有独立仓库与分级签核 | L3 沿用已有本地仓库。T02 初判 V2，按 Maven、MySQL、实际浏览器和治理证据复核。技术退出与负责人接受、关闭分别记录。 |

`com.platform.reference.ReferenceApplication` 启动模块化单体。`GET /api/system/status` 的业务数据只表示当前 HTTP 处理可用，Web Starter 负责统一包装与请求追踪；数据源和 MyBatis 在独立实库用例中验证。T03 在 iam 下建立 Web 认证和独立开户命令。状态接口现须在线认证。

## 一次库存调整的业务范围

> **库存设计适用范围。** 2026-12-31 [评审决定](../库存专项需求/技术设计/inventory-detail.md#已确认的业务规则)更新后续设计依据。人员检索、请求授权时点、全局协调和同库只读联查须经[另批专项](roadmap.md#平台专项复核范围)复核。现行隔离、写入归属、授权及验证规则未改。

库存调整从有权访问的盘点单办理。新登记时按剩余差额和事实选[库存业务枚举](../库存专项需求/技术设计/inventory-dependencies.md#调整原因与批复快照)，执行仍有效的批复时沿用原快照。提交时核当前身份、动作、仓库和商品、批复、余量及实际来源，找回必须关联已扣的有效盘亏。仅存批复不动库存。记账时同事务更新整数余额、单据进度、流水、必要凭据绑定及必记成功审计。只在当前授权内查原单、余额和历史。

| 业务对象 | 首版处理 |
| --- | --- |
| 商品、仓库 | 管理编码、名称、商品单位、仓库所属组织及启停。 |
| 库存余额与记录 | 按商品、仓库记录整数余额；每次增减有原因、可信操作人、时间及可选凭证，禁止负库存。 |
| 管理后台 | 必要的账户、角色、动作授权、菜单、组织和仓库范围管理。只为实际流程提供入口。 |

首版排除称重及复杂单位换算、金额成本核算、批次、预占、采购、销售、退货、调拨、财务、支付、工作流、消息中心、任务中心和完整行业产品。

## 能力与接入责任

| 能力 | L3 调用及必须承担的接入工作 |
| --- | --- |
| User | 维护账户、状态和密码。以 `UserAuthenticationService` 鉴别凭据并读取已提交的账户资格；`UserAuthorizationExtService` 核对管理动作及目标，包括列表的完整读取范围。 |
| Auth | 使用 `AuthAuthenticationService` 登录、刷新、注销；提供 `AuthAccountsAdapterService` 与可信 `AuthSigningKeys`。仅在需要跨主体会话管理时对接精确的 `AuthSessionAuthorizationExtService`。 |
| Permission | 用公开管理服务维护角色、权限编码与授予。用 `PermissionSubjectDirectoryAdapterService` 读取当前主体资格，`PermissionAuthorizationExtService` 核对管理动作、受影响主体及可委派权限集合。 |
| Organization | T05 通过 `OrganizationManagementService` 与 `OrganizationQueryService` 管理组织节点、解析仓库归属。用 `OrganizationSubjectDirectoryAdapterService` 接入主体资格，`OrganizationAuthorizationExtService` 判断整个请求动作及范围。岗位与任职接口关闭。 |
| Settings（可选，当前未接入） | [已取消参考应用字典计划](status.md#wp04-已取消)。业务参数有实际需求时另评。客户可独立选装，不构成库存依赖。 |
| File（规划） | 预上传、绑定、元数据与下载。由 `FileAuthorizationExtService` 核对实际文件、用途、绑定的业务位置及操作主体对对应仓库的权限。文件 ID 本身不授予访问权。 |
| Audit | T05 通过 `AuditRecorderService` 追加仓库范围变更。`AuditAuthorizationExtService` 只放行对应 APPEND，拒绝 READ 和 LIST。库存事件和受控查询以后另行接入，能力内部安全审计继续由各自所有者维护。 |
| Tenant | 首版不选装。主体的租户为空，显式作用域 API 使用各自的 GLOBAL 契约，禁止虚构 tenantId。 |

多租户是单独的业务与数据迁移决策。引入前须明确存量仓库归属、成员资格、租户范围与仓库授权的交集，评估唯一性、数据分配、升级及恢复，并验证跨租户拒绝。开关只能启用已满足前提的机制。

## 从浏览器到可信主体

1. L3 登录入口交给 `AuthAuthenticationService.login`。L3 的 `AuthAccountsAdapterService` 使登录保护和 User 验证采用一致的规范标识，按 User 的字符集规则验证后归一化；`verify` 对接 `UserAuthenticationService.verify`，`eligibility` 对接 `findEligibility`。Auth 签发 Access JWT、建立会话并返回刷新凭据。
2. 受保护请求进入 L1 Security。L3 提供的 `JwtDecoder` 把原始 Bearer 交给 `AuthSessionService.authenticate`，核验签名、签发者、受众、时效、已提交会话及当前账户资格。只从返回的已验证结果构造 Security 身份；L1 再向应用提供可信 `OperatorContext`。撤销、改密、停用后的后续请求以及权威来源故障均不得取得业务身份。
3. 服务从上下文取得主体，调用 `PermissionEligibilityService.hasPermission`，再执行 L3 资源和业务状态检查。前端声明的用户、租户、角色、请求头及缓存菜单都不能充当授权依据。后台作业仅在受控入口按已授权的动作与目标绑定、释放身份。

### T03 实际认证接入

负责人于 2026-12-05 批准以下实施决策。

| 决策 | 实施位置与验收依据 |
| --- | --- |
| D01 按需装配 | server 独立 POM 显式引入 User、Auth、Security，由原平台 BOM 管理版本。 |
| D02 正式迁移 | 原 T03 采用 P01 工具按 `modules=user,auth` 读取描述及 SQL、复算批准锁并独立执行 DDL。R02 的现行交付及启动条件见下文。 |
| D03 首账户 | 独立部署命令调用 User 现有引导事务。 |
| D04 在线身份 | AuthAccountsAdapterService、JwtDecoder、L1 OperatorContext 串联权威账户与已认证请求。 |
| D05 浏览器 HTTP | 由 L3 维护 CSRF、登录、刷新、当前账户、注销及受保护状态接口。 |
| D06 凭据与并发 | 运行时内存、HttpOnly Cookie、同源 CSRF 及跨页互斥共同约束认证操作。 |
| D07 前端 | 在现有 pure-admin-thin 上实现 Pinia 状态、静态首页和路由守卫。 |
| D08 V3 | 按独立制品、双 JDK、真实 MySQL、真实浏览器和故障负例取证。 |

`ReferenceApplication.main` 按明确的 `--bootstrap-admin` 参数选择非 Web 作业。作业显式注册 `BootstrapCommand`，读取受保护挂载上的 `DeploymentApproval`，把本次受批部署主体绑定到 `ScopedOperatorContext.callAs`，仅授予全局 `UserAction.BOOTSTRAP` 并调用 `UserManagementService.bootstrapFirstAccount`。User 的事务原子写入账户、凭据并闭合门闩。部署控制面和专用数据库账号提供信任边界；T03 的 Web 进程只读 User 表。T04 通过部署 SQL 明确授权首账户，并为业务运行账号增加用户维护与角色授权所需权限。引导失败只显示平台认可的 User 枚举文案及编码，其他错误回退到固定提示和 `REFERENCE_BOOTSTRAP_FAILED`。[引导与恢复](getting-started.md)

[Java 开户工具](../bootstrap-tool/README.md)为单次部署作业预检连接，确认后从空环境构建子进程。参考应用在非 Web 入口收到 `SPRING_CONFIG_LOCATION=classpath:/` 和 `SPRING_DATASOURCE_HIKARI_JDBCURL` 时启用 `BootstrapEnvironment`，只接受一个已确认的 Profile，限制配置导入和装配。通用与 Hikari 数据源由同一连接计划提供。仅字面 `127.0.0.1` 允许 TLS REQUIRED，其余主机须验证证书链与身份。原生部署控制面独立调用时仍须保护自己的配置来源。该逻辑不参与 Web 启动。

| HTTP 入口 | 可信来源与状态变化 |
| --- | --- |
| `GET /api/auth/csrf` | 延迟加载 Spring `CookieCsrfTokenRepository`，返回 XOR 掩码后的 `data.token`。原值保存在 HttpOnly Cookie，认证 POST 将掩码值放入 `X-XSRF-TOKEN`。 |
| `POST /api/auth/login` | `AuthController.login` 有界读取 JSON；`AuthAuthenticationService.login` 通过 `UserAuthAccountsAdapterServiceImpl.verify` 调用 `UserAuthenticationService.verify`。Auth 检查冷却，正常拒绝按原规则计数并返回 401。比较器执行故障经适配器抛给 Auth，回滚本次登录并返回 503，保留原有计数。只有成功才建立会话。非租户登录传 null。 |
| `POST /api/auth/refresh` | `AuthAuthenticationService.refresh` 只接收 `reference_refresh` Cookie 的值。Auth 负责一次性消费、轮换、绝对到期和重放撤销。响应体仅含短期 accessToken 与 accessExpiresAt。 |
| `GET /api/auth/me` | `AuthController.me` 从 `OperatorContext.requireUserId` 取得本人 ID，再经 `UserManagementService.findById` 读取最小账户视图；userId 使用十进制字符串。 |
| `GET /api/system/status` | 与本人信息共用在线认证入口；返回应用标识、状态和本次请求的跟踪标识。 |
| `POST /api/auth/logout` | `AuthController.logout` 将已认证的当前 Bearer 交给 `AuthAuthenticationService.logout`。成功后返回 204，分别清除刷新 Cookie 及新旧路径的 CSRF Cookie。客户端无法确认时单独提示。 |

`AuthWebConfiguration.browserSecurity` 建立无状态 Spring Security 链。匿名只开放获取 CSRF、登录、刷新和框架 ERROR 派发。受保护请求依次经过 `BearerTokenAuthenticationFilter → JwtAuthenticationProvider → onlineDecoder → AuthSessionService.authenticate`。Auth 用受控密钥、会话状态及 `UserAuthAccountsAdapterServiceImpl.eligibility → UserAuthenticationService.findEligibility` 完成在线检查。解码器从已验证的返回值构造 Spring Jwt，L1 从当前请求的 SecurityContext 读取 user_id。密码更改、停用、会话撤销在提交后对下一次请求生效。User 的密码编码、Auth 的签名和会话数据均由各自能力维护。

`DeploymentKeys` 从受控目录内的 `keys.properties` 及 DER 文件读取当前签名密钥和可信验签公钥。默认 Access、Refresh、绝对会话寿命分别为 15 分钟、7 天、30 天，Cookie 根据本次实际到期时间设置 Max-Age。生产强制 Secure、HttpOnly、SameSite=Strict 和 host-only。刷新 Cookie 使用 /api/auth，CSRF Cookie 使用 /api。明文开发须同时满足显式 local profile、回环绑定及回环来源。Origin 取部署配置，`BrowserPolicy` 对照每次修改请求的 Origin 并校验 Spring CSRF Header。登录及注销完成时删除旧 CSRF Cookie。401 表示认证无效，403 表示请求校验或授权拒绝，可识别的权威依赖故障返回 503。敏感响应禁止缓存。

**环境配置决策（2026-12-10，方案 B）。** 为避免本地运行 Maven 制品时丢失普通开发配置，负责人批准用 Spring Boot 原生 Profile 加载随包的 `application-local.*`。本决策替代原来整体排除 local 配置的要求。主配置不预选 local，IDEA、命令行和后续启动入口须显式指定实际 Profile。HTTP 例外仍须同时满足 local、回环监听和回环 Origin。其他环境使用各自的配置及 HTTPS 来源。数据库密码、私钥、令牌和审批秘密经运行环境或受控挂载提供，禁止进入 JAR 和镜像。启动范式留待 L3-T09 评估。[启动与配置](getting-started.md) · [专项验证](status.md#t03-环境配置专项验证)

Pinia `useAuthStore` 只在当前页面闭包保存 Access Token。初始化、登录、刷新、退出及不可用状态分别驱动路由守卫与布局。Axios 走同源 /api，只有已声明的状态读取允许一次自动恢复。每页合并并发刷新。各页通过同源 Web Lock 串行修改 Cookie，通过 storage 事件及时清除旧身份。持久化内容仅为随机世代、操作阶段及已核对的字符串用户 ID。持锁时先记录操作，在取得 Access 和真实 /me 后才接受它。退出、换号及迟到的读取都检查世代；上次轮换是否提交无法确认时提示重新登录。缺少 Web Locks、安全上下文或必要存储能力时登录入口会说明原因。

## 菜单、管理授权与仓库范围

**WP05 资料与目录分权。** L2 User 提供独立目录授权及四字段摘要。L3 的 `ManagementAuthorization` 在全局、无租户且有 `user:directory:read` 或 `user:read` 时允许目录查询。后端菜单和前端过滤使用同一“任一”条件，实际权限保持原值。旧完整列表及管理详情仍需 `user:read`，只有目录权时不挂载旧列表和治理窗口。服务和页面必须成套核对。

### 用户目录与办理窗口

- 只有 `GET /api/admin/user-directory` 接受单值 `keyword`、`userId`、`status`、`pageNumber`、`pageSize`。拒绝重复和未声明字段。旧完整分页、数字详情、写入和授权影响扫描保持各自边界。L3 调用 L2 User 管理服务，复用主库同一快照的计数和按 ID 升序分页。直接使用 L2 的字面片段匹配，关键词按 Java strip 后至多 64 个 Unicode 码点。账户 ID 为正长整数的规范十进制字符串。状态限定 NORMAL 或 DISABLED，不限时省略。条件组合取交集。
- `ApiResult.data` 为 request、totalItems、items。每行只传 id、username、nickname、status 及 L3 按实际资格、状态和目标组装的 protectedAccount、actions。未获准查看保护标志时传 null。目录不会读取每行详情。页面严格比对字段、页码、页长、总数、顺序、精确 ID 和状态。旧服务缺路径或替换实现不支持时拒绝展示，不回落到完整列表。
- 查阅和编辑重新读取所选 ID。原始资料只留在当前窗口，提交携带 original。操作始终使用起始 ID。个人授予以 accountImpact 的账户、角色、方向和原选择核对，名称只作完整匹配。仓库读取与预览新增 subjectId，预览附 proposal。核对版本和两个范围后才可提交。角色和仓库分开保存，各自沿用原有授权、指纹和并发复核。
- 路由、主动刷新、续期以及切回未完成的办理时核对资格，切回还按 ID 重查目标摘要。普通检索和翻页不额外刷权。明确失权、目标变化、相关拒绝优先清理相应窗口和旧请求。写入在续期、Cookie 锁和 CSRF 准备后再次检查当前操作。已发写入可能已经生效，只按同一身份报告必要的结果。不能保证在浏览器获知远端变化前清除已显示内容。
- 关键词只在本页内存和必要的 GET 请求中使用。禁止访问日志、代理、异常、SQL 参数及采集工具保留完整查询和原文。浏览器导航地址不携带条件，响应禁缓存。具体启用要求见[交付核对](getting-started.md#用户目录启用核对)。

管理编辑先在 L3 核实完整读取、修改和目标条件，再按常规授权读取原资料。管理本人也不能依赖 L2 本人例外。行内动作与 PUT 对齐，删除编辑专用临时 READ 放行。独立开户、重置、启停及有资格的关系查询与收回保持原语义。调用和升级处置见[岗位矩阵](administration.md#账户读取与办理边界)。

账户影响以此次操作的真实配置为依据，和仓库影响分别核对。系统管理资格、完整账户、角色、权限读取及两种关系管理动作齐备才标记核实。解绑和移除还需实际关系，停用配置仍参与保护。未核实只给核实提示，缺少仓库条件不抹去已核实的账户影响。额外信息复用原本次配置，不增加员工扫描或确认级别。`effective` 仍为新增有效授权的账户数。敏感确认及业务提交按以下原机制复核，普通预览不能证明之后配置未变。

**T04-R02 决策（2026-12-12）** 替代 T04 只允许委派三项查询、管理写一律要求系统角色的应用策略。历史验证保留原口径。User 管理资料、凭据与资格版本，Auth 在线核验会话，L1 建立当前身份，Permission 持有目录状态、角色、关系、有效授权和变更审计。L3 维护允许分配、额外保护和策略变更流水。菜单按有效动作生成，核心操作另核对系统资格。[管理授权与确认](administration.md) · [新库部署](t04-deployment.md)

`ManagementAuthorization` 先区分本人、普通业务与核心授权。本人有效动作和系统资格取自 `PermissionEligibilityService`。目标由 `ConfiguredPermissions` 调用 GLOBAL 的 `subjectRoles`，再对每个已配置角色调用 `rolePermissions`。任一系统角色独立保护，其他角色的全部配置与当次敏感集合有交集即保护。两层均保留停用关系。内部同步读取绑定真实操作者、动作、目标和作用域，拒绝递归并在 finally 清理，关系以及策略缺失或依赖故障不会产生默认许可。取消分配时由策略管理员触发分页冲突检查，仅返回冲突角色及状态。外部查询仍逐一验证各自权限。用户列表按页计算可操作项，仅角色管理者另见保护标志。

`ManagementRequestFilter` 在 Spring Security 的 Bearer 在线认证之前协调单 JVM 的同步请求。携带 Authorization 的读取共享公平读写锁，写请求独占至响应返回，覆盖本人改密、管理写入、提交前复核和实际提交。排队的旧凭据须在取得锁后通过在线认证。登录和刷新由 Auth 独立提交，资格版本变化后旧会话不再通过校验。此选择会让慢请求延迟其他操作，尤其是全局冲突扫描和大页目标关系读取。独立资格与快照读需要额外主库连接。只支持单实例及当前同步入口，后台直调、异步任务、多进程和外部 DBA 写入不在协调范围内。升级须停服，不能滚动混用两个版本。

**T04-R03（2026-12-13）** 经负责人批准替代 R02 强制交接和有成员角色禁增敏感权限的规则。[R02 历史验收](evidence/t04-r02/README.md)仍按原版本解释。删除 CredentialHandover，不再在授予中调用 User 改密或 Auth 生命周期写入。原密码及合法会话可继续使用并获得新增权限。系统负责授权和目标保护，管理员独立评估凭据风险，确认事实不能证明账户安全。[风险处置与交互](administration.md#敏感授权确认)

原 WP05 至修正 3.2 的诊断基线中，`GrantService` 通过已授权的 User 分页和 Permission 已保存关系计算成员。敏感影响仍走原逐页复算，按账户 ID 升序每页 20 项，按角色累计成员摘要，不向页面下发成员明细。全局恢复另分页匹配实际绑定角色。包含停用配置，按正常账户、启用状态和其他已有效角色去重计算新增生效人数。单次授予核对实际目标，已有成员角色绑定敏感项固定文字确认，空角色提示确认。角色或权限恢复仅在新增有效敏感授权时勾选。人数统计表示新增的有效动作，不等于能访问某一仓库的人数。

预览与提交各自计算 SHA-256，绑定可信主体、动作、目标、角色编码与状态、权限配置、策略、成员 ID、资格版本、实际生效变化及确认类型。WP01 使原敏感确认失效，新摘要纳入每位受影响者的两种仓库范围模式与同一单调版本。摘要只用于比较范围，同一事实恢复后摘要可以相同。提交仍完整鉴权。`GrantConfirmation` 将核验通过的范围限定在此次同步调用，Permission 在写锁内按精确动作、委派编码和主体复核，提交前再次回调，finally 清理。涉及本人的恢复例外只适用于系统角色已绑定的单项普通业务写权限，限本次已核准的逐角色恢复回调。

Permission 的固定审计没有确认类型或范围字段，R02 策略审计只能记录两个布尔属性的实际变化。R03 批准的 `reference_grant_confirmation` 现随应用 V001 建表，运行账号仅 INSERT。由同一主库 JDBC 事务管理器组织 REQUIRED 写入，实际变更且需要确认才追加可信操作者、动作、目标、编码、配置人数、生效人数、范围摘要、已完成类型和数据库会话当地时间。两类成功审计、关系或状态写入、提交前核验任一失败均回滚。不会回填旧事件。既有研发库不执行新版基线。[部署与分权](t04-deployment.md)

**WP05R 第五阶段补充候选的配套边界。** 标准交付限定 GLOBAL、唯一管理员、单同步实例和一个权威主库。[grant-v1](administration.md#授权办理与查证)只替换角色权限、用户角色关系及角色和权限状态共八个写方向。旧写拒绝，读取和其他写入口分别沿用原契约。页面和服务须同批配套，旧页可能只提示结果未知，新页取不到本人的办理记录时停止授权发送。仍限隔离研发。登记、处置、客户策略、确认指纹和仓库范围归 L3。账户资格归 User，授权事实及变更审计归 Permission。

- `GrantOperationController` 区分扩权预览和独立收权核对。操作者等待确认期间不持有事务。普通关系也须先核前序。收权不以额外人员、目录或仓库影响读取成功为前提，动作、目标和保护检查仍须完成。
- `GrantOperations` 和 `GrantOperationStore` 在主库分别以独立 REPEATABLE READ 短事务登记、受理。每次办理一条 R，占用同域同资源两个方向。活动唯一键、同前序唯一键及最新终态共同约束迟到请求。原登录会话的首发校验、业务确认和本人处置凭据各有用途。只有明确提交受理的原执行流可进入业务。重启不会清除占用，也不会补发执行资格。
- [GrantDialog](../web/src/views/admin/GrantDialog.vue) 按方向核对必需预览或最小状态。只有首发登记回执和仍有效的原窗口能继续执行。客户端在续期、等待 Cookie 锁和 CSRF 准备后复查身份、授权和窗口。父子窗关闭后保留独立的[本人办理入口](../web/src/views/admin/GrantHistory.vue)。[grantDesk](../web/src/store/grantDesk.ts) 按资源合并相反方向的占用，按同一笔办理的身份核对终态，单独控制只读观察和用户主动停止。切换页面停止观察，换人或已知失权清除详情。页面不持久化办理数据。
- [发送层](../web/src/store/modules/auth.ts)按实际交给网络的阶段区分作废提示。在同一身份下说明登记未发、已登记但业务未发或已发待核，不带出办理明细。明确停止若与同一资源的查证交叠，先等读取结束，再核实身份、页面世代、资源、方向、原号、状态及现权。只有仍匹配才重新定位主库活动项并按原号申请停止。对象刷新无法取消原确认，换号或状态变化不得复用旧确认。最终结果由服务端互斥核实，见[原时序复验](evidence/wp05/reliability-stage5-supplement/verification.md)。
- `GrantExecution` 在业务事务中先锁定受理记录，再由 Permission 在写锁内给出匹配动作与完整主体集合的事实。L3 按当次资格、保护、委派策略和确认范围复核，避免在回调中重入管理服务逐人读取。关系或状态、适用的授权审计及确认流水、关闭 R 和追加终态 T 同事务提交。无变化不造成功变更流水，登记与封存不计入原授权审计。
- 查证只读主库，按本人现权受限返回。T 是终态依据。确知未执行或回滚后才能另记相应结论。明确停止使用独立事务锁定同号并重核活动状态，已提交结果不可改写。锁等待或提交不明保留待核。停止回执未知时，页面将提示关联到本次会话的原号。自动回读只更新事实。本人按原号主动查到仍未决时才允许在新确认中处置，状态改变或查证失败后重新核对。查得终态即撤下同号提示，换人和失权清理。该提示不跨登录保存，不能作为原申请提交与否的依据。标准模式不提供跨人处置、空闲作废或后台补单。[未决处理与保留](../sql/upgrade/WP05R.md#未决恢复和保留)

**UX-R3 本人授权办理与 D2 在线范围。** 普通查阅仅在下述登记范围内进行。 保留原按号查证、原域与当前动作和目标资格，保留旧 `recent` 的物理页契约。新入口 `history` 在 L3 现有 R 行按身份、来源域、当前允许的动作、已知不可办的本人和系统目标先过滤。复用 `idx_grant_recent` 按未决、登记时间、行序倒序续读，取到第 21 条可见记录即可确定下一页。首页不传定位，续页根据原尾项和分组重新定位、复核，无效时提示从首页重读。每次使用当前主库事实，分页期间不冻结快照，新增、结束和变权后可刷新首页。

- 本人 ID 和登记时资格不足以判定当前可见性。L3 只读自有流水，按本次授权筛选动作，向 Permission [按候选核对成员](../../platform-parent/docs/guides/l2/permission.md#按候选核对角色配置成员)。仅允许可信调用期间的系统角色及当批精确主体。按遇到顺序保留最多 100 个已证受保护的主体以便排除，替出后重遇须再核。未命中不能作为其他批次许可。不复用跨请求权限。原成员分页成本见[UX-R3 对照](evidence/ux-r3/performance.md)。
- L2 Permission 提供按 ID 精确批读角色和权限、独立的目录读取授权请求，旧扩展默认拒绝。登记信息、筛选、跨页定位、敏感保护和窗口查证均在 L3。首次登记把适用的角色或权限名称与编码写入 R 行，T 行和原记录留空，沿用本人查阅和原留存规则。升级及列权见 [UX-R3 增量](../sql/upgrade/UXR3.md)。

**F019-A 的前端边界。** [办理状态](../web/src/store/grantDesk.ts)在同一窗口、身份和权限范围内保存已读页的定位前缀。当前页号只表示这条续查路径的位置。回访只向服务请求目标页，成功后从该页重新延伸。后续位置失效时放弃旧路径，绝不以缓存结果代替核权。只在一次完整首页读取且没有待核冲突时给出可见总数。对完整结果的判断与能否继续业务办理分离。按号查证的独立结果可跨关窗保留，同号重新列出、本人收起或身份范围变化时清理。不向地址栏、持久存储或诊断输出传递定位依据。入口与失败恢复见[操作说明](administration.md#从页面找回和处理)。

**D2 真实总数和开放页数。** 每次主动精确查询在同域本人全部留存中按业务条件和当前授权计数。每组条件最多开放前 50 页，原快速及待核请求不做全量统计。总页数为全部可见匹配数除以 20 向上取整。筛选和权限排除都发生在页码限制之前。[快速续页顺位](../server/src/main/java/com/platform/reference/iam/authorization/GrantHistoryWindow.java)通过 `idx_grant_recent` 读取待核优先、登记时间及行序倒序的第 980 个索引键。定位项不晚于这个展示位置时，其可见排名至多也是 980，仍须核对定位项目标。排在后面时从头按本次条件和现权数到定位项，不可见或可见排名超过 980 即拒绝。不会把物理位置或隐藏数返回给用户。精确统计和原恢复首读无此额外查询。不跨请求缓存位置证明、对象或统计。

原首读始终待核优先。单独的待核视图只查活动项，两种视图协商后都回显首读或续读位置，避免丢头与新增登记同时发生时误装首页。线索只提示本窗口已知事项。按号查证、同资源活动项和明确停止均不受查阅条数限制。已结历史不经待核视图找回。查空、失权、过期和丢回执都不能证明原办理已结束。保留原留存和停写查证要求，未建设导出。头及字段见[接入协议](administration.md#授权办理与查证)。

**S4 筛选与精确页。** [独立查询入口](../server/src/main/java/com/platform/reference/administration/GrantHistoryResponse.java)明示模式、位置、页号和条件。[筛选](../server/src/main/java/com/platform/reference/iam/authorization/GrantHistoryFilter.java)取当前允许方向与单选动作的交集，登记日按 TIME-01，含起止日，以次日之前比较，最大日期不计算次日。快速模式先读 21 行，可见不足才按四倍加宽，每段最多 1,024 行。需核对可见顺位时从首段按 1,024 行分段检查，逐段丢弃已检查记录。续页定位须仍在本人、同域、原分组和所选范围，且目标仍可见。

[精确查询](../server/src/main/java/com/platform/reference/iam/authorization/GrantHistoryReader.java)每段在独立的主库短事务中读取最多 1,024 笔，按序核对登记、终态和[目标范围](../server/src/main/java/com/platform/reference/iam/authorization/GrantHistoryAccess.java)。对同一条可见记录流计数并保留最多 20 条本页明细。先结束流水读取事务，再按最多 1,024 个候选主体核保护，角色和权限各按最多 100 个精确键一批。不能用物理偏移跳过尚未核实的目标。页号越界时返回新统计和空明细，不改查其他页。返回前重新核对系统角色、查询涉及的全部允许动作及目录资格，包含空页、末页和越界。错误不返回局部总量。

成立条件是单同步实例、唯一权威主库和无旁路在线写入。[请求协调](../server/src/main/java/com/platform/reference/iam/auth/ManagementRequestFilter.java)在认证前加锁，带认证的管理读用共享锁，业务写排队并在获得独占锁后重验。各自独立的事务不构成联合快照。跨请求不冻结资格或结果，不能外推到进程外写和多副本。交接、结构升级、修复和清理须停写排空。

[查询限时](../server/src/main/java/com/platform/reference/iam/authorization/GrantSearchTimeout.java)适用于管理入口中精确或快速筛选的 `search` 及所有 `history` 读请求，旧版无头续查同样可能回扫。不重定时单号查证或业务写。事务开始前及分段、最终投影等检查点共用 3.5 秒期限，事务资源绑定后按原期限、剩余时间和 1 秒三者取短，退出时清理。驱动执行和清理有时间粒度，排队和网络传输不在计时器内，客户端中断不等于服务端已取消。Web 的 Hikari 默认借用 1,000 毫秒、校验 500 毫秒作用于整个应用，部署前按真实容量核对认证和嵌套借用。

[页面](../web/src/api/grantQuery.ts)复核响应模式、位置、条件、明细、数量与目录投影。主动开窗、查询、重置直接请求精确首页，点击或输入页码只请求该精确页。加载时清除旧统计与目录，统计失败不保留旧明细。正常路径没有模式开关。服务明确暂不可用时可选择逐页查看，不自动改查或扩大范围。未确认范围的旧服务不能替代恢复首读。中断办理自动转入时先定位原申请，主动查阅若与后台核对相遇，等待其结束再查询。未筛选的原快速首读承担启动恢复，筛选或精确页成功不能解除尚未查明的占用。同次读取发现多笔终态，逐号确认后在同一身份和代次内合并刷新。身份、条件或当前操作变化时丢弃迟到结果，停止必须重新定位和确认，已受理项不能承诺撤销。

**ROLE-02 只在已打开的本人列表中辨认人员。** L3 保持 R、T 行和最小回执不变。人员展示使用当前 User 目录，角色和权限仍取登记时的历史快照。页面只在列表 GET 表达[可选的目录偏好](administration.md#授权办理与查证)，不提供待查用户 ID。无偏好不改变原响应。后台恢复检查、单号复查、续页定位和业务写入都不依赖姓名。

1. [办理服务](../server/src/main/java/com/platform/reference/iam/authorization/GrantOperations.java)按原资格和保护规则筛选后，只收集最终可见的至多 20 项，排除定位行与多读的第 21 项。复用初次权限排除明确无目录资格的读取。授予角色仍需要完整人员读取权，解除角色不附加此要求。只在当页确有员工且可读时，以去重的正 ID 调用一次 `UserManagementService.userSummaries`。不查 User 私表，不取人员详情，不逐人降级。
2. [人员投影](../server/src/main/java/com/platform/reference/iam/authorization/GrantHistoryDirectory.java)区分明确缺项、无权和异常。User 先经当前目录策略独立授权，使用独立事务批读。L3 校验返回键、人员和值，不外发状态。返回前复用同一份最新有效权限同时复核整页动作与目录权，任一动作失权拒绝整页。仅目录失权时保留合法记录及 ID。User 拒绝而本地仍允许则按资格故障处理，不能把策略异常记作人员不存在。快速模式没有批读时沿用原核权时点。精确模式仍要在披露数量前执行整组复核。
3. 多次已提交读取不形成跨模块原子快照。系统角色、目标保护与正常变权的并发约束仍以本章的单同步实例和权威主库为限。未覆盖末次检查之后的外部写入。客户替换资格来源须另证事务读取视图、连接和失效语义，见[实证与设计取舍](evidence/role02/README.md)。
4. 页面按完整字符串 ID 在内存装配当前页。开始读取、关闭、身份或已知权限变化时清除目录资料，不用历史响应、按号回执或其他页面补姓名。回访、本页刷新均重新核验。请求乱序以最新世代为准，保持已有恢复和停止确认边界。

**3.3 的影响复算。** 按[冻结的公共契约](evidence/wp05/reliability-stage1/l2.md)由 L3 配置内部批读。每批只批准一次当前身份、全局域、原动作、目标、读取种类、ID 与游标完全匹配的同步请求。外部无批读路由。读路径和写锁内事实回调分离。

- 角色恢复、敏感绑定或目录启停先按原条件确定角色及策略。目录逐页匹配 P2。需扫描时先以 User 空批核准 LIST，再由 [GrantMembers](../server/src/main/java/com/platform/reference/iam/authorization/GrantMembers.java) 按角色反查 P3，归并同一主体的全部来源。每组最多 100 人，P1 对照归属，User 核状态与版本，L3 一次批读主从仓库范围。未配置须主从均空，指定明细逐人多取一项判超限。多角色只对额外来源取 P2，读完当批即归并。同次计算最多额外复用 100 个角色、10,000 条关系。超过复用预算的配置仍完整读取。若仅已知归属就超过 P1 单批 10,000 条则提前中止。
- [GrantFingerprint](../server/src/main/java/com/platform/reference/iam/authorization/GrantFingerprint.java) 按[固定字节约定](evidence/wp05/reliability-stage1/fingerprints.md)顺序写入事实，逐角色保留独立成员摘要。停用人仍计入总人数及版本，新增生效人数按人去重。恢复按敏感交集计数。新核对返回 `fingerprintVersion=grant-account-v4`，相同版本进入前序与登记摘要。NONE 仍为 null，其他类型仍为 64 位小写十六进制。保留历史确认值和仓库范围自身的算法。配置或人员变化时须重新预览，不能代替用户重新签发或沿用旧答案。
- 普通 D 不增加成员扫描。可选影响读取缺证时按未核实处理。独立收权仍走目标与动作资格及实际写锁校验，不以前述全量读取成功为条件。客户切换前应复核关联峰值与角色密度，详见[分步验证](evidence/wp05/reliability-stage3/README.md)。

`PermissionPolicies` 用参数绑定 JDBC 访问两张 L3 自有表。修改同一属性须匹配原值和完整策略行，实际变更与审计同事务，空操作不造流水。目录状态变更仍由 Permission 审计，需要确认的恢复另记 R03 流水。T07 再评估 Audit 整合及 File 头像上传。首版资料编辑在协调范围内核对原资料并从权威快照保留头像。

Review R-02 使用同名 CSRF Cookie 的两个路径完成升级。原 GET 入口只收到一个值时将它写到 /api 并过期 /api/auth 的旧值；同时收到两个值时重新签发一个原值并返回匹配的掩码。含歧义的写请求返回 403。登录、退出及成功刷新处理旧路径清理。浏览器将刷新凭据限定在 /api/auth 下，所有管理及本人写入使用受信 Origin、CSRF Header 和在线 Bearer 身份。

### T05 商品、仓库和组织归属

**入口与职责。** `AccessContextController` 按当前查询动作生成菜单，前端只接受受控路由。创建仓库按钮还看服务端返回的 `canCreateWarehouse`。页面状态仅作交互提示，Controller 限定可提交的字段，Service 每次调用 `ManagementAuthorization.requireAction` 或 `requireAdmin` 取得经授权的可信主体。写响应只返回标识和版本，查看详情须单独通过读取校验。

`ManagementPermissions` 与 V002 同步维护[权限目录](administration.md#权限目录)。`USER_WRITES` 仅描述 5 个账户维护动作。`BUSINESS_WRITES` 包含这 5 项及商品、仓库各 3 项写入，均可配置委派且强制敏感，首版在线启停的 `STATUS_MUTABLE` 与它相同。7 项 `QUERIES` 可扩展敏感保护，新装仅 `user:read` 默认附加敏感，升级后两种读取一次性继承原值并独立维护。10 项 `CORE` 包括组织管理和仓库授权，禁止向普通角色分配，始终强制保护。`PermissionPolicies.load` 读取 28 项完整策略，缺失、未知或格式错误时中止依赖该策略的操作。

**商品与仓库。** [ProductService](../server/src/main/java/com/platform/reference/product/ProductService.java) 以一个商品对应一个库存计量单元。商品按全局动作管理，仓库另查用户范围。`reference_product` 和 `reference_warehouse` 各有自增主键、区分大小写的唯一编码、启停状态、从 1 起的版本及四个创建修改审计字段。插入使用 MyBatis-Plus 原生映射和 L1 `AuditedEntity` 填充，手写更新显式绑定操作人并用 `CURRENT_TIMESTAMP(6)` 维护修改时间。资料更新及实际启停带版本条件，影响行数必须为 1。编码与商品基本单位不进入更新 SQL。停用不释放编码，资料可继续维护。

**以仓库编辑为例。** [WarehouseService](../server/src/main/java/com/platform/reference/warehouse/WarehouseService.java) 校验 `warehouse:update`，按可信主体和目标主键读取获准仓库。列表总数和当前页在同一短 REPEATABLE READ 快照内查询。详情与列表共用 [accessible](../server/src/main/resources/mapper/ReferenceWarehouseMapper.xml) 条件，按查看范围过滤，投影维护范围并结合编辑、启停动作返回逐行资格。编辑选择组织、编辑及启停均须通过对应动作和具体仓库维护资格。写入前锁定本人的授权主行，SQL 再核对主体、两种范围、授权版本及资料版本。未获准与不存在的仓库均拒绝。建档没有现成目标，按下述独立条件判断。

**组织边界。** [OrganizationConfiguration](../server/src/main/java/com/platform/reference/organization/OrganizationConfiguration.java) 将主体目录接到与 Permission 共用的 User 资格读取，只接受当前可信身份和 GLOBAL。组织树需要 `organization:read`，节点变更另需 `organization:manage` 与系统资格。组织写入及其内部审计使用独立 REQUIRES_NEW 事务。停用节点前，L3 检查该节点名下是否仍有启用仓库，SPI 在组织写入和提交前继续复核。Organization 核对启用下级、可能生效的任职、移动目标祖先、环和整棵子树深度。移动不改变仓库的组织标识，也不调整个人授权。

仓库只存公开组织 ID。[WarehouseOrganizations](../server/src/main/java/com/platform/reference/warehouse/WarehouseOrganizations.java) 把仓库内部所需的 READ_UNIT、ANCESTORS 或 TREE 许可限定在一次同步查询，匹配操作者、动作及起始节点，禁止重入，finally 清理。仓库列表和详情提供所属组织 ID 和名称。只有获得创建资格或具体仓库编辑资格才能读取[仓库组织候选](#仓库组织候选)。创建、变更归属和启用时重新核对节点及祖先状态。已停用仓库允许保留失效归属并修改其他资料。组织中心的树深度上限为 64，整树遍历上限为 4096 个节点，超限整体失败。

### WP01 仓库授权与成功审计

2026-12-14 的 **L3-WP01** 更新 T05 单一范围和建仓规则，原结论只适用于当时基线。以下仅对本应用生效。

- **FD01 个人双范围。** 角色提供动作，用户显式持有查看和已有仓库维护范围，后者须包含于前者。每维分别取 NONE、SPECIFIED、ALL。当前仓库资料采用此规则。标准版库存已决定复用，接入时仍核新增动作与存量范围的组合，ALL 不自带库存动作。本模型不能表达全仓资料和局部库存分别查询，也不能给维护与库存调整配置不同的操作范围。不能通过放宽范围交付这些混合职责。
- **FD02 集中建档及治理。** 建档和新建组织选项均要求有效身份、`warehouse:create`、`warehouse:read` 和显式全部查看。建档时还须组织及祖先有效，事务内持有本人范围主行共享锁，不改个人维护范围。资源治理另需有效系统角色、`warehouse:scope:manage` 和显式全部查看，不依赖编辑、启停或维护范围。两类资格相互独立。
- **FD03 按批准补充执行双轨交付。** 新装直接使用完整双范围结构。标准 T05 存量库按[独立升级指南](../sql/upgrade/README.md)停写、备份后执行一次增量 SQL，不重跑初始化。原模式和集合等值转入两维，已有版本加一，原无记录仍为双 NONE、版本 0。升级回执列出潜在维护范围和因缺查询动作而失去建档资格的用户，恢复或重新授权时按实际职责核对。无在线兼容旧写协议，切换后旧客户端、旧预览必须刷新。

**读取与保护。** 授权页的读取、预览与保存均需仓库资料读取资格，目标账户另由 User 授权。禁止自授、普通管理入口更改系统账户。停用账户仅可收缩或撤销，恢复后按当前有效动作和保留范围判断。只有同时具备仓库授权管理、全仓查看及相应关系和目录读取资格的经办人可获完整跨角色提示。分配与撤销、共享角色绑定与解绑、角色和可管理权限启停、账户恢复按其他有效来源复核建档影响，区分新增动作、仍有效动作和办理后覆盖的范围。人数按不同动作独立统计。核对条件不足时提示转办，必要校验失败时中止。普通撤销或恢复的提示不锁定结果，提交仍依原动作和目标保护重新授权。

1. **加载并校验。** [WarehouseScopeStore](../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeStore.java) 只读取 L3 表，主表保留 read_mode、write_mode、version。查看为指定时，明细列出全部可见仓库，can_write=1 表示该仓也允许维护。查看为全部且维护为指定时只存可维护明细。其余组合无明细。指定集按编号去重检查并升序排列，最多 100 个真实仓库。单次取至多 101 行识别超限。缺主行且无明细视为未授权。非法组合、孤儿、未知仓库及空指定集等均中止，不猜测有效范围。
2. **核对风险。** [WarehouseScopeService](../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeService.java) 在预览与保存时分别检查动作、本人全仓查看、目标保护、原版本及两套新范围。摘要绑定操作者、目标、账户状态与资格版本、前后两维完整名单、角色和权限配置、启停、策略及确认要求。任一维扩大到 ALL，或有敏感配置且任一维新增资源时须勾选。停用关系仍参与风险核对。等量换仓和指定全选改全部均属扩大，另一维的收缩不能抵消。
3. **更新与撤销。** 保存时锁定操作者具有全仓查看资格的主行。首次配置用主键防止重复插入，后续按版本更新，替换明细并核对行数。撤权保留双 NONE 行及递增后的版本，清空明细。没有变化时保留版本，不写审计。新旧范围相同但版本过期也拒绝保存。
4. **共同提交。** 同一主库和 Spring JDBC 事务管理器下，`WarehouseScopeStore` 用参数化 JDBC 修改应用表，`AuditRecorderService.record` 以 REQUIRED 追加 SUCCESS。[审计授权 SPI](../server/src/main/java/com/platform/reference/iam/authorization/WarehouseAuditAuthorizationExtServiceImpl.java) 核对当前事务、GLOBAL、可信 JWT 主体、管理资格和同步调用中完整的预期命令。模块为 `warehouse`，动作为 `scope.change`，资源为 `user` 及实际目标 ID。事件时间和操作人由 Audit 生成。追加失败会使范围和明细共同回滚，拒绝独立追加及查询。

Audit 详情上限为 32 项、单值 512 个 Unicode 字符、紧凑 JSON 共 8192 个 UTF-8 字节。新格式 2 合并保存两套范围快照。前后分别每组至多 24 个仓库，最多各 5 组。Q 前缀表示仅查看，W 表示包含指定维护，按模式还原全部与无范围。每个 19 位 ID 加标志和分隔后整组最长 503 字符。含模式、版本、确认、格式、摘要及敏感动作最多 20 项。超限拒绝，不截断。历史单范围事件不回填，详见[核对说明](t04-deployment.md#4-撤回部署身份与正常运行)。

**并发和成本。** 组织状态与仓库归属的跨事务约束依赖现有单实例同步请求协调，进程外写入不受保护。[仓库列表](../server/src/main/java/com/platform/reference/warehouse/WarehouseOrganizations.java)在业务可见范围确定后只取当页组织键，去重并按 100 分批向 Organization 读取名称。查询前与返回前分别核对当次用途、当前操作者、本域及完整有序键。停用组织仍显示名称，缺项或未完成双阶段策略时整页失败。单笔详情和变更继续检查实际节点与祖先，每次生成仓库组织候选由服务端内部读取一次完整组织树。角色恢复和敏感绑定扫描相关账户及关系，计算成员摘要时额外读取每名受影响者的范围版本。组织及资格检查的独立事务还需预留额外连接。T06 需用实际库存负载复核锁粒度、查询次数和连接池，仓库资料的串行写入不能证明库存并发正确。

后续若接入库存批量操作，须检查每个目标。附件须按绑定的调整记录反查仓库，审计详情按事件实际资源判断。审计列表只接受能证明全部匹配事件及总数均可见的过滤条件，无法用公开查询表达安全范围时拒绝该查询。

## 数据、迁移与事务

**TIME-01 部署时间契约。** 开户、Web 和读写同一数据库的其他应用使用与部署及运行会话相符的 JVM 默认时区。开户工具仅传递父进程有效时区。新装由 `sql/initialization/` 的 V002 生成当地审计时间，初始化和策略变更均用 `CURRENT_TIMESTAMP(6)`，同事务流水复制该值，授权确认同样取会话当地时间。V001 各表的 DATETIME(6) 遵循同一约定。绝对到期、密钥截止及浏览器令牌时间保持 Instant 或 Epoch 语义。已有数据库的时间解释和执行记录不变，切换需按真实数据另行设计。详见[部署时间约定](getting-started.md#部署时间约定)。

以下保留 T03-P01 的历史决策 MD01–MD09。R02 替代其中的 L3 执行器。现行 SQL 交付、版本和清单按 [SQL02](../../global-specification/engineering/sql-management.md) 执行。

| 编号 | 已批准决策 |
| --- | --- |
| MD01、MD02 | 执行器按通用契约运行。每个模块随原始制品交付自己的迁移描述。 |
| MD03、MD04 | 公共目录、历史、锁使用约定。构建从制品生成候选，由研发审核并显式接受锁定计划。 |
| MD05、MD06 | 延续 Flyway、部署锁、预检、交付包与离线导出；本阶段使用有限声明式字段，无迁移 SPI 或可执行规则。 |
| MD07、MD08 | 平台首先登记 User、Auth。客户自有 SQL 通过相同的制品与描述契约接入。 |
| MD09 | P01 独立实施和验收，T03 业务代码仍需另行授权。 |

L3 现有 8 张表，含商品、仓库、两张范围表、三张管理策略及流水表和一张 `reference_grant_operation` 登记表。库存余额、变更及其业务关联留待后续。L3 可保存公开的主体、组织等标识，通过所有者的 API 获取资料。每个能力拥有其业务表和版本化 SQL，部署方独立记录变更历史。业务运行禁止跨能力直接 SQL、内部 Mapper 和绑定 L2 内部表的物理外键。

**研发阶段初始化。** SQL Exporter 用 `install` 从五项能力制品提取各自最终版，应用另用 V001 完整建表。已有库按[上次成功清单](getting-started.md#客户这次要执行什么)升级。按[新装流程](t04-deployment.md)一次申请并分权创建 bootstrap、runtime 两个数据库账号。非 Web 的 `BootstrapCommand` 使用 bootstrap，强制关闭 Auth、Permission、Organization 和 Audit，由 User 服务独立提交开户。仅在全新数据库、应用未启动的独占部署窗口，获批 DBA 直接执行 V002，读取门闩、账户及凭据归属，在同库事务内写入 Permission 目录和系统授权、初始化 L3 默认策略和首账户查看与维护 ALL/ALL。核验后锁定 bootstrap，收回临时权限，runtime 不具备部署权限。最新初始化和指定基线的升级 SQL 分开交付。已正式发布的迁移原件保持冻结。

**持久化访问。** 商品和仓库使用 [L1 逻辑删除机制与共用规则](../../global-specification/development/logical-deletion.md)。启停仍是单独的业务操作，当前不提供删除。手写 SQL 过滤原记录，指定仓库失效时完整保留原范围明细并拒绝本次治理。首账户门闩保留首次开户事实，首次授权核对未删除的实际账户和凭据。

**R01 资源交付契约。** 负责人批准优先按客户应用实际 Maven 装配提取 SQL。单一配置指定目标 POM、模块与输出目录。应用自有资源及运行依赖中的迁移描述决定资源归属，全部已装配模块须与选择一致。导出时校验依赖、重复模块、未声明资源与对象所有权，按模块依赖及数值版本整理原始 SQL，同时生成执行说明、来源清单及 SHA-256。研发人员发布新增版本时更新对应制品即可重新导出，正式 SQL 导出无需候选锁或人工批准锁。SQL02 升级按客户[最后成功清单](getting-started.md#客户这次要执行什么)筛选已有模块增量。首次增装由交付人员确认后选用完整 SQL。客户自有变更单独配套，DBA 审核执行。[独立工具指南](../../platform-sql-exporter/README.md)

**R02 现行工程边界（SE01–SE08）。** `platform-parent` 提供通用能力与随制品发布的资源所有权声明。`platform-reference-app` 维护客户应用、业务资源与认证接线。`platform-sql-exporter` 是独立研发交付工具，使用 Shell、Python、Maven CLI 和 Properties，按客户 POM 提取 SQL。工具不加入平台 reactor，客户运行不依赖工具。R02 移除了 L3 的 P01 执行器、批准锁、数据库指纹预检和重复导出实现。数据库部署与版本记录由部署方负责。L3-T03-R03 的 DM01–DM10 将八项 L2 运行就绪条件与部署工具解耦。User/Auth 使用业务表和约束校验，数据库版本审批、执行记录及升级验收由部署方管理。启动校验只覆盖当前能力所需前提。[参考应用启动条件](getting-started.md#4-核对参考应用的数据库就绪条件)

| 已核对的默认实现 | 对业务编排的影响 |
| --- | --- |
| Auth 生命周期写入经 `AuthStore` 使用 REQUIRES_NEW | 已提交的新会话或撤销不随外层回滚。根据权威会话状态处理失败，不能自动重放刷新。 |
| Organization 经 `OrganizationStore` 在独立写事务中提交业务变更和内部成功审计 | 将开户、授予角色、组织任职拆成可识别的管理步骤。任职失败时核对已提交的账户与授权，再以当前权限补做或显式收回。 |
| File 上传在调用方事务外，含独立短事务及外部存储；绑定和逻辑删除可加入同主库 REQUIRED | 先取得临时文件，再于库存事务中校验用途、归属并绑定。业务回滚后仍可能有已上传的临时文件，由既有到期及维护流程处理。写入结果未知按回执核对，不能仅凭对象存在推断可用。 |
| Audit 的 SUCCESS 追加使用 REQUIRED；FAILURE、DENIED 要求原事务及同步已结束 | 必记成功审计失败须回滚库存。需要记录拒绝或失败时在原事务结束后另行追加，保留原错误。取得事件 ID 不能证明业务已经提交。 |

**库存调整的提交单位**包括余额、不可重复的变更记录、选用的凭证绑定及必记成功审计。组合写入要求同一固定主数据源、匹配的 Spring JDBC 事务管理器和参与事务的 MyBatis 会话，在真正的外层业务事务内完成。必需写入失败应传播并回滚，以实库核对所有终态；外部文件写入不在这个提交单位中。独立快照读和嵌套事务的额外连接须计入容量评估。

T06 选择数据库条件更新、行锁或版本检查，并处理并发首次建余额、数量越界和冲突。验收检查同商品同仓并发扣减后余额非负、增量无丢失、记录之和可核对。幂等操作标识有明确作用域，数据库约束与业务事务共同保证唯一效果。同标识同内容的重试须重新鉴权后才可读取已有结果，同标识不同内容拒绝；网络超时不能作为再次扣减的依据。数据模型与[锁顺序](../库存专项需求/技术设计/inventory-data.md#锁序与版本)、[防重和中断](../库存专项需求/技术设计/inventory-actions.md#幂等与中断)见库存[详细设计评审稿](../库存专项需求/技术设计/inventory-detail.md)，逐动作防重手段待重评，原验收要求不变。

## 浏览器协议、部署与交付

L3 定义 HTTP DTO 和输入限制。业务 ID 在浏览器侧使用字符串；普通 Java Long 默认仍为数字，DTO 可显式用字符串或在合适属性使用 `@JsonLongId`，以实际序列化验证。绝对时间采用 UTC、ISO 8601 表达，展示时转换。分页从 1 开始，限制页大小，列表与总数均在获准范围内。L1 Web 对适用 JSON 返回 `ApiResult`，下载保留受保护的流协议。错误按稳定编码、HTTP 状态及 traceId 处理；区分 401 未认证、403 动作拒绝、不可见资源与缺失的统一响应、输入无效、业务或版本冲突及依赖故障。详细映射随入口验证，响应不得含 SQL、内部路径或凭据。

前端采用 pure-admin-thin 非国际化精简版，在客户端保留上游许可，固定上游提交、Node 与包管理器版本及锁文件。复用布局、导航、表格和表单，不引入模板的平行后端、通用 UI 框架、低代码或微前端。

**工作台与身份**　工作台、侧栏和已打开的页面只使用受控路由。商品和仓库在获准菜单中独立展示，没有获准子项时不保留系统管理分组。身份栏保留唯一用户名，列表按字符串账户 ID 标识本人。只有同一会话下、账户和提交值均匹配的资料回执才能更新本页昵称。跨标签页只通知登录世代，各页独立读取本人身份并丢弃过期响应。通知失败时由使用者刷新核对。没有新增目录字段、权限码或身份持久化。

**读取中断**　普通读取发生可恢复的网络或服务故障时先停访，清除业务视图。只在可核验的原登录世代内提供手动恢复，沿用 Cookie 互斥与轮换，确认账户和最新权限后从工作台重新进入。失效、换号或轮换结果不明时不能用此入口继续。页面按发送阶段区分未发出、拒绝、已确认保存与结果待核对，不自动重放写入。授权登记及终态仍走原查证协议。见[现有功能人工复验](evidence/ux-review/manual.md)。

首版以同源入口提供前端与 API，后端单实例连接 MySQL。File 本地目录采用专用私有持久卷，要求受信路径、POSIX 权限、文件锁、硬链接及目录同步；不得映射为静态目录或写在容器临时层。备份与恢复要协调数据库、文件对象、目录身份和挂载配置。多实例共享存储、对象存储及 Redis、MQ、网关、注册配置中心、Kubernetes 待有需求再独立评估。T08 验证独立构建、部署、升级、故障恢复及业务闭环。应用部署、源码、Maven 制品及混合交付保留为合同选择，正式发布另行授权，商业化基础设施继续暂缓。

## 复用评估与核对入口

菜单、仓库授权、库存规则、HTTP DTO、Cookie 和各授权 SPI 实现归 L3。平台已承诺的行为出现偏差时，按[研发规范](../AGENTS.md#git签核与回流)提交复现和影响。对能力缺口，比较现有公开接口、成熟组件、L3 自行处理与平台增强的适用范围。说明其他客户可以复用的部分，计入重复接线、裁剪、兼容升级及故障恢复的成本。经负责人单独批准后，平台验证并提供可追溯制品，L3 用同批制品复验原业务。

### 重要限制与重评条件

下表列出当前做法的适用范围和复评建议。候选方案不代表已有公共契约或实施授权，任务安排见[研发路线](roadmap.md)。[原 WP05 规模对照](evidence/wp05/stage5/cost.md)已观测到大角色提交超过页面等待时间。结果限对应样本及运行环境。

| 实践与责任 | 采用现有做法的依据及交付局限 | 可选方案、暂缓原因与重评节点 |
| --- | --- | --- |
| 用户查找 · User 与 L3 | 用户管理支持名称、精确 ID 和状态交集查询，按当前资格在原行办理。 | 目录和原完整列表取页后各自复核读取权。纯检索不读目标配置。可办理页按实际账户 ID 分批读取 P1，去重后按需用 P2 核对已配置权限，保留停用关系、系统角色保护和完整性检查。角色敏感性只在本页复用。摘要投影保持四列。单笔读取、提交和锁内核对独立执行。 |
| [权限目录](#wp03-权限配置与组织选择) · Permission 与 L3 | 浏览器汇总小目录的分页结果，便于跨页查找和纠正误授。分页无一致快照，超过 100 项后停止全目录检索和统计。 | [WP03](evidence/wp03/README.md) 的超限结果来自受控样本，尚缺大目录的实际使用依据。扩展目录、复用同类检索或承诺全目录查找前，评估由 Permission 在授权范围内按条件分页和查询绑定。展示分组和委派提示留在 L3。 |
| [角色成员核对](#菜单管理授权与仓库范围) · Permission、User 与 L3 | 原 WP05 及 WP05R 3.2 的账户分页扫描仅作成本对照。[3.3 及后续](evidence/wp05/reliability-stage3/README.md)按角色取成员，分批核对配置关系和用户资格，保留停用关系与完整性检查。 | L3 根据完整结果计算实际生效、仓库影响与确认。角色密度、成员数和重复读取仍影响耗时。按[实测条件](evidence/ux-r3/performance.md)核对规模，样本结果不外推至客户环境。 |
| [组织名称与归属候选](#仓库组织候选) · Organization 与 L3 | 按本页精确键批量取名，归属候选仍需合法路径与完整性保护。 | [组织管理检索](#组织与角色检索)复用已有完整树，按层分块减少多父节点往返。超出完整树边界时按业务需要再评估检索能力。仓库可选范围由 L3 决定。 |
| [同步请求协调](#菜单管理授权与仓库范围) · L3 | 单实例同步入口协调资格和写入，慢请求可能阻塞其他办理，无法覆盖进程外写入。 | 现有仓库资料操作缺少库存并发负载依据。T06 按实际负载复核锁等待、查询次数与连接池。若需多实例或异步写入，先评估由数据所有者提供的事务与并发保障，不能沿用单进程假设。 |
| [组织候选版本配套](#仓库组织候选) · L3 | 新前端需要父节点标识才能校验树结构。旧响应缺字段时拒绝选择，当前按配套版本升级与回退。 | 当前部署停服升级，不承诺混用版本。客户要求分批升级前，评估响应兼容与发布顺序，不能将缺失的父节点标识推断为根节点。 |

目录汇总上限属于浏览器策略。[个人指定仓库数量](#wp01-仓库授权与成功审计)受业务授权和审计表达约束，组织树深度与遍历上限用于完整性保护。评估扩容时分别核对这些边界，不能统一提高数值或截断结果。

### 平台资料核对

复核时在与所消费制品对应的 **platform-parent** 修订中查阅下列入口，路径均相对该仓库根。夹具用于对照平台契约，其测试身份、策略和表不属于参考应用。

| 事实 | 正式文档与源码入口 |
| --- | --- |
| POM、接入及受支持行为 | `pom.xml`、`platform-bom/pom.xml`、`docs/architecture/public-contracts.md`、`docs/guides/getting-started.md`、`docs/guides/maven-delivery.md` |
| 身份建立与精确委派 | `docs/guides/l2/iam-integration.md`、`tools/iam/customer` 的 AccountAdapters、FirstPartySecurity、PermissionAdapters；各能力 API 的 service、spi 及 L1 FrameworkSecurityAutoConfiguration |
| 同源写入、独立读取与恢复 | `docs/guides/l2/` 的 auth、organization、file、audit 指南；对应 Starter 的 AuthStore、OrganizationStore、FileRuntimeConfiguration、AuditRuntimeConfiguration；`tools/file/customer` 的 BusinessChecks、`tools/audit/customer` 的 PriceChanges |
| 浏览器契约与迁移 | `docs/guides/l1/` 的 security、web、jackson 指南，`docs/guides/l2/development.md` 及各能力随制品交付的版本化 SQL |

## WP02 错误提示与办理结果

应用在原有控制器和安全链上解释平台错误。登录格式可说明具体输入限制，登录拒绝统一处理。在线认证依赖故障保留 503，不复用错密提示。管理接口直接存储和事务异常由 `AdministrationWebAdvice` 保留受限原因并返回 `REFERENCE_STORAGE_FAILURE` / 503。按请求编号找 `entry=控制器.方法`，不能从 503 推断写入已回滚。Permission 自身的存储故障仍使用原码。获准查询且确定商品缺失时返回 `CORE_NOT_FOUND` / 404，更新零行仍检查并发冲突。仓库不可见与缺失继续统一拒绝。既有 `REFERENCE_POLICY_CONFLICT`、`REFERENCE_SCOPE_INVALID`、版本及风险确认继续有效。

浏览器只按当前请求的阶段、动作、状态、媒体类型、代码和可信文案判断。普通输入直接说明字段或规则。技术支持优先使用响应头 `X-Request-Id` 及响应体 `traceId`，两者不同则保留两者，缺号时记录操作与时间。前置拒绝时目标未提交。已尝试发送但没有合约回执时先核对业务记录，禁止自动重提。写入已确认但刷新失败时保留已确认事实，失权、换号或退出时清理旧身份内容。当前查询结果不能反推原请求的提交情况。具体动作见[逐项契约](evidence/wp02/README.md#办理结果)。

产品、仓库、授权范围和权限策略仅在实际变化并收到事务确认后记成功。应用不复制全部授权关系或持久化审计。首次开户的机器回执与阶段诊断独立，参见[工具指南](../bootstrap-tool/README.md)。部署检查请求追踪时使用[平台日志指南](../../platform-parent/docs/guides/l1/log.md#85-现场排查)的具体 Logger，勿给凭据、审计 Mapper 或整包启用 DEBUG 或 TRACE。

## 组织与角色检索

组织管理沿用原管理树授权，在通过结构校验的同一批节点上建立路径和父级索引。64 层、4096 节点的限制不变，结构异常时整体拒绝。查询、定位、返回均在浏览器内完成。写后依最新树按字符串 ID 重建定位。仓库候选只有授权范围内的路径，不能补充管理树。

角色列表将已提交的条件和页参数传给服务。无条件调用原 `roles`，有条件调用 [PermissionManagementService.searchRoles](../../platform-parent/docs/guides/l2/permission.md)，服务端固定 GLOBAL。Permission 保留 LIST_ROLES 校验，在一个可重复读快照中对同一作用域和条件计数、取页。不同请求间角色可能变化。包含匹配可能扫描作用域内的记录，实际成本须按客户数据量和执行计划评估。成员关系、权限绑定及敏感授权影响不使用角色列表筛选条件。

个人分配窗口在具备角色目录读取资格且可新增分配时复用相同检索，两个入口分别保存草稿、已提交条件和页码。独立读取该人的原分配，筛选只改变候选。停用账户不请求候选，允许按原资格核对及解除。预览或提交时若服务确认目标已停用，重新核对目标与原关系。角色来源和仓库范围仍分别核实，[按人员综合查看权限](roadmap.md#ux10-和-ux15-人员综合权限评估)待后续评估。

同一 SNAPSHOT 可能有不同内容。接入或升级须核对平台 API、默认实现、服务实际打包和[验证批次](evidence/search/README.md)。自定义管理实现应先证明支持非空查询。先更新服务，再启用页面。回退时反向操作或成套恢复，原有无条件请求保持兼容。无需更改表结构或权限编码。

## WP03 权限配置与组织选择

**目录与策略。** [权限展示映射](../web/src/api/permissionDirectory.ts)按用户、角色、权限、组织、商品、仓库管理归类，依次为 8、6、3、2、4、5 项。按用途分为进入与查询 7 项、业务操作 11 项、系统管理 10 项。前端遇到获准返回但尚未分类的编码时归入「其他权限」。分类只服务于展示和查找。功能状态、允许分配和账户保护是[全局策略](administration.md#权限目录)，每项操作都要求对应可变标志和管理动作，服务端继续校验管理资格及策略约束。

浏览器按每页 20 项读取获准目录，最多汇总 5 页。核对页码、页大小、总数、实际条数和 ID、编码唯一性后才开放全目录查找。分页读取不提供事务快照，检测到不一致时丢弃本批结果并提示重读。超过 100 项时只请求指定页，暂停全目录搜索和统计。角色清单仍可搜索完整绑定和当前页候选。这是浏览器汇总上限，不改变服务端策略校验范围。

**分别鉴权。** 角色资料和权限目录分别要求 `role:read` 和 `permission:read`。读取角色绑定、个人角色分别要求合法目标和 `canManage(ROLE_PERMISSIONS)`、`canManage(USER_ROLES)`，即有效系统管理资格及对应的 `role:permission:manage`、`user:role:manage` 动作。查询目录不能推导出关系读取权。

个人角色分配只调整目标账户的角色关系。角色职责沿用人工填写的 `description`。展开「查看配置」时才为该角色读取实际绑定，无需附加权限目录请求。摘要包含停用绑定，不能据此判断员工的全部有效动作或个人仓库范围。摘要不可用时，身份和办理资格仍有效的经办人可按原流程分配角色，强制预览和确认照常执行。

**配置与提交。** 创建普通角色后，有权人员可凭成功回执中的 ID 继续配置。[角色清单](../web/src/views/admin/RolePermissions.vue)重新核对目标角色及其绑定，再按资格读取候选。系统管理角色只读。普通角色按 ID 合并绑定与候选，支持[三种视图及跨模块核对](administration.md#核对角色权限)。用户、商品、仓库业务操作缺少本角色查询入口时只提示核对，不自动添加。角色、权限和个人仓库范围继续各自办理。

每次授予或解除只提交一项关系。沿用原有影响预览、风险确认和冲突复核，布尔回执区分实际变更与未变化。写入已确认但刷新失败、提交结果未知分别按 WP02 处理，不自动重提。没有批量提交、自动补偿或跨请求的统一权限快照。

**读取失效。** 页面按当前身份、目标、读取资格和请求批次接收数据，关闭或切换后丢弃迟到结果，不跨登录持久化目录或摘要。读取失败不能当作空集合。目录不可用时保留独立核实的关系，在目标和资格仍有效时可按原规则单项解除。绑定和目录出现身份或策略冲突时暂停合并和变更，请经办人重读。普通 GET 断网、服务端故障或认证无法核实时仍优先执行 WP02 安全停访，目录和可选摘要没有新增回执保留例外。

### 仓库组织候选

`GET /api/admin/warehouses/organizations` 未传 `warehouseId` 时要求 `warehouse:create`、`warehouse:read` 及显式全部仓库查看范围。传入时核对 `warehouse:update` 及该仓维护资格。只读详情不加载候选。仓库经办人不因此获得 `organization:read`，浏览器无需另取完整组织树或逐节点查询。

[WarehouseDtos.Choice](../server/src/main/java/com/platform/reference/warehouse/WarehouseDtos.java) 每项仅返回 `id`、`code`、`name`、`parentId`。ID 均为正整数 Long 的十进制字符串。根显式返回 `parentId: null`，非根指向同批另一有效节点。沿用 `effectiveChoices` 按层筛选，只有启用且全部祖先有效的组织入选，候选集合和原顺序不变。新增披露限于同批父子关系，不提供组织说明、岗位、任职、停用节点或批外父节点。

[组织选择组件](../web/src/views/admin/OrganizationSelect.vue)复用树形展示与路径搜索。组织管理从已获准的组织树选上级，移动时排除自身及整棵子树。仓库只从专用候选中选择归属。[解码和建树](../web/src/api/catalog.ts)遇到非法或重复 ID、缺失父节点、自引用、环、超过 64 层或 4096 节点时整批拒绝。路径按本次读取生成，提交原字符串 ID，不增加路径版本或锁。

只有成功核对整批候选后才能判断原归属失效。已停用仓库可保留原失效归属，不能将其重新列为候选。刷新后新选项失效时保留其他草稿并要求重选。旧前端读取原三字段时可忽略新增字段。新前端拒绝缺少 `parentId` 的旧响应，不把缺失字段当作根。前后端按配套版本交付和回退。
