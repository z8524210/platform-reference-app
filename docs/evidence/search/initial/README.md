# 首轮组织与角色检索实施及验证记录

> 此页保留首次执行受阻时的结果和补验计划。继续实施后的结论见[联合验收](../README.md)。首轮的变更摘要和制品仅对应当时工作区。

2026-12-16　·　**O1–O3、R1 已实现，联合 V3 验证受阻，未达到技术退出条件。** 本轮停在负责人复核。没有签核、提交、推送、部署或修改既有数据库。

负责人审阅专项评估及任务书后，另行授权本次跨仓实施和 A01–A14 验证。两份原稿留在工作区根目录，保留评审当时的状态。现行范围见[研发路线](../../../roadmap.md#组织与角色检索)和[状态](../../../status.md)。未扩大到 WP04、WP05、权限目录扩容、角色成员反查、角色分配抽屉、库存或 L2-T15。

## 结果与使用入口

| 项目 | 已实现 | 复核重点 |
| --- | --- | --- |
| O1、O2 | [组织管理](../../../../web/src/views/admin/OrganizationBrowser.vue)基于同一份经校验的管理树，按名称、编码、路径和状态查询。先列直接命中，再列路径命中 | 同名同路径时以编码区分。自身停用与上级停用分列，路径上的祖先不额外计数 |
| O3 | 按字符串 ID 展开祖先、聚焦高亮、回到原结果。写后按新树重建路径，失效时取消定位 | 定位和返回无额外读写。仓库候选仍经原独立授权入口 |
| R1 平台 | [Permission 接入说明](../../../../../platform-parent/docs/guides/l2/permission.md)及[公共契约](../../../../../platform-parent/docs/architecture/public-contracts.md)。新增兼容默认方法，原列表不变。默认服务在 LIST_ROLES 校验后按授权作用域过滤、计数、取页 | 名称遵循库排序规则，编码仅折叠 ASCII 大写。参数绑定，转义 !、% 和下划线。含停用角色，按 ID 升序。同一请求使用原可重复读快照。包含匹配可能扫描整个作用域，实库执行计划待取 |
| R1 应用 | [全局角色列表](../../../../server/src/main/java/com/platform/reference/administration/RoleAdministrationController.java)仅对 GET 列表允许单值 keyword。[角色页](../../../../web/src/views/admin/Roles.vue)区分草稿和已提交条件，末页消失至多补读一次 | 不传词或空白沿用原列表。新建角色不命中时仍可凭回执续办。敏感授权影响不受当前列表筛选限制 |

[使用说明](../../../administration.md) · [架构与升级顺序](../../../architecture.md#组织与角色检索) · [31 份变更文件摘要](changes.sha256) · [脱敏检查摘录](checks.txt)

## 基线与判断

| 工程 | 开工和复核修订 | 取证范围 |
| --- | --- | --- |
| platform-parent | prod-L2-20261202 @ `f3c0369926cb36eeebf8dc4989ad18378dba9520` | 0.2.0-SNAPSHOT，仅 Permission、相应测试和客户夹具、契约、接入和状态 |
| platform-reference-app | dev @ `d9480f847e5fec88353fc7fd299eb6a1cd817c26` | 服务 0.1.0-SNAPSHOT、开户工具 1.0.0-SNAPSHOT、前端 0.1.0。本轮仅管理检索、验证和文档 |
| platform-sql-exporter | main @ `ee07b0213952f2952e5a71569e8bee13fa86f13f` | 只读使用现有导出工具 |

开工前两仓均干净，交付时未暂存。变更摘要从工作区根目录核对，排除本证据目录。未更改版本、运行依赖、POM、SQL、权限编码、保护和委派规则。平台单项与组织页面初判、终判均为 V2。平台增加兼容方法，旧方法、隔离机制及共享契约保持原行为。联合初判、终判均为 V3，须证明新接口在真实授权、跨租户和独立客户中的行为。没有发布或阶段交付。

## 自动化与限制

- **平台全量构建失败。** Maven 3.8.3，JDK 17.0.1、21.0.6 各自使用隔离缓存，移出历史平台制品后从同一批源码构建。两次均 40/41 项目成功，279 项测试中 278 通过、1 错误、0 跳过。唯一错误是 WebSecurityErrorDispatchTest 内嵌 Tomcat 绑定端口时发生 SocketException，系统拒绝监听。独立回环随机端口探测同样返回 EPERM。Permission 的 4 项单测全过。最初先加输入测试时因缺少 roleKeyword 编译失败，补齐实现后通过。
- **诊断制品限制。** 保留构建失败，另将同批已经编译的 Security 类在各自临时仓库执行 jar:jar、install:install，供后续定位和消费核对。没有跳过测试重报成功，没有封存、发布或写入用户日常 Maven 仓库。以下结果不能用作正式候选。两套平台构建输入各 469 个文件，应用各 100 个，复核时与工作区逐份一致。
- **应用与制品。** 两个 JDK 各通过服务 57 项（含 4 项角色检索）、开户工具 15 项和黑盒 11 项。首次 JDK 21 工具构建因临时目录缺少同级 Auth 脚本而失败，按原相对路径补齐同批脚本后通过原校验。两份有效 POM 各管理 28 项平台依赖，[依赖树](server-dependencies.txt)一致。每个 Boot 包内 20 个平台 JAR 与对应仓库一致，5 份导出 SQL 与 Starter 原件一致，无本机配置混入。已比对 Permission 客户与服务实际 API、Starter 摘要，核对 L3 生产代码使用公开 API。[JDK 17 摘要](consumed-17.sha256) · [JDK 21 摘要](consumed-21.sha256)
- **架构与独立消费。** 在临时仓库上分段执行 verify-l2.py、verify-permission.py 的检查方法。两套 JDK 的有效模型、Permission 持久化及制品反例、BOM 空导入、示例 API 与 Starter 客户、Permission API 独立运行和 customer、C05 编译均通过。JDK 21 另执行各能力依赖正反例。G10 版本覆盖反例需要离线缓存缺失的 spring-boot-dependencies 3.5.15。G07 缺 asm-tree 9.7.1，仅在临时诊断中用缓存的 9.7 执行同一套扫描，每个 JDK 有 40 条成功记录，含预期拒绝。两项正式门禁均待原版本复验。未改项目依赖或验证规则。
- **前端。** Node 22.16.0、pnpm 10.20.0。75/75 测试通过，两套 vue-tsc 与 Vite 构建通过。存在大于 500 kB 的构建块提示。新增 Python 模块导入、场景帮助和浏览器脚本语法通过。
- **实库和浏览器受阻。** 本会话 Docker API 连接被拒，Permission 在镜像检查处停止，应用 search 在创建独占 MySQL 时退出 1。未进入真实数据库、HTTP 和浏览器办理。另尝试有沙箱的离线 Chrome 时进程提前退出。无本批截图、真实执行计划或可沿用的历史验收结果。

### 补充证据的边界

1. 旧 API 编译的客户可独立运行，旧 API 编译新调用按预期找不到方法。旧二进制加载新 API 和按新 API 重编译两种方式均在双 JDK 通过。核对了实际自动配置的 Bean 注册条件和独立 Spring 上下文中的客户实例、空词委托、未支持时拒绝且不读库、显式支持时调用一次。仓内未发现旧同名方法冲突，外部多接口实现仍应复核。完整 Starter 启动及真实客户存储待补。
2. 双 JDK 各以 L1 隔离开、关执行一次 H2 合成测试，使用本批服务实现、Mapper、分页及事务，身份、资格和委派用测试适配器。每组 147 条断言，含逐行断言、8 次绑定核对。两种 COUNT 均保留作用域与括号。H2 初始合成列按 120 个 UTF-16 单元装载 120 个补充平面字符失败，仅将合成列调至 240。此结果不证明 MySQL DDL、排序规则、真实资格和性能。
3. JDK 21 独立 MockMvc 13/13，使用实际控制器、参数解析、异常处理、响应包装及追踪过滤器，权限服务用代理。9 组 Vue 内存渲染交互通过，使用实际页面、树展开逻辑和模拟网络，焦点、滚动及媒体条件由替身记录。未验证真实网络、安全链、屏幕布局和焦点。

## A01–A14 验收矩阵

“部分”表示已有针对性证据，仍须补齐右列。未将进程内结果或历史批次折算为实库通过。

| 编号 | 结论 | 已核对 | 仍须验证 |
| --- | --- | --- | --- |
| A01 | 部分 | 同名同路径、编码、路径片段、字符串 ID、顺序 | 浏览器初始树和同名定位 |
| A02 | 部分 | 全层级状态、上级停用、关键词交集、重置 | 实际状态与树显示一致 |
| A03 | 部分 | 折叠两级再展开、返回、重读后移动及更名、删除失效高亮 | 实际滚动、键盘焦点、写后回读 |
| A04 | 通过 | 合成树 64 层、4096 节点及超限、重复、孤立、环，拒绝破损树 | 无 |
| A05 | 部分 | 移动候选排除自身、后代及失效分支 | 仅仓库资格的真实候选及管理树拒绝 |
| A06 | 部分 | 合成全局 45 条，第 43 条、21 条匹配分页 20/1/0、总数保持，清空与旧列表 | MySQL、HTTP、浏览器请求统计 |
| A07 | 部分 | 空白、中文、ASCII、同名、停用、双命中和字面特殊字符 | MySQL 数据、计数、排序及 EXPLAIN |
| A08 | 部分 | Java、前端与 MockMvc 的码点、代理项、重复参数、分页和非目标路径 | 真实 HTTP 传输和拒绝 |
| A09 | 部分 | H2 三作用域同码、隔离开关、跨域和资格拒绝、COUNT 实际绑定 | 两种隔离模式的真实独立 MySQL 客户及拒绝记录 |
| A10 | 部分 | 旧源码、二进制、默认方法、Spring 替换与显式实现 | 完整 Starter 装配及真实客户查询 |
| A11 | 部分 | 查询、翻页、刷新、改名移出末页、创建与回执续办 | 真实绑定、审计、筛选外影响、受保护角色和敏感确认 |
| A12 | 部分 | 模拟迟到、切换、撤权、卸载、失败回执，403/503 错误码、无数据与追踪编号 | 真实撤权、依赖断开恢复、保存后受控失败与存储终态 |
| A13 | 受阻 | 模拟媒体条件和请求次数 | 桌面和 390 像素实际布局、键盘路径、请求与截图索引 |
| A14 | 部分 | 双 JDK 应用、实际包摘要、依赖树、架构分项与 API 客户 | 标准构建与架构门禁、真实客户、商品仓库、角色分配和权限目录回归 |

## 复验路径

先在能访问本机 Docker、监听回环端口和运行 Chrome 的执行环境中核对 MySQL 8.4.13 镜像及 Maven 缓存。检查原版 G07、G10 依赖。按 JDK 17、21 分别设置 JAVA_HOME 和 PATH。用新建受限目录 B、独立 Maven 仓库 REPO 和不含本机配置的同批源码副本。CACHE 仅提供依赖缓存。WORK 指同级放置三仓的隔离工作区，前端应按项目锁文件准备依赖。下列是补验命令，不能把本轮诊断仓库当作已通过平台构建的交付源。

```sh
# 从工作区根目录确认本轮差异
set -e
umask 077
shasum -a 256 -c platform-reference-app/docs/evidence/search/initial/changes.sha256

# 每种 JDK 独立重建平台、执行原版架构和真实 Permission 专项
cd "$WORK/platform-parent"
mvn -B -fae "-Dmaven.repo.local=$REPO" clean install
python3 -B tools/verify-l2.py --cache-repo "$CACHE" --evidence-dir "$B/arch"
python3 -B tools/verify-permission.py --cache-repo "$CACHE" --evidence-dir "$B/permission"

# 独立应用在同级目录，核对实际打包内容、五份 SQL 和开户工具
cd "$WORK/platform-reference-app"
mvn -B "-Dmaven.repo.local=$REPO" -f server/pom.xml clean verify \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$B/effective.xml" \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree "-DoutputFile=$B/tree.txt"
mvn -B "-Dmaven.repo.local=$REPO" -f bootstrap-tool/pom.xml clean verify
python3 -B -m unittest discover -s bootstrap-tool/tests -v
"$WORK/platform-sql-exporter/export-sql.sh" sql/export.properties -- "-Dmaven.repo.local=$REPO"
D="$PWD/target/delivery/baseline"
J="$PWD/server/target/reference-server-0.1.0-SNAPSHOT.jar"
T="$PWD/bootstrap-tool/target/bootstrap-tool.jar"
python3 -B ops/verification/t03_artifacts.py "$REPO" "$J" 0.2.0-SNAPSHOT --with-permission --delivery "$D"
```

本轮构建使用 Maven 离线选项 `-o`，平台另用 `-fae` 保留其他模块结果。补验时先确认原始依赖均可解析。以 JDK 21 的合格服务、工具和新导出目录运行应用场景。按[原有浏览器准备方式](../../wp03/README.md#执行命令与复验说明)配置 Playwright 与 Chrome。DIST 为本轮全新构建目录，BATCH 为新批次名。原件仅留本机受限目录，检查脱敏后追加索引。

```sh
(cd web && corepack pnpm test && corepack pnpm typecheck && corepack pnpm build --outDir "$DIST")
python3 -Bu ops/verification/t05.py search "$D" "$J" "$T" --dist "$DIST" --batch "$BATCH"
python3 -Bu ops/verification/t05.py wp03 "$D" "$J" "$T" --dist "$DIST" --batch "$BATCH-wp03"
python3 -Bu ops/verification/t05.py browser "$D" "$J" "$T" --dist "$DIST" --batch "$BATCH-browser"
python3 -Bu ops/verification/t05.py business "$D" "$J" "$T" --it-repo "$REPO"
```

[实库场景](../../../../ops/verification/admin_search.py)先建立 45 个全局角色，再增加两项员工职责，故浏览器首次读到 47 条。[浏览器脚本](../../../../web/tests/search-browser.mjs)计划核对同路径组织、定位、窄屏、第三页目标和第二页结果。人工复核时再确认同名组织辨识、定位返回、改名移出筛选、创建后续办和授权影响。负责人体验和最终签核均未进行，补证前保持未关闭。
