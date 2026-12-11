# L3 首次账户初始化辅助工具建设专项 · 2026-12-11

## 负责人接受与正式关闭

**2026-12-11，负责人接受本专项原 V2 技术验收 PASS，认可 BST01–BST20 全部通过，正式关闭（CLOSED）。** 原“首次账户初始化及应用启动体验优化”已按批准的精简范围完成，仅封装首次开户，不再补建日常启动脚本。负责人实际使用后提出的 [CLI 交互及排版优化](../../roadmap.md#延期处理事项)仍未解决，低优先级延期处理，不影响本次关闭或后续研发。

负责人认可 Shell + Python 辅助既有 Java 入口的方案。工具可选，正式容器化交付可直接调用 Java。独立虚拟环境可在同机同路径复用，跨机按依赖声明重建。Connector/Python 固定为 9.4.0，升级须复验内部握手方法、无 TLS 拒绝及首次认证。预检仅覆盖可信本机回环 TLS 加密，不验证远程证书身份，也不能替代 Java 业务校验。

部署授权与数据库分权继续有效。Shell 仅清理本轮自有临时资源，结果未知禁止自动重试，已提交的账户、凭据及门闩不得由 Shell 回滚。外部批准撤回和专用数据库账号处置仍由部署方负责。

本次仅作 V1 治理核对，未重跑运行测试。下文保留签核前原文、实录、未执行项及跨平台限制。后续任务仍须独立授权。

## 签核前的技术验收结论

**技术验收 PASS，初判和终判均为 V2，待负责人复核，未正式关闭。** 在下述受信开发环境及分权条件内，BST01–BST20 和目录补充项已取证。实际交互由 PTY 驱动，负责人手工体验和最终接受另行确认。没有启动 Review R-02、T04–T10、L2-T15 或发布。

## 基线和范围

| 工程 | 分支与 HEAD | 本轮前后状态 |
| --- | --- | --- |
| platform-reference-app | dev · `43bff01d6817ea61befba53342af1b1065c82ea4` | 入口时 roadmap、status 已有未暂存的前序签核修改，原文保留。仅在这两份现行文档上更新本专项及后续范围，另改 getting-started，新增工具目录、联合验证及本记录。暂存区为空。 |
| platform-parent | prod-L2-20261202 · `56d7d3c097261e681d77253b25873024d97c0328` | governance 下 auth-key-tool.md、status.md 已暂存，保持原状。 |
| platform-sql-exporter | main · `b0d5bc655f66f8393e4fb1f75eb798ee6dc2bdd3` | 干净。仅读取已有 reference-app SQL 交付。 |

遵循全局和相关工程 AGENTS、Engineering Assets 1.0.0 的 SH01–03、EV01–04，以及 Java 安全、持久化、异常、配置和交付专项。参考 [L3 设计](../../architecture.md)、[现行接入](../../getting-started.md)、[研发路线](../../roadmap.md)。此前 T03、JAVA-NAME-01、USER-AUTH-PC-01、R-01、Auth 密钥工具及 CLI 优化的关闭记录未变。没有沿用历史 PASS 代替本轮证据。

影响限于应用外的一次性操作。未改 Java、POM、SQL 原件、运行配置、共享认证、授权机制、事务、API/SPI、Auth 工具、工程规范或历史报告。未新增 Module、独立仓库、日常启动脚本或容器部署实现。无暂存、提交、推送、发布、生产部署。未重跑平台全量、双 JDK、浏览器竞态、历史整改全矩阵和 V4 发布门禁，因这些机制及前端未改变，本轮用所需模块、真实制品、数据库和普通 HTTP 会话核验实际上下游。

## 运行证据

macOS 26.6.2 arm64，Bash 3.2.57，CPython 3.12.6，OpenSSL 3.6.4，OpenJDK 17.0.1，Maven 3.8.3。经批准在忽略目录创建项目 venv，仅安装 Connector/Python 9.4.0。Linux aarch64 使用已有 Temurin 17.0.21.1 JRE 和经批准的 python:3.12-slim（Python 3.12.16、Bash 5.2.37），隔离容器内以同版本通用 wheel 离线安装。MySQL 8.4.13 采用 T03 夹具独享 tmpfs 实例、随机秘密及回环端口。应用 Boot 3.5.16，Connector/J 9.7.0。

从上述两个 HEAD 导出平台及应用 server 源外副本，未带入开发者的 application-local.yml。复制本机 Maven 依赖缓存到临时目录，移出其中 com/platform 旧快照。以下为实际命令的可复验形式。PARENT、SERVER、REPO 分别为源外平台、应用 server 和独立仓库。JAR 指向本批次可执行制品，DELIVERY 为已审核的 reference-app 交付目录，KEY_TOOL 为现有 auth-key.sh，WHEEL 为已核对的 9.4.0 通用 wheel。验证脚本只应用于已获准的隔离 Docker 环境。

```bash
mvn -B -o -Dmaven.repo.local="$REPO" -f "$PARENT/pom.xml" \
  -pl :platform-bom,:framework-starter-web,:framework-starter-mybatis,:framework-starter-security,:capability-user-starter,:capability-auth-starter -am install
mvn -B -o -Dmaven.repo.local="$REPO" -f "$SERVER/pom.xml" verify dependency:tree
python3 -B ops/verification/t03_artifacts.py "$REPO" "$JAR" 0.2.0-SNAPSHOT --delivery "$DELIVERY"
/bin/bash -n bootstrap-tool/bootstrap.sh
py=.local/bootstrap-venv/bin/python
"$py" -B -m unittest discover -s bootstrap-tool/tests
"$py" -B ops/verification/bootstrap_tool.py "$DELIVERY" "$JAR" "$KEY_TOOL"
"$py" -B ops/verification/bootstrap_tool.py "$DELIVERY" "$JAR" "$KEY_TOOL" --recovery --linux "$WHEEL"
git diff --check
git diff --cached --check
```

- 平台定向构建测试 103 项、L3 16 项，失败、错误、跳过均为 0。核对依赖树、14 个嵌套平台 JAR 和交付清单 4 份 SQL 逐字节一致。无本机 local 资源。JAR SHA-256 为 `569cfdc66497924dce71c7c979fac0356a0cd6e42550038ffbd1d6c2674c28f8`。已有项目 target 只用于发现和取消测试，未作为本轮实库制品。
- 13 项工具自测通过。两个独立联合验证进程均退出 0。首次认证使用 caching_sha2_password，未预热或修改认证插件。另建一次性 MySQL，指定空 tls-version，由容器内 Unix socket 核对服务端状态，预检通过 TCP 收到 DB_TLS_FAILED、退出 2，实例已回收。无 TLS 的首次探测因 TCP 管理连接无法证明就绪而中止，未凭此判定拒绝。
- 评审包在源外临时目录生成，核对八个工具文件、入口执行位、.local、缓存、日志、批准及密钥排除。ShellCheck 本机不可用，采用 bash -n、实际运行及人工代码核对。未验证其他 OS、Python 小版本、JDK 21、生产远程 TLS 或未来应用镜像部署。Linux 证明独立工具非交互开户，完整向导 PTY 和 Web 闭环在 macOS 上验证。
- 初次用本机默认仓库编译缺少 PASSWORD_TOO_LONG、PASSWORD_INVALID_FORMAT，改用上述隔离来源。平台 WebSecurityErrorDispatchTest 首次因沙箱拒绝监听报错，获准后离线复跑通过。既有 Python 8.4.0 明文首次认证返回 2061，最终固定 9.4.0 且双端强制 TLS。macOS 绑定未监听端口实为超时，改用已释放端口测拒绝、只监听不响应测超时。Bash 3.2 中文标点紧邻变量导致提示乱码、规范行缓冲丢失长输入换行，分别以变量边界和非规范无回显读取修正并复验。
- Linux 首次容器内联网安装失败，改用离线 wheel。docker cp 保留宿主 UID 501，作业 UID 0 被工具拒绝。只由测试投递方调整容器内审批副本所有者后成功，工具和 Java 的同用户要求保持不变。容器和随机测试材料已回收。真实执行时仍由部署方控制身份、父目录和作业环境。

## BST01–BST20

| 项 | 结果及证据 |
| --- | --- |
| 01 | PASS。项目根、工具目录及无关 cwd 调用，中文帮助、分步向导、未知参数和无终端拒绝。 |
| 02 | PASS。实际检查 OS、Bash、Java、Python、驱动、JAR 及临时空间。损坏 JAR 在收密前拒绝，Linux 无密钥工具可 SKIP。 |
| 03 | PASS。PTY 指定不存在的解释器，帮助、返回、取消正常。缺驱动时拒绝默认安装，无自动安装系统组件或迁移。 |
| 04 | PASS。批准后创建项目专用 venv 并复用。显式解释器、缺版本、离线 Linux 安装均核验。 |
| 05 | PASS。真实 Boot JAR，长中文路径副本多候选停止，排除 sources/javadoc/original，明确选取及单一发现成功。测试进程断言仅 -jar、制品路径、--bootstrap-admin，制品及 Java 摘要变更阻止执行。 |
| 06 | PASS。端口 65536 当场拒绝，非法主机、非 local、附加 JDBC 字段、错误类型、保留账号和控制字符受控拒绝。 |
| 07 | PASS。独立副本对新 MySQL 账号完成 TLS、认证、选库及 SELECT 1，结果和退出状态一致。 |
| 08 | PASS。实测 AUTH_FAILED、ACCESS_DENIED、NOT_FOUND、CONNECTION_FAILED、CONNECTION_TIMEOUT。PTY 改密码和库名后重检。测试拒绝空、乱码、未知或冲突回执。 |
| 09 | PASS。同一参数派生驱动配置和 JDBC REQUIRED，真实两个库各自提交。故意传入错误 Spring URL、Profile、JSON、JVM 选项未改变目标。无 TLS 实例被拒绝。仅承诺可信回环加密，不验证远程证书身份。 |
| 10 | PASS。新目录层级下发现真实工具，init 安装、显式 check 复核、回车拒绝跳过、yes 确认、无工具 SKIP 实际开户及待办提醒。 |
| 11 | PASS。PTY 从授权返回密钥再返回连接，切至无权限库后必须重验。重新指定原库通过，安装密钥后取消，密钥清单仍在，业务状态 0/0/0。 |
| 12 | PASS。PTY 随机密码无回显、不一致重收。中文、引号、反斜杠及首尾空格经 Java 管道开户后实际登录。字面 :q、1600 字节、非法 UTF-8、NUL、缺行和多行测试。测试进程检查 argv、批准文件及账户秘密环境隔离。 |
| 13 | PASS。临时 700/400、中文及转义字段通过真实 Java。外部缺文件、非法字段、错误模式、所有者、确认后内容变更均拒绝。外部原件字节和权限保持。 |
| 14 | PASS。实际 Java 返回匹配审批的成功回执，可信夹具核对账户、凭据及关闭门闩绑定一致，部署主体正确。 |
| 15 | PASS。真实 TOO_SHORT 退出后 0/0/0，确认仍获授权后成功为 1/1/1。撤销测试角色凭据写权限时回滚到 0/0/0，工具保守返回 5。重复开户 CLOSED，保持 1/1/1。 |
| 16 | PASS。真实执行中 TERM 后子进程结束、退出 5、0/0/0。代理丢弃真实成功回执后 5、1/1/1，未自动重试。测试替身在临时批准已投递后触发 INT/TERM 并核对回收，模拟提交成功后混入未知文件，退出 6 并保留文件。清理故障为模拟证据。 |
| 17 | PASS。仅测试夹具锁定专用账号并核验 MySQL 3118、撤回批准。普通 JVM 使用独立 runtime 账号，未注入部署目录、引导开关或命令。 |
| 18 | PASS。原生 Web JVM 使用已安装密钥及新账户。匿名 401、登录 200、在线身份 200、注销 204、未过期原令牌 401。 |
| 19 | PASS。macOS PTY 与批处理、Linux 独立副本非交互真实开户、无终端拒绝、敏感输出及路径测试通过。 |
| 20 | PASS。目录、路径、文档链接、交付排除、历史记录、暂存和新增文件逐项核对。ops 下只有验收夹具，没有另一套开户实现。 |

## 实际输出摘录

以下取自多次 PTY 和非交互运行，省略路径与中间重复行。账号及编号均为隔离测试资料，无密码或私有材料。

```text
【1/6 运行环境】 darwin25 · Bash 3.2.57(1)-release
[FAIL] 缺少固定驱动 mysql-connector-python==9.4.0
  1 安装至新环境  2 更换解释器  3 重新检测 > 1
仅在以下新环境安装 mysql-connector-python==9.4.0，需要联网，失败后保留现场。
  确认创建并安装？输入 yes [no] >
  1 安装至新环境  2 更换解释器  3 重新检测 > :q
[取消] 未执行新的开户。已安装密钥保留。

[PASS] Python 和驱动 9.4.0
[PASS] Java
[PASS] L3 应用结构，请另核对来源
【2/6 数据库 · 仅可信回环开发，TLS 加密，不验证证书身份】
  明确输入 Profile local > local
  数据库地址 [127.0.0.1] >
  数据库端口 [3306] > 65536
端口范围 1–65535
DB_AUTH_FAILED 身份认证失败，请核对账号、密码及登录来源
DB_CHECK_OK 数据库连接、认证和 SELECT 1 通过
【3/6 Auth 密钥】
[PASS] 密钥目录
【4/6 部署授权】
【5/6 设置首次账户密码】
两次密码不一致
【6/6 执行确认】
  [PASS] 预检 127.0.0.1:50424/t03run · bootstrap · TLS REQUIRED
  确认执行开户？输入 yes [no] > yes
[FAIL] USER_PASSWORD_TOO_SHORT · 新密码长度不能少于15个字符
[PASS] 本轮临时授权已清理
[PASS] 首次账户已创建 userId=1 approvalId=BST-QA
[PASS] 本轮临时授权已清理

[警告] 跳过 Auth 签名密钥准备不会影响首次账户创建。但后续正常启动认证服务前，必须准备有效的 RSA 签名密钥并配置正确的密钥目录，否则应用可能无法正常启动或提供认证服务。
  --bootstrap-admin · 非 Web · Profile local
  [PASS] 预检 127.0.0.1:3306/t03browser · bootstrap · TLS REQUIRED
  [SKIP] Auth 密钥
  授权来源  /deployment
  部署主体 73001 · 审批 T03-VERIFY · 账户 qa.first · 显示名 验收账户
  成功后一次性门闩永久关闭。首账户仅获得本人登录能力。
[PASS] 首次账户已创建 userId=1 approvalId=T03-VERIFY
[SKIP] Auth 密钥
正常启动前必须补齐有效 RSA 签名密钥和目录。
```

操作与故障处置以[独立指南](../../../bootstrap-tool/README.md)为准。工具不判断生产授权真实性，不代 DBA 撤权，也无法在不可捕获中断时保证清理。结果未知必须先核对可信数据库终态。
