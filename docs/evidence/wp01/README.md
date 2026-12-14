# L3-WP01 仓库资源授权模型及治理规则调整

**执行与技术验收报告　2026-12-14**

## 1. 结论与复核入口

**PASS，达到本次 V3 技术退出条件。** 已在 L3 实现仓库查看与已有仓库维护分离，完成 W01–W18、E01–E07 适用验证。管理员可在一页把王五设为“全部仓库可看，只有北京可维护”，新仓自动可看。集中建档人员不需要维护既有仓库。首次管理员仍有两套显式全仓范围。原 T05 单范围库有独立保留数据升级路径。

**实际实践库未升级。** 两条路径均使用本次临时 MySQL。实际升级前应按[存量资格清单](../../../sql/upgrade/README.md#2-存量授权核对清单)确认资格缩减和潜在维护范围。本轮停在负责人及 ChatGPT 成果复核，人工体验、负责人接受、正式关闭和实际环境切换分别处理。

| 复核问题 | 建议入口 |
| --- | --- |
| 管理员应如何办理 | [岗位配置及调岗案例](../../administration.md#给同事开通仓库)、[实际页面索引](screenshots.md) |
| 何时允许查看、维护、建档和授权 | [批准规则及事务边界](../../architecture.md#wp01-仓库授权与成功审计) |
| 新建库或保留 T05 数据 | [部署清单](../../../标准部署Checklist.xlsx)、[新装](../../t04-deployment.md)、[增量升级](../../../sql/upgrade/README.md) |
| 如何证明运行的是本批代码 | [文件与制品 SHA-256](artifacts.sha256)、[验证摘录](verification.md)、[复验命令](#执行与复验) |

## 2. 研发基线与授权

| 来源 | 实际基线 |
| --- | --- |
| L3 独立应用 | dev，`a467252593f3035c3c1208212dd934f5d72bef6b`，开工前工作树和暂存区干净。与原 T05 对应修订比较，server、web、ops、sql 未产生影响取证的差异。原技术验收及人工部署记录仍对应原版本。 |
| 平台 | prod-L2-20261202，`32b1b76ecd85679bbc5bf4bb57620e93763c8e5c`，取干净归档重建。原 T05 的平台修订不同，相同 SNAPSHOT 坐标重新取证。 |
| SQL Exporter | main，`ed87041564ac77ed586ac539fcb03f48ad52c0b5`，只调用正式离线导出，未改工具。 |
| 规范与决策 | 工作区与 L3 规则、Engineering Assets 1.1.0、Java、SQL、Shell、工程验证及原 T04、T05、SQL-BASELINE-01 约束。以负责人批准的 WP01 执行文本及补充为本轮依据。FD03 采用双轨交付，替代本轮原先“只新装”的安排。 |

评估、专题讨论和可行性材料用于理解业务。工作区未见另行签发的独立联合决策全文或 WP01 详细设计文件，按负责人给出的任务正文及最新补充落实已明确规则。选择 L3-WP01 作为独立登记号，未占用 T06，未追溯改变已关闭结论。

## 3. 修改范围

| 模块 | 实际变化 |
| --- | --- |
| server | [授权入口](../../../server/src/main/java/com/platform/reference/administration/WarehouseScopeController.java)、AccessContextController、RoleAdministrationController、ManagementAuthorization、GrantService、WarehouseGrantImpact、WarehouseScopeService、WarehouseScopeStore、WarehouseAuditAuthorizationExtServiceImpl。仓库 DTO、Service、实体投影、Mapper 及 XML 改用对应维度。更新输入、审计、影响、目录断言和相关测试装配。 |
| web | API 类型及严格解析，仓库请求的局部读取失败处理，用户、角色、分配、目录、风险提示及仓库页。新增 [范围选择](../../../web/src/views/admin/WarehouseRangeEditor.vue) 与 [差异核对](../../../web/src/views/admin/WarehouseRangeChange.vue) 组件，更新单测及真实浏览器脚本。 |
| SQL / 验证 | V001、V002、两份增量相关 SQL 和指南。更新 t04_mysql.py、t04_r03_sql.py、[t05.py](../../../ops/verification/t05.py)，新增 [wp01_upgrade.py](../../../ops/verification/wp01_upgrade.py)。SQL 变更只涉及 L3 两张范围表及首户初始化。 |
| 文档和清单 | 见第 9 节。无 L0–L2、提取工具源码、生产依赖、POM、前端锁文件或平台公共契约变更。无额外生产功能。 |

**L3 接口有不兼容变化。** 仓库授权 GET、POST impact 和 PUT 使用 read、write 两个完整对象，每个有 mode、warehouseIds。仓库编号和统一版本用十进制字符串。拒绝数字编号、旧单范围报文、缺项和不合法组合。仓库行及详情提供 canEdit、canToggle。授权预览增加建档前后资格或仓库影响说明。移除、停用、恢复提供只读提示，详见 [HTTP 契约](../../administration.md#用户仓库授权)。前端与后端须配套切换。

## 4. 业务结果

- **维护范围 W 必须是查看范围 Q 的子集。** 两者均可取无、指定或全部。角色控制动作，个人范围限制对象，组织与任职不继承。指定全选只表示这批仓库，显式全部包含未来新增。新仓只按已有规则匹配，不自动改动创建者的范围。
- **集中建档。** 服务端校验当前身份、查看和新增动作、查看全部、组织及祖先有效。对已有新增动作、查看不全的用户展示转办与岗位核对两条路径。原“有新增权限却不能创建”的问题已按批准范围处理。局部查看人员继续由集中建档人员代办。缺查看动作的人仍无仓库页面入口，管理员要核对其角色。
- **集中治理。** 有效系统资格、专门授权管理动作、显式全部查看及合格目标缺一不可。用户和仓库资料读取资格独立检查。治理不要求编辑、启停或维护范围。系统账户、本人、停用目标保护不变。专项测试经办人的构造没有进入客户功能。
- **混合岗位边界。** 当前无法表达全仓资料与局部库存分别查询，也不能为资料维护和库存调整配置不同范围。不得通过扩大范围满足这类需求。未引入区域治理、组织继承、按动作任意配置、多级委派或通用引擎。

## 5. 技术实现与一致性

1. [WarehouseScopeService](../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeService.java) 的 target、inspect、save 分别核对经办资格、目标和当前方案。保存重新计算摘要。查看和维护各自判断是否扩大，替换一仓、从指定全选改为全部均按扩大处理。任一维新增不能被另一维缩小抵消。风险核对包括停用关系。
2. [WarehouseScopeStore](../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseScopeStore.java) 在两张自有表保存一个版本。查看指定时物理明细为查看集合，维护成员标为 1。查看全部且维护指定时只保存维护集合。其余合法组合没有明细。完整加载最多取 101 条识别超限，异常拒绝。首次插入依主键，后续按原版本更新并核对受影响行数。实际撤销保留双 NONE 和递增版本，未变化不写流水。
3. [WarehouseService](../../../server/src/main/java/com/platform/reference/warehouse/WarehouseService.java) 的 list、detail 按查看范围取数，choices 按建档或已有仓库编辑分别核对。create、edit、status 重新授权。列表同一快照内完成过滤、总数和分页。[Mapper XML](../../../server/src/main/resources/mapper/ReferenceWarehouseMapper.xml) 按主体、授权版本和可见性过滤，以维护资格投影逐行结果，编辑与启停的 UPDATE 同时检查范围和业务版本。授权及仓库写入锁定相应主体的授权主行。原有组织事务与单实例请求协调保留。
4. [GrantService](../../../server/src/main/java/com/platform/reference/iam/authorization/GrantService.java) 通过 User 分页与 Permission 正式关系重算成员、有效动作和重复来源。敏感确认绑定两维模式、版本及相关授权事实。办理前核对建档资格、动作与实际覆盖，不把新增动作人数说成可维护仓库人数。缺读取资格时不披露目标明细。提示不代替正式写入复核，角色及资源操作仍分别提交。
5. 主表、全部明细、版本和 [Audit 成功事件](../../../server/src/main/java/com/platform/reference/iam/authorization/WarehouseAuditAuthorizationExtServiceImpl.java) 复用主库同一事务。格式 2 的前后快照按组记录 Q 或 W 加完整编号，每组 24 个、最多各 5 组。动作、主体、目标、确认类型、摘要和版本均可核对。旧审计仍按原单范围格式解释，无静默截断。

## 6. 实际办理与易用性

使用生产构建、Chrome、真实后端和 MySQL。账户、仓库及组织均为一次性测试数据。北京和上海是使用指南的岗位示例，浏览器实际使用松江中心仓、W25、W24 等不同仓库。下表描述可观察结果。截图及批次见[索引](screenshots.md)。

| 编号 | 办理过程与结果 |
| --- | --- |
| E01 | 仅有查看和编辑两个动作时，配置查看全部、只维护 W25。实改 W25 地址，W24 只读，无新增或停用入口。另一账户兼有新增与启停动作，仍仅一仓可维护。另一仓直接编辑、启停和编辑用组织选项均返回 403。 |
| E02 | 总部资料员只有查看和新增动作，查看全部、维护不分配。在已有筛选条件下选择有效组织并建档，核对回执和详情。模拟列表刷新失败仍保留成功事实，新增仓库只读。 |
| E03 | 具有两项动作但只查看一仓时，新增不可用。页面说明集中建档、查看全部、代办和岗位核对，明确无需全仓维护。管理员把查看扩大到全部，维护保持一仓，员工刷新后可以建档。收回全部查看后再次失去资格。 |
| E04 | 一页选择、跨页保留、查看已选、复制、取消或确认同步缩小，返回修改后重新预览。核对未来覆盖和建档条件变化。先有全部查看再分配建档角色也提示影响。14 仓中移除 1 个突出差异，可查保留名单。100 个上限另由实库和单测验证。 |
| E05 | 在生效时核实两个原角色及只读角色，先把 W25 可维护改成仅 W24 可查，再解除旧角色。第一项解除时显示另一来源仍有编辑动作但无维护范围。模拟第二次解除 409，原仓未回授，新仓仍只读。复核关系后再单独办理。 |
| E06 | 两个治理会话预览同一版本，旧提交冲突后读取最新配置并对照草稿。分别模拟成功后 GET 503、字段缺失及真实 PUT 到达服务端后回执中断。区分“已保存但未加载”和“配置符合预期，本次结果未独立确认”。没有自动重放写入。 |
| E07 | 专项账户经业务开户，隔离夹具补受保护系统关系与查看全部、维护无。真实登录后为资料员办理授权，本人无维护范围。独立 HTTP 再通过正式目录停用编辑及启停，重新核对仍能授权、操作人审计正确。首户保持双 ALL。 |

**体验判断。** 查看与维护在同一窗口核对，能直接比较前后、查看仅变化项，角色调整仍需另行办理。只读行、建档转办和结果不确定均有明确提示。多角色提示可能较长，需人工观察经办人能否区分“仍有动作”和“无可维护仓库”。未观察到要求放宽范围才能完成已支持岗位的矛盾。未安排未经培训人员参与，不能据自动化断言普通用户一定看懂。

建议负责人给未看过步骤的试用人一句话“王五看全公司的仓库，只维护北京，以后新仓也只能看”。观察其能否独立完成、解释新增仓库效果、核对北京可编辑及其他仓只读，再验证取消同步收缩和回执中断时会怎么处理。

## 7. 技术验收

初判和终判均为 **V3**。修改涉及共享授权、数据库结构、存量数据转换、应用接口及事务。不涉及平台契约和发布，本批没有执行 V4 阶段退出、生产部署、平台无关历史专项、真实客户 UAT 或库存负载测试。W01–W18 及上表 E01–E07 的适用技术检查均通过。

| 编号 | 证据和判定 |
| --- | --- |
| W01 | 两维依次为无/无、指定/无、指定/指定、全部/无、全部/指定、全部/全部。服务端组合测试和实库覆盖保存、回读、实际访问。 |
| W02 | 旧字段、空指定、重复、非规范编号、数值编号及不合法包含关系被拒绝。数据库拒绝非法模式、标志、外键及重复。跨行异常和超额明细使相关请求返回 503，无错误授权。 |
| W03 | 无记录返回双 NONE、版本字符串 0，未隐式赋予任何仓库。 |
| W04 | 查看全部、维护局部，只有对应行可以编辑、启停，直接访问也遵循相同边界。 |
| W05 | 有全部范围无动作仍不能办理。角色、动作停复及撤销在原有效会话后续请求生效，缺查询时无建档资格。 |
| W06 | 同一过滤条件计算总数、页和详情。101 仓中指定 100，第二页 50 条正确，未指定详情拒绝。 |
| W07 | 编辑、启停、编辑用组织选择均检查指定仓库，旧版本冲突，失效归属不能用于新建或启用。 |
| W08 | 有查看及新增动作、全部查看、无维护时可选组织建档并核对，个人范围不变。 |
| W09 | 缺查看动作、缺全部查看、指定全选、无效组织分别拒绝。入口和处理说明见 E03。 |
| W10 | 资格不依赖维护范围和动作。单独撤去全部查看、用户读取或仓库读取，管理入口收起。目标配置、预览和保存缺相应读取动作均为 403。恢复后同会话可用。 |
| W11 | 指定全选不含后来新仓。显式全部包含新仓，维护按其独立选择生效。 |
| W12 | 两维共用一次预览、一个版本、一次提交，无非法中间组合。角色与范围独立，调岗与失败终态见 E05。 |
| W13 | 本人与受保护系统账户禁止普通授权。停用账户可收缩、撤销，指定转全部、等量替换、查看缩小但维护新增和重授均拒绝。 |
| W14 | 两个 HTTP 会话竞争首次授权只有一方成功。独立两进程保留生产请求锁，第三连接暂锁同一主行，在 performance_schema.data_locks 观察两个真实等待事务。放锁返回 200 和 409，只有胜者推进到 v2 并追加一条对应事件。 |
| W15 | 只改维护、版本往返、角色关系及启停变化使依赖旧事实的确认失效。旧客户端 400，升级前的旧版本、摘要和赋角确认 409。重复来源、实际获益人数与读取不足分别核对。 |
| W16 | 实库操作者 24569、目标 24570、v10→11，前后各 100 个 19 位标识，完整回读。20 项、最长 503 字符、紧凑 JSON 4705 字节、数据库 JSON 文本 4744 字节，均在 32 项、512 字符和 8192 字节约束内。撤去审计 INSERT 触发 503，主行、明细、版本和事件整体回滚。无变化不追加事件。旧审计保留。 |
| W17 | 新装 19+7 表、27 权限及策略、首户双 ALL v1。T05 增量、备份恢复、错误基线拦截和新应用运行见第 8 节。 |
| W18 | 生产前端、实际桌面浏览器完成 E01–E07、组织商品仓库及原管理回归。必要的故障注入见上表。 |

**并发解释。** 组织状态与仓库启用竞争、同版本资料修改各仅一个成功。并发撤权和查询按先后可见完整快照。重叠事务试验验证单个主体范围写入的版本和审计一致性，不推导多实例下跨服务授权和组织变更全部安全。实际运行仍限单实例。

### 执行与复验

macOS 26.6.2，Darwin 25.6.0 arm64。Oracle JDK 17.0.1、Zulu 21.0.6，Maven 3.8.3，Java release 17，Boot 3.5.16，MyBatis-Plus 3.5.16，Connector/J 9.7.0。Python 3.12.6、Node 22.16.0、pnpm 10.20.0、Vite 7.3.8、Chrome 158.0.8127.108、Playwright 1.62.1。Docker 预置 mysql:8.4.13，镜像 ID `07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b`，主验 Asia/Shanghai。容器仅绑定回环随机端口，数据目录 tmpfs，使用独立临时账户。用标签核对并回收。未改实际环境、平台工程或部署配置。

**取证方法。** 下列为实跑命令模式。复验时另建私有目录，使用绝对路径，设置对应 JAVA_HOME 和 PATH。WP 是本批 target/wp01，REPO 为其 repo。以 git archive 提取指定平台 HEAD 和 T05 基线，缓存仅带入第三方依赖，排除 com/platform。平台源码归档目录执行下列命令。install 只写本次本地仓库。

```bash
umask 077
mvn -B -o "-Dmaven.repo.local=$REPO" -pl platform-bom,:framework-starter-security,:framework-starter-web,:capability-user-starter,:capability-auth-starter,:capability-permission-starter,:capability-organization-starter,:capability-audit-starter -am clean install
python3 -B tools/verify-architecture.py -o -ntp "-Dmaven.repo.local=$REPO"
```

在 L3 根目录，OLD 为本批旧应用归档，APP 为各 JDK 独立复制的 server、sql 目录的上级。本轮 verify17 和 verify21 各自 clean。使用受版本管理及本次新增、未忽略的输入，两个目录内 64 份服务文件、6 份 SQL 目录文件和旧归档的 24 份开户工具文件分别与交付源逐字节核对。开户工具按原相对位置提供同批平台 key-tool。先在 OLD 用同一仓库导出并验证旧基线，后在含当前输入的独立目录重新导出。两份交付目录逐文件一致。DELIVERY 取后一次导出的 target/delivery/baseline。

```bash
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$OLD/bootstrap-tool/pom.xml" clean verify
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$OLD/server/pom.xml" clean verify
../platform-sql-exporter/export-sql.sh "$APP/sql/export.properties" -- -o "-Dmaven.repo.local=$REPO"
mvn -B -o "-Dmaven.repo.local=$REPO" -f "$APP/server/pom.xml" clean verify \
  org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom "-Doutput=$EFFECTIVE" \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree "-DoutputFile=$TREE"
python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --with-permission --delivery "$DELIVERY"
```

下文各命令按步骤选择变量。旧服务单独构建一次，两套 JDK 的工具与新应用各构建一次。JAR 为当批 reference-server-0.1.0-SNAPSHOT.jar，T05_JAR 取旧基线 JDK 21 构建，TOOL 为 bootstrap-tool.jar。前端在 web 下构建。终验 DIST 为 L3 根下 target/wp01-front-04 的绝对路径。额外独立构建至 wp01-front-04-verify，补充浏览器场景后再次构建至 wp01-front-05，比较 37 个文件一致。Node 的 PLAYWRIGHT_MODULE 指向本机 Playwright 入口，BROWSER_EXECUTABLE 指向 Chrome 可执行文件。

```bash
fnm exec --using 22.16.0 corepack pnpm typecheck
fnm exec --using 22.16.0 corepack pnpm test
fnm exec --using 22.16.0 corepack pnpm build --outDir ../target/wp01-front-04
fnm exec --using 22.16.0 node --check tests/t05-browser.mjs
```

回到 L3 根目录，每项新建临时库。R03_BATCH、BROWSER_BATCH 取未使用的单级目录名，末级由脚本创建。升级脚本依赖能读取原始 Git 修订。实际 IT 在隔离的 server 目录额外运行 `mvn -o -B "-Dmaven.repo.local=$REPO" -Dtest=MySqlConnectionIT,CredentialFailureIT test`。

```bash
python3 -Bu ops/verification/t05.py matrix "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu ops/verification/t05.py business "$DELIVERY" "$JAR" "$TOOL"
python3 -Bu ops/verification/t05.py browser "$DELIVERY" "$JAR" "$TOOL" --dist "$DIST" --batch "$BROWSER_BATCH"
python3 -Bu ops/verification/t05.py r03 "$DELIVERY" "$JAR" "$TOOL" --it-repo "$REPO" --dist "$DIST" --batch "$R03_BATCH"
python3 -Bu ops/verification/wp01_upgrade.py "$DELIVERY" "$T05_JAR" "$JAR"
```

| 最终验证 | 退出码 | 实际结果 |
| --- | --- | --- |
| 平台必要依赖及架构 | 0、0 | 128 项通过，test-only、production、transitive、reverse-test、unapproved-layer、boot-version、release 七组正反例通过。只重建本应用消费链。 |
| 双 JDK | 各 0 | 服务各 44 项、开户工具各 12 项，错误、失败、跳过均 0。T05 旧 JAR 单独 40 项通过。 |
| 包与 SQL | 各 0 | 30 份 POM、20 份平台 JAR，依赖树相同，两个应用包各自的 20 份平台依赖及 5 份 V1 源一致，未混入 local 文件。 |
| 前端 | 各 0 | 两套类型检查、31 项测试、生产构建、脚本语法及独立重建比较通过。主入口 614.34 kB，gzip 216.76 kB，保留 Vite 超过 500 kB 的提示，无新增拆包或依赖。 |
| matrix03、business03 | 各 0 | 初始化失败、锁竞争、分权、商品与组织回归、仓库动态撤销、两进程竞争、满载回读、故障回滚及重启后读取 101 仓。 |
| r03-03、browser06 | 各 0 | 显式 IT 各 1 项，凭据、敏感账户与角色、拒绝和事务回归，真实浏览器 16+34 张证据。 |
| upgrade03、upgrade17c | 各 0 | 新旧应用与两代库实际运行，JDK 21 与 17 各用独立实例，结果见第 8 节。 |
| 工作簿 | 0 | 重新读取公式和渲染，临时库实际执行模板 C42、Q08、Q10。通用单字体检查的既有提示另见第 9 节。 |

**对应制品。** JDK 17 服务 SHA-256 为 `9b82ada9b82e5cdb1543d2606040400d8ecf26c9dd50ed9819c1c5e7bf78f740`，JDK 21 为 `f3354d3057b84f3b5bd686f56aedcbb6af2ef52f5333a583d4b6b845f689fd54`。从 L3 根执行 `shasum -a 256 -c docs/evidence/wp01/artifacts.sha256` 核对本批文件。target 下的构建缓存不随源码归档，收到源码包时只核对非 target 条目，重新构建另留摘要。抽查了范围选择、集中建档指引、逐行资格、重叠来源和提交未确认等实际截图。原件保留在私有批次，源码包只有索引和脱敏记录。

**过程异常及复验。** 首次平台监听及部分容器检查受沙箱限制，获准使用本机隔离环境后通过。初次服务核对发现 SQL 文件白名单只容纳原两份，改为精确列出四份 SQL。新增两项影响说明用例因数字前空格与实际文案不一致失败，保留数量和范围断言后重新跑双 JDK。浏览器首轮取消同步缩减时原生勾选未复原，已修正并验证取消、再次预览和保存。补充资料读取测试时，缺用户读取的目标查询曾返回 404，现于用户查询前主动校验读取动作，按同一 403 处理。最终门禁使用修正后的新批次，不使用中间成功结果覆盖失败项。另在修正读取入口前用 JDK 17 隔离包运行 `python3 -Bu ops/verification/time_01.py "$DELIVERY" "$JAR" "$TOOL" UTC` 退出 0，作为时区附加观察，未作为最终包门禁。

## 8. 数据库双路径

**路径 A · 全新部署。** 五份平台 V1 原件不变。[V001](../../../sql/initialization/V001__create_reference_tables.sql) 在主表改用 read_mode、write_mode 和 version，明细新增非空 can_write，主键、索引、外键和 CHECK 配套。[V002](../../../sql/initialization/V002__init_system_permissions.sql) 仍从首次开户事实解析主体，写首户 ALL/ALL v1、无明细，保持 27 条目录、系统绑定与策略，未添加治理账户或库存动作。首户、写锁、门闩、凭据、INSERT 缺失或重复执行等失败未污染既有权限。双并发初始化只有一笔提交。运行身份 23 项越界操作被拒绝。

**路径 B · 标准 T05 升级。** 仅限与本批 T05 旧结构及 GLOBAL 规则相符的 MySQL 8.4 专库。使用[操作说明](../../../sql/upgrade/README.md)逐项核对，先停前端、后端、任务和外部写入。独立备份并另库试恢复。获准 DBA 校验库名和实例 UUID，执行[前后核对 SQL](../../../sql/upgrade/WP01__review_warehouse_access.sql)，逐人确认影响后撤旧 mode 列更新权限。专用连接执行[增量 SQL](../../../sql/upgrade/WP01__upgrade_warehouse_scope.sql)一次。确认 T05_CHECKED 和 WP01_CHECKED、核对结构及数据、补授两列必要权限并验证，再切换配套版本。DDL 分段提交，首错保持停写，保留失败现场，按指南从验证过的备份恢复到干净目标，禁止盲目重跑、以事务回滚承诺恢复或覆盖新增业务写入。

- 原 NONE、SPECIFIED、ALL 等值复制到两维。指定集合保持，原指定明细 can_write=1。已有主记录版本加 1，含撤销记录。无主记录仍缺失、版本 0。旧确认另以新摘要规则隔离。保留原业务时间、操作者及历史审计，不重跑开户或角色授权。
- 独立实库读取原 Git 修订校验旧 V001/V002。旧应用建立账户、角色、停用与撤销、组织任职、商品、仓库和历史审计。备份恢复 26 表有序数据一致。两张范围表 SHOW CREATE 与新装相同，另 24 表转换前后数据逐字节相同。错库、错实例、会话限制、异常数据、部分 DDL 和重复执行被阻断。实际使用新版本登录、建档、跨仓读取、局部维护、撤销和两代审计回读通过。
- 每批 8 个测试账户、7 份范围、2 条指定明细。4 人须核对潜在维护范围，1 人原有新增动作和全部范围但没有查看动作，新版不能建档，实际返回 403。该收缩专门用于验证并已识别，无其他非预期差异。没有擅自补动作或删改角色。**数字只属于测试数据。** 实践库仍须由负责人逐人决定是否转办、另办岗位调整或收回潜在维护。资格变化未确认不得切换。
- 对账用的 User、Permission 读取仅限获准 DBA 在停写窗口核对必要事实。应用继续用公开 API。现有客户自定义结构、任意历史版本、滚动混跑和自动回滚均未覆盖。

## 9. 文档、治理和清单

更新 README、AGENTS、架构、后台管理、接入指南、部署说明、路线、状态及本报告。新规范要求按部署和兼容需要维护完整新装与指定版本增量，写明顺序、数据保护、检查与恢复，按风险验证终态一致，保留已发布迁移历史，禁止擅自升级实际环境。

[标准部署 Checklist](../../../标准部署Checklist.xlsx) 沿用三页，新装 22 步，另设 U1–U6。以表格工具在内存副本变更输入、空值恢复、单独填写完成栏，重算并比对未改公式、验证规则及保留格式。C42 只给两个模式、版本及两个修改审计列 UPDATE，验证能写、能回滚且不能改 create_by 或删除主表。Q08 单行确认首户，Q10 核对真实应用两次授权事件 0→1→2。未使用 Excel 客户端。通用 check_style.py 对原版和新版同样返回 1，保留原模板主题、默认和代码字体混排，样式与主题原件一致，无新增偏差。用本批私有目录内的 extract.mjs 在内存副本重算并读取模板 C42、检查表 C9 和 C11，执行 `python3 -Bu "$CHECKLIST_LAB/check-verify.py"` 复验。脚本和原始输入只作本机临时验证，复验可在隔离库按清单使用独立运行身份操作，核对上述相同终态。

## 10. 交付边界

本轮交付可供复核，未暂存、提交、推送、合并、发布或部署。上游契约与依赖不变。普通管理员实操体验、实际环境升级及负责人接受未执行。WP02–WP05、L3-T06、L2-T15 未启动。后续库存须另核动作、维护范围、历史组合、负载和事务，不能把当前仓库授权自动视为库存授权。待真实需求再评估分域范围，不建议为本工作包建设通用迁移平台、权限分析中心、自动调岗或多级委派。
