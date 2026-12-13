# L3-T05 商品、仓库及资源授权技术验收

**技术验收 PASS，T05-A01–A20 全部通过。** 第一版建设已完成，等待负责人复核与联合人工部署，未办理正式关闭。

2026-12-13，单企业 GLOBAL、单实例同步 Web、同一 MySQL 主库、全新数据库。负责人确认二次优化设计 D01–D23 并授权本轮建设。初判 V3，授权、可信身份、版本并发和必要审计存在跨能力影响。最终范围仍为客户应用接入，平台仅同步跨层状态，终判 V3。

## 成果及复核入口

首账户从“系统管理”建立组织、商品与两座仓库，给两个普通账户分配同一个角色，再在“用户管理 → 仓库授权”分别选仓。用普通账户核对各自列表、总数和详情。编辑授权后回到原会话刷新，即可观察权限变化。完整步骤及接口见[管理手册](../../administration.md)，接入方式见[架构与事务](../../architecture.md#t05-商品仓库和组织归属)，新装见[接入指南](../../getting-started.md)和[部署分权](../../t04-deployment.md)。

可直接移用到客户项目的做法包括按业务划分 Controller、DTO、Service、Mapper，按查询动作生成受控菜单，用可信主体限制 SQL，分离资料写入与授权变更，以及用公开 SPI 把一次必要的内部读取或成功审计限制在当前操作。参考代码覆盖了实际故障与恢复。库存调整、幂等、凭证及通用权限引擎均不在本轮。

### 开工基线与差异

三仓开工时工作区、暂存区和非忽略新增文件均为空。工程规范目录 engineering-assets 不属于 Git 仓库。执行全局和工程 AGENTS，采用 1.0.0 的 engineering-verification（EV01–04）、java-development-standards（JD01–09）、shell-development-standards（SH01–03），表单依照 Spreadsheets 工作流核对。

| 工程 | 分支与 HEAD | 本轮修改 |
| --- | --- | --- |
| platform-reference-app | dev · `f6b8e6b8ef7cac2829eb89d535d9d618f52f63cd` | server、web、sql、ops/verification、两份 README、使用与设计文档、状态路线、表单及本目录 |
| platform-parent | prod-L2-20261202 · `f4d1b90d81bc8999b8ec04f81179db70914f7d81` | 仅 docs/governance/status.md 和 l2-roadmap.md 更新 SQL 成果复核、Checklist 与 T05 授权状态 |
| platform-sql-exporter | main · `a6bf5f9379fd8bc3c61382a5928372d0ae72e9cb` | 未改，直接使用正式入口 |

旧版 V001、V002 和 Checklist 均可从 L3 开工 HEAD 只读恢复。原 SHA-256 依次为 `b3d6c239abdf446af1b73f373ce82a229a24bb3a0a7c31f400ec0a974269361c`、`dc9e488d6b04b0a1f1723c0cc450425c57ba7fd0e72502b623655acc040efb30`、`77f8a928fcb133667a01c10c2a9a857c341f5b8429bf8eae0d9a0952a74d7586`。本轮摘要见[制品索引](artifacts.sha256)。未增加迁移版本或修改历史验收结论。

### 实现与授权边界

- **D01–D05、D17–D18、D21**　新增组织管理、商品管理、仓库管理三个 Vue 页面，沿用 Pure Admin Thin、Element Plus、分页请求和权限按钮。组织写入通过 OrganizationManagementService 的 REQUIRES_NEW 事务独立提交，组织树、节点和祖先读取走 OrganizationQueryService。OrganizationSubjectDirectoryAdapterService 复用 User 资格适配。OrganizationAuthorizationExtService 在写入和复核时限制节点操作。仓库内部查名称限已获准的节点，创建或有权编辑时只返回有效组织的标识、编码和名称。无岗位及任职管理入口。
- **D06–D12**　[最终结构](../../../sql/initialization/V001__create_reference_tables.sql)保留三张策略和确认表。reference_product、reference_warehouse 各用自增主键、大小写敏感的唯一编码、启停状态、版本与审计列。单层商品基本单位固定，仓库只存 Organization 公开标识。无物理删除。reference_warehouse_scope 以用户 ID 为主键，撤权保留版本。reference_warehouse_scope_item 用主体和仓库组合主键，两个外键均仅指向 L3。指定集合不得为空，缺记录等价于 NONE。ALL 由明确授权产生。为防止超范围委派，首版把资源管理限于有该核心动作且本人持有 ALL 的系统管理员，拒绝本人和系统账户作为目标。
- **D08–D10、D19**　在线 Auth → L1 OperatorContext → 当前 Permission → [仓库 Service](../../../server/src/main/java/com/platform/reference/warehouse/WarehouseService.java) → [共用 EXISTS](../../../server/src/main/resources/mapper/ReferenceWarehouseMapper.xml) → 业务状态和版本 → 条件写入。分页与计数共用短快照。仓库创建锁定显式 ALL，编辑、启停在 UPDATE 再查目标范围。组织停用与仓库启用互斥，停用仓库不清除资料与授权。
- **D13–D16**　[范围预览和保存](../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeService.java)核对可信操作者、目标资格、版本、原始与新集合、角色、权限及策略。扩大持敏感权限者范围或改为 ALL 必须勾选，普通指定、缩减和撤销采用普通确认。停用配置计入保护。反向赋角色时 R03 摘要包含受影响账户的仓库范围模式与版本。重复提交相同范围不增版本、不写审计。确认不证明凭据安全，已有密码或有效会话可能获得新增能力。
- **27 项策略**　[目录与默认值](../../administration.md#权限目录)包括 6 项查询、11 项普通写入、10 项核心动作。查询可追加敏感保护，普通写入强制敏感且允许在线启停，其中 5 项 USER_WRITES 单独用于账户维护，另有商品和仓库各 3 项。两类共 17 项默认可分配。核心动作包括组织管理、仓库授权，强制敏感、不可委派或在线停用。原系统角色单项恢复例外仍限定在 R03 回调。
- **D20、D22–D23**　五个 Starter 的 V1 依次建 3、4、6、5、1 张表。加 V001 七张，共 26 张。非 Web 开户新增关闭 `platform.organization.enabled` 与 `platform.capability.audit.enabled`，开户账号仍只操作 User 三表。[V002](../../../sql/initialization/V002__init_system_permissions.sql)在独占窗口按实际门闩和动态 ID 依次写入 27、1、27、1、27、1 行，首账户为显式 ALL、版本 1，明细为空。执行时间按 TIME-01，未引入旧库覆盖、临时表、固定主体或样例数据。

## 专项矩阵

下表的 B 为最终 business 实库 HTTP 和数据库终态，M 为 matrix 新装及故障，R 为原管理授权回归和显式 IT，C 为 Chrome 生产构建，J 为双 JDK 构建与契约测试。具体入口见[执行与复验](#执行与复验)。

| 编号 | 结果 | 实测与证据 |
| --- | --- | --- |
| T05-A01 | PASS | J、M、B。独立 Boot POM 导入原 BOM，新增 Organization、Audit 两个既有 Starter。20 个平台运行 JAR 与隔离仓库逐字节一致。平台源码、版本和 API/SPI 无改动。 |
| T05-A02 | PASS | B、C。组织新增、编辑、移动、启停，移动后仓库解析出正确名称。普通仓库用户直接查树 403，授权仓库可见所属名称，有权编辑才可读取最小选项。 |
| T05-A03 | PASS | B、C。商品正常创建、筛选、分页、详情、编辑、停用后查询和清空说明，再启用。空单位和非法编码拒绝。 |
| T05-A04 | PASS | B、M。重复编码 409，附加编码或单位拒绝，运行账号越列更新拒绝。相同版本并发 PUT 分别 409、200，终态为成功一方且版本仅增一。 |
| T05-A05 | PASS | B、C。仓库新增、查询、详情、资料修改、改归属、启停。停用仍能查询与维护，授权未丢失。同版本 PUT 为 200、409。 |
| T05-A06 | PASS | B。重码、失效归属、移动至停用节点、停用受约束节点均 409。仓库启用与所属组织停用并发为 200、409，终态仓库及组织均启用。首轮也出现相反的合法提交次序。 |
| T05-A07 | PASS | B、J。缺记录为 NONE v0，空指定、重复或不合法标识拒绝。ALL 和撤销无参与授权的明细。撤销保留版本，旧表单无法覆盖。 |
| T05-A08 | PASS | B。选全现有仓库的账户创建新仓 403，显式 ALL 的持权账户新增成功。前者查新仓 403，后者立即可见。 |
| T05-A09 | PASS | B。有动作无范围时列表为空，有范围无动作时直接访问 403，二者齐备才可用。只读 ALL 无权新增。去掉系统账户 ALL 后新增和授权均 403，入口收起，恢复后原会话可用。 |
| T05-A10 | PASS | B。相同角色各见一座不同仓库，尾页为空但总数仍为 1。对 101 座中的 100 座授权后第二页精确命中 50 条及相同总数，另一座不可见。 |
| T05-A11 | PASS | B。越权详情、编辑、启停、选项均 403。附加自报主体 400。列表、查询条件和直接请求均验证。 |
| T05-A12 | PASS | B、R。普通账户自授及向他人委派、修改系统目标、委派核心动作及解除其保护均失败。运维重置受保护账户密码和停用均 403。 |
| T05-A13 | PASS | B。在隔离库由验证夹具建立有效任职，核对任职和组织移动均不增加范围。赋角不会补范围。应用无任职写权限。 |
| T05-A14 | PASS | B、C。原令牌感知范围、角色、动作及目录撤销和恢复，账户停用后原会话 401，恢复账户仍须重新登录。 |
| T05-A15 | PASS | B、R。并发首次授权 200、409。撤权并发查询返回提交前完整一条记录和总数 1，撤权与编辑 200、403，随后同令牌详情 403。两种授予次序下事实变化、错误目标或确认不符 409。 |
| T05-A16 | PASS | B、J。实测 100 → 100 个 19 位 ID，成功前后集合可重建。撤销事件 INSERT 后 503，主表、明细、事件数均未改变。审计 SPI 拒绝错误主体、作用域、目标及查询，异常退出清理。 |
| T05-A17 | PASS | J、R、M。27 项代码、目录、系统角色绑定、默认策略逐项对应。覆盖 11 项启停、停用关系保护、逐角色恢复、双审计失败、等量换人及并发授权。 |
| T05-A18 | PASS | C。实际 Chrome 经同源预览访问运行应用，验证菜单、组织树、商品和仓库详情、启停与用户授权。跨页保留勾选，敏感扩权和全仓确认受控，撤权后刷新可见结果改变。 |
| T05-A19 | PASS | M、B、R、C。正式五份 V1、V001、Java 开户、V002、收回部署身份、运行分权、真实登录与重启。无开户、锁或凭据故障、权限不足、重复执行和并发冲突均验证。 |
| T05-A20 | PASS | 核对调用链、输入边界、表列注释、授权脚本、当前文档、链接、证据索引和工作簿。联合人工部署与签核另行安排。 |

## 事务、分权与真实终态

**范围和审计。** 操作者 26862 对账户 26863 执行 SPECIFIED 变更。L3 的 TransactionTemplate、JdbcTemplate 和 Audit 使用同一主数据源和兼容的 Spring JDBC 事务管理器。AuditRecorderService.record 的 SUCCESS 走 REQUIRED，只有本次完整命令、JWT、GLOBAL、可信操作者、管理资格和活动事务匹配才可追加。单独追加、READ、LIST 均拒绝。组织变更走独立 REQUIRES_NEW，未与范围变更捆绑。依据为[范围持久化](../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeStore.java)、[审计 SPI](../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseAuditAuthorizationExtServiceImpl.java)及[实库故障和结果核对](../../../ops/verification/t05.py)中的 audit_check。

在隔离 MySQL 撤销运行账号对 audit_event 的 INSERT，实际请求返回 503，主记录全列、有序明细及事件总数与变更前相同。恢复权限并重新核验后，版本 7 → 8，仅新增一条 warehouse / scope.change / user / SUCCESS。查询限定授权请求起止时间、JWT 主体及目标，核对 CHECK、摘要、敏感动作和两组完整的 100 个 19 位标识。15 项详情的 MySQL 返回文本为 4403 字节。逆序重复保存返回 false，版本、事件数均未增加。101 个指定仓库返回 400。

**容量依据。** 每 25 个最长正 BIGINT 拼接后至多 499 个字符。前后各 4 组，加固定 7 项，共 15 项。JDK 17/21 单测另用两组互不重叠的 100 个最长 ID、所有 27 项编码和最大版本验证每值不超过 512 字符、紧凑 JSON 不超过 8192 字节、项数不超过 32。不做截断。未来增加编码或调整上限须复核该测试。

**部署权限。** 运行身份新增组织节点 SELECT、INSERT、UPDATE，组织写锁 SELECT、INSERT，岗位及任职只读，组织审计和 audit_event 仅 SELECT、INSERT。应用专库保留既有 LOCK TABLES。商品、仓库、范围主表按表读和新增，UPDATE 限可变资料、状态、版本与修改审计列，范围明细只查、增、删。开户账号无新增授权，V002 身份新增范围主表 SELECT、INSERT。列级原文和其他表见[分权清单](../../t04-deployment.md#4-撤回部署身份与正常运行)。实际 22 项越权拒绝包含商品编码和单位、仓库编码、范围主体。专用身份完成后锁定，应用审批挂载移除。

**新装保护。** 无开户、缺写锁、门闩或凭据异常、停用等场景触发 1048，缺主体角色、策略或范围表 INSERT 分别触发 1142，前序写入均未留存。已有记录和重复初始化触发 1062，重复建表 1050。两笔并发初始化等锁后仅一笔提交，另一笔冲突。实测 26 张表、59 个应用列注释、10 个时间列的精度和部署时间注释。实验只用独占临时 MySQL。任职数据与极大自增起点由测试身份建立，以验证已生效任职及大整数传输，不进入部署 SQL 或应用业务代码。

## 执行与复验

macOS 26.6.2（Darwin 25.6.0 arm64），Oracle JDK 17.0.1 x86_64、Zulu JDK 21.0.6 arm64，Maven 3.8.3，Boot 3.5.16，MyBatis-Plus 3.5.16，Connector/J 9.7.0。Python 3.12.6，Node 22.16.0，pnpm 10.20.0，Chrome 158.0.8127.108，Playwright 1.62.1。Docker mysql:8.4.13，镜像 ID `07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b`。本轮实库按 Asia/Shanghai。

以下保留实际命令模式，路径用变量代替。本轮从 L3 根目录生成独立的 target/t05，平台取开工 HEAD 的 git archive。REPO 指向其 repo 子目录，仅预置可信第三方缓存，预置内容排除 com/platform。APP 指向仅复制受版本管理和本轮新增 server、sql 的 final 目录，排除个人配置。独立开户工具源码来自同一 L3 基线，TOOL_PROJECT 指向 app/bootstrap-tool，按其相对路径提供同一平台归档的 key-tool。JAR、TOOL、DELIVERY、DIST 均为本批绝对路径。复验另建私有目录和新批次，勿覆盖现有结果。

在平台归档根使用 JDK 21 执行以下命令，所需子集共 128 项测试通过。架构正反例 test-only、production、transitive、reverse-test、unapproved-layer、boot-version、release 全部通过。

```bash
mvn -B -o "-Dmaven.repo.local=$REPO" -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter,:capability-permission-starter,:capability-organization-starter,:capability-audit-starter -am clean install
python3 -B tools/verify-architecture.py -o -ntp "-Dmaven.repo.local=$REPO"
```

L3 开户工具与服务分别选用 17、21 的 JAVA_HOME 和 PATH，逐次执行。正式 SQL 导出只需在新目录执行一次。服务 JAR 在下一次 clean 前按 JDK 留存并核验。两份完整依赖树一致，effective POM 指向独立 Boot 父 POM 与本批依赖。JDK 17/21 服务各 40 项、开户工具各 12 项，失败、错误及跳过均为零。JDK 21 另显式运行实库 MySqlConnectionIT、CredentialFailureIT 各 1 项通过。未把含进程环境的原始报告归档。

```bash
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$TOOL_PROJECT/pom.xml" clean verify
../platform-sql-exporter/export-sql.sh "$APP/sql/export.properties" -- -o "-Dmaven.repo.local=$REPO"
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$APP/server/pom.xml" clean verify \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$EFFECTIVE" \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree "-DoutputFile=$TREE"
python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission --delivery "$DELIVERY"
```

服务 JDK 17 包 SHA-256 为 `280492408c316f3e6daa75c0c20bde93d08b9304abea0d5b820bf28a83213775`，最终 JDK 21 包为 `8f243e87dc1c1c87297debd6f7dfcd1e30353e525ced0baafe9c08598912ddd1`，配套 Java 工具为 `96e35984a9e3925954edcd27708a5b722f2f17eb7fb1f597f4108747d4d466ff`。63 个服务文件及 3 个 SQL 目录文件与最终构建输入一致。两包均无 local 文件，五份 SQL 对照同批 Starter 资源、manifest 和 checksums 通过，接入指南第 3 节另开新批次离线导出逐文件一致。原日志在本机 target/t05 的 platform21.log、arch.log、bootstrap17/21.log、verify17/21.log、libs-verify17/21.txt 和 export-final.log 等，构建缓存可以失效。[摘要清单](artifacts.sha256)从 L3 根目录使用 `shasum -a 256 -c docs/evidence/t05/artifacts.sha256` 核对当批制品，含 30 份平台 POM、20 份 JAR 和实际前端文件。重新构建须另存摘要。

前端从 web 目录执行以下命令。两套 vue-tsc 通过，28 项测试通过（含 5 项新增），生产构建通过。主包 613.93 kB 触发 Vite 体积提示，保留原拆包策略。两份浏览器脚本通过 node --check。项目未提供独立 lint 脚本。

```bash
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build --outDir "$DIST"
node --check tests/t04-r02-browser.mjs
node --check tests/t05-browser.mjs
```

从 L3 根目录使用 JDK 21 和 Node 22，设置 PLAYWRIGHT_MODULE 为本机 Playwright 入口、BROWSER_EXECUTABLE 为 Chrome 可执行文件。每条命令新建仅供本次使用的 tmpfs 实例，按标签回收，私有原件由脚本创建末级批次目录。R03 和 T05 浏览器使用同一份 target/t05-web-p1Rfx8 生产构建。R03 追加的实际 Maven 命令为 `mvn -o -B "-Dmaven.repo.local=$REPO" -Dtest=MySqlConnectionIT,CredentialFailureIT test`，在本批隔离 server 中执行。

```bash
umask 077
python3 -Bu ops/verification/t05.py matrix "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu ops/verification/t05.py business "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu ops/verification/t05.py r03 "$DELIVERY" "$JAR" "$TOOL" --it-repo "$REPO" --dist "$DIST" --batch "$R03_BATCH"
python3 -Bu ops/verification/t05.py browser "$DELIVERY" "$JAR" "$TOOL" --dist "$DIST" --batch "$T05_BATCH"
```

| 最终包实库批次 | 首账户 / 部署主体 | V002 当地时间 | 结果 |
| --- | --- | --- | --- |
| matrix | 30647 / 271891 | t04matrix 19:19:16.395259 | 初始化、分权、异常和并发终态通过 |
| business | 26862 / 263310 | t04run 19:18:49.471898、t04matrix 19:18:57.145264 | 业务与范围回滚通过，重启后重读 101 座仓库 |
| r03 / chrome-r03 | 96820 / 220583 | t04run 19:18:41.895614、t04matrix 19:18:48.760448 | 显式 IT、原授权行为、并发及管理浏览器回归通过，16 张 |
| browser / chrome02 | 98235 / 256140 | 过程批次，不作时间取证 | 功能通过，9 张。一张确认页抓到标签过渡首帧 |
| browser / chrome03 | 70584 / 261324 | t04run 19:21:47.473811、t04matrix 19:21:53.203556 | 增加仓库编码及过渡完成断言后复跑通过，9 张，以此批为准 |

business、r03、browser 的部署夹具均在 t04run 和 t04matrix 各执行一次 V002。t04run 用于兼容与显式 IT，t04matrix 用于实际业务和浏览器。本轮临时实例及其凭据目录均已回收。

[43 张截图的相对路径、大小和校验值](screenshots.md)包含首轮 chrome01 的 9 张过程记录。首轮服务摘要以 c9bf5a85 开头，后续增加全仓入口约束、严格模式及审计测试，最终重新验证。原件只保留在 .local/evidence/t05 各批次，避开密码表单。chrome03 已核对选择、指定扩权与全仓确认的仓库编码、风险提示、按钮与撤权结果。测试脚本和报告随源交付，原始图片不进源码包。

## 复查、问题及后续

**本轮纠正。** 平台首次构建受回环监听限制，获准在隔离目录重跑。开户工具首次隔离构建缺少相对位置的配套 key-tool，补齐同批归档后双 JDK 通过。单测曾因未指定 GLOBAL 空租户及 Mockito 仅支持接口失败，改为明确空租户、使用真实 ManagementAuthorization 和接口替身。前端修正 parentId 的空值收窄，浏览器断言等候仓库标签显示。均已按影响复验，原 DeploymentPolicyTest 的未检查泛型编译提示仍在。

**部署表单。** [标准部署 Checklist](../../../标准部署Checklist.xlsx)沿用首版单工作表 Checklist、五列和原排版，更新 23 个单元格，使用原有空行将 20 步调整为 22 步。保留冻结表头和是、否、不适用下拉，完成状态全空。比对修改前后工作表 XML、校验非目标单元格、公式、工作表顺序、选项和渲染。Excel 实际填用及 Navicat 人工操作待联合部署。通过脚本核对部署文档逐表逐列授权和实际测试夹具，未在负责人的数据库或密钥目录操作。

**接入成本。** 平台既有 BOM、Web、MyBatis 填充与分页、User 资格、Auth 在线会话、Permission、Organization、Audit 足够实现本轮需求，未新增生产框架或前端依赖。访问上下文增量返回 canCreateWarehouse，用户行操作还要与当前上下文取交集。移除管理员 ALL 后不再返回仓库授权入口，实际写入始终独立核验。Organization 和 Audit 为现有平台同批次制品，增加两个 Starter 及对应 API，继承既有平台制品治理，增加两份 V1 和启动只读检查。开户必须按各实际配置前缀关闭无关能力。Audit SPI 回调异常可能按 ACCESS_DENIED 对外，事件存储故障则实测为 503，诊断须结合关联标识。未发现需更改 L0–L2 实现或公开契约的阻断缺陷。

**并发与维护成本。** ManagementRequestFilter 对带 Authorization 的同步请求在 Bearer 在线认证前取进程内公平读写锁，GET、HEAD、OPTIONS 共享，其余独占到请求链退出，影响预览也可能占写锁。R03 批量影响需按每页 20 条扫描角色或账户并核对关系，受影响成员另查范围版本。仓库名称解析按当前页不同组织计次，选择器读取一次组织树，独立事务需预留连接。若其他客户同样遇到大量成员预览或跨组织分页延迟，可先实测规模及耗时，再由负责人评估 Permission 成员反查或 Organization 批量最小投影。暂用已有公开服务，未增加缓存、公共接口或新模块。多实例、进程外直接写入及库存并发均无此保证。

**交付复核。** 逐仓查看 HEAD、完整工作差异、未跟踪文件及暂存。L3 原文件修改 41、新增 39，其中 server 40、web 17、ops 8、sql 3、文档与工作簿 12。平台只改两份治理记录，导出工具保持干净。三仓暂存均为空，未创建分支、提交、推送或发布。执行 git diff --check 与 git diff --cached --check，另核对新增文件空白、Python 编译、XML 解析、Bash 示例语法、修改文档的相对链接和锚点、生产代码 L2 引用及数据访问边界。266 处相对链接及锚点、108 条制品摘要均匹配。执行 `./zip_pakage.command --output-dir "$ZDIR"` 到源外独占临时目录。首次比对因同名 README 后缀匹配不唯一，改用包内完整相对路径，386 个条目校验正常，80 个改动文件逐字节一致。确认无 .local、构建目录或本地配置。归档只保留本报告及两份索引。

**验证边界。** 仅 L3 有运行变更。平台生产源码和 POM 未改，采用 JDK 21 依赖子集和七项架构探针，L3 独立双 JDK 全量构建和真实运行。不重跑无关平台双 JDK 根 reactor、历史中间件组合、完整密钥轮换、全部开户终端、跨时区矩阵、旧库迁移、库存并发、V4 或生产发布。历史任务证据只作基线。本轮须前后端、SQL 和实际制品配套新装，禁止在现有库上重放。未执行负责人联合人工部署，未进入 T06 或办理任何关闭。
