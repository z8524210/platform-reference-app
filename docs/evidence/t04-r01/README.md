# L3-T04-R01 首次管理授权 SQL 精简专项

2026-12-12，初判 V2，终判 V2，**R01–R12 技术验收 PASS，待负责人复核**。范围限于 L3 首次授权 DML、两处实库夹具和交付说明。首账户发现及审计输入发生变化，需真实验证事务、锁、失败保护和授权结果。最终差异未改变共享授权机制、运行时 API、表结构、依赖或构建，影响可由实际开户、部署及运行入口隔离验证。

负责人已在独立开发库完成简化版 v2 的正向初始化实践，并反馈旧版参数重复和同连接临时表残留问题。此项为**负责人人工证据**。下列本轮独立测试只访问新建的临时实例，未连接实践库。[T04 原 V3 报告](../t04/README.md)及其 A01–A16、旧版 SQL 摘要与审批负例保留历史口径。T04 人工实践继续，T04 和 Review R-02 均未正式关闭。

## 交付和兼容性

开工基线为 platform-reference-app 的 `dev@f83e2a2a9de262de391f5d0f9562f325997644ef`，工作区、暂存区干净。按全局及工程 AGENTS、Engineering Assets 1.0.0 的 EV01–04、JD03/05/06/08/09、SH01–03 核对。负责人明确批准在原路径调整尚处于人工复核期的应用 DML。已部署客户保留旧版原件和执行历史，不能因摘要变化重跑。能力模块冻结 SQL 全部保持原件。

| 文件 | 本轮修改 |
| --- | --- |
| [sql/initialization/V001__init_system_permissions.sql](../../../sql/initialization/V001__init_system_permissions.sql) | 同主体零参数初始化，锁内取数、提交后回执、首尾清理 |
| [ops/verification/t04_mysql.py](../../../ops/verification/t04_mysql.py)、[ops/verification/t04_mysql_matrix.py](../../../ops/verification/t04_mysql_matrix.py) | 随机自增起点与部署主体、直接运行 V001、异常和并发断言 |
| [README.md](../../../README.md)、[bootstrap-tool/README.md](../../../bootstrap-tool/README.md)、[docs/getting-started.md](../../getting-started.md)、[docs/t04-deployment.md](../../t04-deployment.md) | 统一分权、开户、核对、授权、撤权及启动流程。开户工具只更新说明 |
| [docs/status.md](../../status.md)、[docs/roadmap.md](../../roadmap.md)、本记录 `docs/evidence/t04-r01/README.md` | 复核状态、延期范围和独立证据 |

旧流程在同一连接拼接七项 SET。新版直接运行校验过的 SQL 原件。删除外部 `approved_schema`、`approved_server_uuid`、`approved_username`、`approved_first_id`、`approved_boot_actor`、`deployment_actor`、`change_id` 及对应格式、匹配断言。实例和库仅在回执展示，首账户及用户名由门闩和账户关联读取。部署主体变量改为内部清空后从 `closed_by` 取值，审批及变更编号留在发布流程。旧版参数负例已随契约移除，目标核验移交部署方。

只适用于**已批准且开户与初次授权由同一部署主体完成**的部署。不同主体须另备符合真实审计要求的 SQL。事前确认实例、库、获批账户、实际执行者及既往发布记录，历史对象全被删除时空库状态不足以证明首次部署。用一个专用连接，禁自动重连，首错停止并回滚或断开。单句失败可能留下活跃事务，继续提交可能产生部分结果。提交中断或回执丢失先查终态。此脚本不用于恢复管理员。

## 本轮实测

macOS 26.6.2，Python 3.12.6，Maven 3.8.3，JDK 17.0.1，Boot 3.5.16。两套独立 Docker MySQL 8.4.13，tmpfs、随机标签、随机回环端口和独立数据库身份。每套各有 t04run、t04matrix 空库，均按清单部署五份 SQL，确认各 13 张表。mysql 使用 `--batch --skip-force --skip-reconnect`。以下四项计数依次为权限定义、角色、角色权限、主体角色。

| 项目 | 结果 | 证据 |
| --- | --- | --- |
| R01 | PASS | 正式 SQL 去除注释、空行后与附件 v2 逐行一致。正向入口直接传入文件内容，不预置参数。 |
| R02 | PASS | 第一套 t04run 正式 JAR 开户后，deploy 在空权限状态提交，角色 ID 为 1。两类专用账号锁定后新连接均报 3118。 |
| R03 | PASS | 两套实际首账户 ID 分别为 5246、63636。GLOBAL 分配均指向门闩账户，第一套实际登录的本人 ID 为 5246。 |
| R04 | PASS | 实际 closed_by 分别为 212392、267640。14 条定义、1 条角色和 1 条主体分配的 create_by、update_by 全部吻合。角色权限表无该字段。矩阵核对九列回执和 UTC 时间，Permission 应用审计为 0。 |
| R05 | PASS | 未开户、门闩缺失或未闭合、孤儿账户、停用、缺凭据均报 FIRST_ACCOUNT_NOT_ELIGIBLE。缺写锁报 PERMISSION_LOCK_MISSING。预置旧会话值未放行。主体或资格版本置零由实际 CHECK 拒绝（3819）。孤儿仅在独立 DBA 夹具连接构造。 |
| R06 | PASS | 重复执行报 ALREADY_MATCHES_VERIFY_CHANGE_HISTORY。已有目录、两种作用域同名角色、说明漂移、角色停用、撤销角色权限、撤销主体、两类均撤销都报冲突。每项比较前后五表全行，无覆盖、启用或重授。独立增量夹具亦未恢复撤权。 |
| R07 | PASS | 矩阵撤回最终分配 INSERT，1142 后四表为零。另在第二套 t04run 对内存副本在 COMMIT 前查询到 14/1/14/1，再插入重复断言键 INCOMPLETE_ADMIN_ASSIGNMENT，1062 退出 1，无成功回执。断开后独立连接为 0/0/0/0。正式原件重试成功。 |
| R08 | PASS | 两个部署会话各预建两张同名旧临时表，插入一条未提交角色后接原件。旧事务回滚，无遗留角色和 1050。 |
| R09 | PASS | 提交回执之后、断开之前，在原连接直接重新创建两张同名临时表均成功。 |
| R10 | PASS | 第三连接短暂持写锁，performance_schema.data_locks 实际观察到两个线程同时等待该记录。释放后一个退出 0 且 COMMITTED，另一个因一致状态退出 1，最终 14/1/14/1。 |
| R11 | PASS | 原目录块逐字不变。实库逐项比对旧版 14 个编码、名称、说明、启用状态及 GLOBAL system-admin 关系。第一套 runtime 启动后登录、本人、权限上下文、权限目录、用户列表均 HTTP 200，生效集合与目录相同。 |
| R12 | PASS | 实跑部署指南两组只读查询，核对回执、审计与授权。核对入口、相对链接、治理状态、旧参数引用及完整差异。[管理说明](../../administration.md)已指向部署指南且无旧步骤，保持原文。 |

## 复验入口与来源

在源外私有目录解出 `git archive HEAD server`，复制当前 sql 目录，排除本地忽略配置。执行 `mvn -B -o -f server/pom.xml verify`，编译打包成功，25 项测试通过，失败、错误和跳过均为 0，含 AccessContextTest。使用本地 Maven 仓库 0.2.0-SNAPSHOT，逐字节核对 JAR 内 User、Auth、Permission Starter 与仓库一致，并逐一比对包内 SQL 与现有导出原件。没有沿用历史构建结论。

| 对象 | SHA-256 |
| --- | --- |
| 基线 V001 | `f4d2694507d7f072fe96c735433d9055d8b8a2399ee6b47803622d098186f77f` |
| 负责人 v2 | `78ca82f6a2bb626722491013e441b306c902ec908838250ea97974c23124d0ff` |
| 正式 V001 | `0f389ebe87f9dfeea2a64c912e0bf14efdd474008780fe4990f1824969c0672e` |
| 本轮 server JAR | `d728d0b7fe1e9d91ca3283e5476ace6026b2ad221a21a1ae970ef8c4a485e9f0` |
| 能力交付 manifest.txt | `232e5e66ef268db538217feb6b75d758267c0850527fcc6c252a3ea7a30414e0` |

在 L3 根目录执行以下入口。A、B 分别表示两次 start 返回的独占目录，JAR 表示本轮构建的绝对路径。

```bash
(cd target/delivery/t04 && shasum -a 256 -c checksums.sha256)
python3 -m py_compile ops/verification/t04_mysql.py ops/verification/t04_mysql_matrix.py
python3 ops/verification/t04_mysql.py start
python3 ops/verification/t04_mysql.py provision "$A" target/delivery/t04
python3 ops/verification/t04_mysql.py bootstrap "$A" "$JAR"
python3 ops/verification/t04_mysql.py initialize "$A"
python3 ops/verification/t04_mysql.py start
python3 ops/verification/t04_mysql.py provision "$B" target/delivery/t04
python3 ops/verification/t04_mysql.py matrix "$B" "$JAR"
```

另用一次性 Python 探针完成 R07 提交前重复键、R11 运行入口和 R12 文档 SQL。A 使用 t03_http.server 启动回环 JAR。首次使用按名称保存 Cookie 的 T03 客户端和随后使用随机后端端口作为 Origin 的客户端均收到 403。改用 T04 客户端的 CookieJar 与应用已配置的回环 Origin 后验证通过，未调整服务端校验。B 在 t04run 用 Lab.boot 开户，探针仅修改内存字符串，故障后用 Lab.initialize 执行原件。两套均已分别执行 `python3 ops/verification/t04_mysql.py stop` 加对应工作目录，回收容器和私有输入。

## 停止点

本轮未验收 Navicat 或其他 GUI 版本。未改变前端、JVM 生产实现、公共契约、能力 SQL、exporter 或密钥与开户工具实现，未重跑双 JDK 全量、浏览器、密钥轮换、开户工具历史专项。仅在[路线](../../roadmap.md#延期处理事项)登记人工实践后评估 Java 化及工具稳定后整理 Checklist。交付时 9 个已跟踪文件未暂存、1 个新增记录未跟踪，暂存区为空。未提交、推送、发布或启动 T05，等待负责人复核。
