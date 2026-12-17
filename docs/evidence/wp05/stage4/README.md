# WP05 第四阶段 · 用户目录与岗位办理

2026-12-17 · 负责人已确认前三阶段。本次限 v2.2 第 6.6 节第 4 行，初判、终判均为 V3，涉及真实访问资格、身份续期及失败反馈。以下为研发验证，待负责人复核。未启动第五阶段、技术验收、负责人实用验收、关闭或发布。

## 基线和制品

| 核对项 | 依据 |
| --- | --- |
| 任务与来源 | 定稿 SHA-256 `86dcadb6be98b18b215778f1c3b75f47a8c6fee24b7ea94ea5afc2b3c8555dde`。重算 [第一阶段](../stage1/README.md)、[第二阶段](../../../../../platform-parent/docs/governance/archive/wp05-user-stage2/README.md)、[第三阶段](../stage3/README.md)受限清单及清单内原件。批次依次为 `stage1-20261217-001`、`stage2-20261217-002`、`stage3-20261217-001`。第三阶段 113 件清单摘要 `74804190bc69fb52bf6637878ea580dc357edbf951745c7473a316874e0b662d` |
| 提供方 | `prod-L2-20261202@193850589bf34d6300862c8fba4467b44dae185d`，32 份差异逐文件未变。双 JDK 分别复制独立第三方缓存，移开其中旧 com/platform 后引入第二阶段对应仓库，逐一比对各 69 份平台 JAR/POM |
| 消费方 | `dev@9e752337fc65326a11a19746adf1e162e26fedd4`，开工前 70 份差异，先校验原清单与截图。保留全部历史证据。本阶段改动 42 个工程文件，含 14 个在第三阶段基础上继续建设的文件，另列本批证据。以[本阶段差异](changes.sha256)标识相对第三阶段新增或变化的内容，含新文件及随仓证据，不含本清单。历史清单仅适用于原基线。两仓均无暂存 |
| 后端 | JDK 17.0.1、21.0.6 各 73 项服务、15 项开户工具测试。JDK 21 独立执行 3 项实库 IT，逐项检查失败、错误、跳过均为零。见[分类明细](tests.tsv)。[服务 17](tree-17.txt)／[服务 21](tree-21.txt)及[工具 17](tool-tree-17.txt)／[工具 21](tool-tree-21.txt)依赖树分别一致。双端各核查 129 个应用 class，不引用平台 internal，不在 L3 实现 User 表检索 SQL |
| 打包 | [17](artifacts-17.txt)／[21](artifacts-21.txt) 各 20 个内嵌平台 JAR 与同 JDK 第三阶段逐字节一致。五份 V1 与第二、三阶段一致。无 SQL、POM、工具源码、权限码、敏感策略、部署表格或生产依赖变动。实际服务 SHA-256 `16373429c1be2c4fce7f9560fe0d8a31ddff3b6548892da1056bcddb162946f3`，工具 `dd54dce877590baacda4530f49f88618b7468a10cc4988481b29abeece884bcc` |
| 页面 | Node 22.16.0、pnpm 10.20.0、Vite 7.3.8。两套 vue-tsc 检查、94 项测试、生产构建通过，零跳过。保留分块超过 500 kB 的构建提示。最终 [42 件静态资源](web.sha256)清单摘要 `f5e0e4d2f5daba69e19eea9ae7f279b35bc4a3cd84e1d4ca2d51750375b5f566`。运行采用相同生产输出，Playwright 1.62.1、Chrome 159.0.8154.60、独占回环端口与新建 MySQL 8.4.13 |
| 复验原件 | 工作区受限目录 `.local-archive/wp05/stage4-20261217-001/`。含两个 JDK 服务、工具、SQL 及来源、页面、脱敏摘要和本次验证脚本，共 103 件，按[清单副本](archive.sha256)核验，批次清单 SHA-256 `cdcbd2cbb0e93e428e85724f0919dd4ff976315b3c729c8eea88ea2f76f08e7e`。仅为本阶段留证，不作发布包 |

## 实现和验证

- [契约与边界](../../../architecture.md#用户目录与办理窗口) · [岗位配置和转办](../../../administration.md#账户读取与办理边界) · [上线前提](../../../getting-started.md#用户目录启用核对)。四字段检索由 L2 User 公共服务承担。L3 只编排真实身份、动作和保护可见性。目录不会按行调用详情或旧列表。用户页办理和原独立动作分别核对，未放宽旧路径和用户资料读取。
- [真实目录与故障](directory.txt) · [新装、授权及受影响回归](verification.txt) · [五条岗位路径与时序](workflows.txt) · [截图索引](screenshots.sha256)。脱敏摘录保留通过项和例外。批次内使用合成个人与工单，系统管理员单项缺权用受控关系夹具，普通人员收权走真实授权路径。受控拦截负责制造时序、失配与故障，实库结果另查。

| 对应分项 | 观察及判定 |
| --- | --- |
| A01～A07、A11、A16 | 固定 45 人，首页 20。21 条匹配跨页 20、1，正常 20、停用 1。首页已加载后键盘直查第 43 人，目录 1 次，详情、旧列表、翻页均 0。覆盖大小写、数字用户名与 ID 分流、同名不同状态、长 ID、字面字符、64 码点、组词、未提交草稿、刷新、慢读、空页及消失末页仅补读一次。实际页面验证长 ID 可选取复制，导航与存储不留条件 |
| A07、A12～A13、A18～A21 | 仅目录可找人，完整读取可主动看详情。编辑重新读取同 ID、动作、状态和资料，跨角色两种顺序验证双权。并发原值 200／409，头像和版本保持。重置只据摘要，停用后重置仍停用。缺完整读取的管理员看不到保护、角色和仓库动作。独立关系 GET、DELETE、失效绑定和缺动作拒绝分测，仓库三入口拒绝不改变范围 |
| A12～A16 | 错页、错页长、混入资料、精确 ID 外对象、合法但错人详情、失效编辑动作、个人授予目标／角色／名称错配、恢复预览错人、仓库目标或提案版本不符均未提交。仓库 GET 及预览补 subjectId，预览补 proposal，原字段仍保留。受控取消与迟到、切换目标不恢复旧确认。合法范围和角色分步提交，反查员工、同名者、业务数据与审计 |
| A14、A15、A22 | 等待续期、Cookie 锁、CSRF 时获知撤权，业务写 0。另在个人授予等待时单撤角色目录读取再恢复，旧 PUT 0。延迟回执、延迟写后刷新、真实提交后丢回执各成功 1 次，另一次写拒绝。读写 403 清除先于受控延迟的刷权，后者失败不复活。主动刷新、切回、撤最后来源及失去双读分别核验 |
| A15、A25 相关兼容 | 真实空页 200、L3 拒绝 403、权限依赖及 User 存储分别 503，恢复可读并核对关联号。目标缺失、二次 READ 拒绝与回调异常通过详情前置后均为 404，页面只给中性提示。未适配替换服务 500。新页面配第三阶段实包的目录路径 404，旧列表与写入 0。标准页长 20 通过，Web 与持久层分别设为 10 时缺省 10、显式 20 均拒绝。真实客户升级、降版与多数据源路由未在本轮执行 |
| A17、A21～A23 | 复验开户、双读、多来源、原凭据与旧令牌、权限目录、授权审计、普通与敏感预览、角色与组织检索、商品、仓库、UTC 及 Asia/Shanghai 时间语义。状态、禁用恢复、筛选外成员、授权撤回与保持保护均按原规则核对。第三阶段两跳升级、四类存量和回退维持[原批结论](../stage3/README.md)，不计作本轮重跑 |

### 按岗位复查

1. 管理员在真实页面建立目录加重置的 IT 岗位并授予。换 IT 登录按工单区分同名员工，重置含停用样本，完整详情请求 0。独立核对本人、系统和受保护目标拒绝及未选中者不变。
2. 旧筛选不包含新人。从开户回执定位 ID，角色、东仓范围分步各保存一次，员工只见东仓。预览请求单列，未算作写。重新打开已保存的角色窗口，取消后仅一次目录重读，受控 503 不误报本次已保存。
3. 人事按姓名、用户名和 ID 找到离职人员，核对保留关系后停用。原正常筛选中消失，停用筛选可查，同名另一人未受影响。
4. 两个独立会话核对多来源完整读取、角色停用和恢复、最后来源撤回。仍有目录时清除详情、原值及旧动作。恢复权限需重新打开。双读失去后离开页面。
5. 仅有完整读取的两名普通成员受新装策略保护。普通经办人转交。模拟唯一管理员离岗及全局动作停用，联络替补只登记和升级，未提权、未写入。重新核对后由合格管理员分别办理一次，旧会话失效、离职者无法登录。登记和反馈为合成工单演练，未接入外部工单系统。

## 修改、复验及限制

- 首轮新测试少一个 AssertJ 导入，已修正并在两个 JDK 全量重跑。目录夹具在真实撤权后未同步预期集合，已更新夹具并从新库复验。页面状态选择起初漏引入组件，旧提示曾被固定导航遮挡。均在生产构建上重验了操作和关闭。
- 角色配置读 403 需先撤摘要和相关入口，再等资格刷新。独立分配仍按原资格办理。旧回归曾在切窄屏布局及刷新回调尚未完成时读状态或关闭页面。加入明确等待，保留断言并核对刷新后的动作。另补单撤角色目录读取与重新授权的等待发送反例。
- 取消角色窗口时，父页与子窗口曾重复刷新，可能使第一次失败被下一次读取掩盖。相同脚本在修正前未得到预期的单次 503，修正后由父页统一重读，按本次窗口是否保存决定提示。受控 503 仅 1 次，停访且没有误报、没有附加写入。修正前脱敏对照见受限原件 `pre-fix-w5c.txt`。
- Vite 默认上游连接错误会记录含筛选条件的 URL。同一回环故障测试先检出泄漏，修正后上游收齐参数，客户端收到 500，代理诊断只有接口路径和故障信息。未关闭故障记录。应用日志另用合成标记复核。客户网关、外部监控与调试级日志的保留策略须由交付环境另验。
- 实测管理员首屏一次 User 表计数、一次四列取页，未见完整账户投影。另有 **49 次资格三列读取**，见[规范化语句计数](directory.txt)。这是一组请求内的数据库观察，不能推算客户容量。第 43 人直查的耗时从已加载首页提交到页面核对，环境、起点及样本细节与历史演练不同。未计算节省比例。建议第五阶段获准后按岗位和规模拆解鉴权与页面开销，保留实时撤权与目标复核。
- 实库和浏览器以 JDK 21 单实例、单主库、桌面及 390 像素 Chrome 为限。没有对真实客户库、跨设备、跨浏览器、集群一致性或人员培训效果作结论。压测、两仓完整联合验证、商业交付评审及接受关闭均未开始。

## 批次与截图

128 张原件位于本工程受限 `.local/evidence/` 下，未放入 Git、静态文件或跨仓复验包。逐批检查私有权限与摘要。已人工查看同名、长 ID 与长昵称，390 像素角色、仓库确认，同一身份失权及未发出提示等截图。截图取自合成数据，密码表单不截屏。

| 批次 | 取证范围 |
| --- | --- |
| `wp05/p4-w7a-fixed` · 7 张 | 45 人、错配、空页与回执，首页直查本次自动化计时 242 ms。错配组总计 34 次目录、4 次详情、0 写，独立资料编辑组 4 次写含 1 次冲突 |
| `wp05/p4-w7a-onboard` · 6 张 | 开户与角色、仓库两个步骤。10 次目录，详情和旧列表均 0，3 次业务写。仓库窄屏确认可用宽与内容宽均为 330，右缘 360 |
| `wp05/p4-w7a-work` · 7 张 | IT、人事、暂停与复办。普通经办与管理员岗位配置组 14 次目录、0 详情、7 次写。中断三组 0 写，复办 2 次写 |
| `wp05/p4-w7a-mismatch` · 1 张 | 第三阶段包配新页面，目录 1、旧列表与写入 0 |
| `wp05/wp05-s4-revoke-w7a` · 3 张 | 独立会话、迟到、刷权与等待，15 条核对，写 3 次成功、1 次拒绝 |
| `wp01/wp05-s4-20261217-r7` · 16 张，`wp01/wp05-s4-20261217-wh7` · 43 张 | 授权策略、仓库及失败恢复 |
| `wp03/wp05-s4-20261217-gov7` · 39 张，`search/wp05-s4-20261217-search7` · 6 张 | 治理、组织、角色目录与检索 |

次数按实际网络请求统计。目录、账户详情、旧完整列表及业务写入分开记录，仓库预览 POST 不算保存。各组含受控场景、取消和故障检查，不能相加作为单次岗位办理的费用或时长。

## 复验入口

从 L3 根目录执行。使用专属目录、全新批号和可回收的本地 Docker，提前准备 MySQL 8.4.13，不接入客户数据。切换 JDK 17、21 时切换对应独立缓存与输出。各自先核对前三阶段原件，按[第三阶段制品准备](../stage3/README.md)装入第二阶段平台仓库。前端依赖按锁文件，浏览器设置 PLAYWRIGHT_MODULE 和 BROWSER_EXECUTABLE。以下变量均指同 JDK 的输入，STAGE3 指对应受限批次，JAR、TOOL 指新服务和工具，DELIVERY 指产出的五份 V1 目录，DIST 指独立绝对路径。IT 使用本次构建的服务工程与同一缓存。Vite 预览仅监听回环。

```bash
umask 077
mvn -B -o "-Dmaven.repo.local=$REPO" -Dproject.build.outputTimestamp=2026-12-16T16:00:00Z -f bootstrap-tool/pom.xml clean verify org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree
mvn -B -o "-Dmaven.repo.local=$REPO" -Dproject.build.outputTimestamp=2026-12-16T16:00:00Z -f server/pom.xml clean verify org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$EFFECTIVE" org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree
../platform-sql-exporter/export-sql.sh "$PWD/sql/export.properties" -- -o "-Dmaven.repo.local=$REPO"
python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission --delivery "$DELIVERY"
(cd web && corepack pnpm typecheck && corepack pnpm test && corepack pnpm build --outDir "$DIST" && node tests/wp05-proxy.mjs)
```

下列验证使用 JDK 21，BATCH 为此前未使用的批号。各命令独用临时服务与数据库。不要预建末级截图目录。

```bash
python3 -Bu ops/verification/wp05_directory.py "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu ops/verification/t05.py wp05 "$DELIVERY" "$JAR" "$TOOL" --it-repo "$REPO"
python3 -Bu ops/verification/wp05_browser.py "$DELIVERY" "$JAR" "$TOOL" "$DIST" "$BATCH-fixed" fixed
python3 -Bu ops/verification/wp05_browser.py "$DELIVERY" "$JAR" "$TOOL" "$DIST" "$BATCH-work" work
python3 -Bu ops/verification/wp05_browser.py "$DELIVERY" "$JAR" "$TOOL" "$DIST" "$BATCH-onboard" onboard
python3 -Bu ops/verification/wp05_browser.py "$DELIVERY" "$STAGE3/jdk21/reference-server-0.1.0-SNAPSHOT.jar" "$TOOL" "$DIST" "$BATCH-mismatch" mismatch
python3 -Bu ops/verification/wp05_revocation.py "$DELIVERY" "$JAR" "$TOOL" "$DIST" "$BATCH-revoke"
python3 -Bu ops/verification/t05.py business "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu ops/verification/t05.py r03 "$DELIVERY" "$JAR" "$TOOL" --dist "$DIST" --batch "$BATCH-r03"
python3 -Bu ops/verification/t05.py wp03 "$DELIVERY" "$JAR" "$TOOL" --dist "$DIST" --batch "$BATCH-gov"
python3 -Bu ops/verification/t05.py browser "$DELIVERY" "$JAR" "$TOOL" --dist "$DIST" --batch "$BATCH-warehouse"
python3 -Bu ops/verification/t05.py search "$DELIVERY" "$JAR" "$TOOL" --dist "$DIST" --batch "$BATCH-search"
python3 -Bu ops/verification/time_01.py "$DELIVERY" "$JAR" "$TOOL" UTC
python3 -Bu ops/verification/time_01.py "$DELIVERY" "$JAR" "$TOOL" Asia/Shanghai
```
