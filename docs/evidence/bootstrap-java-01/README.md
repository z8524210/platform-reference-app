# BOOTSTRAP-JAVA-01 首次账户初始化工具技术验收

2026-12-13 · **治理 V1 一致性检查通过，工具初判 V2、终判 V2，BJ01–BJ24 技术验收 PASS**。负责人尚未接受或关闭本专项。实际终端体验及人工复核仍待办理。

[操作手册](../../../bootstrap-tool/README.md) · [首次接入](../../getting-started.md) · [后续 SQL](../../t04-deployment.md) · [测试输出摘录](results.txt) · [制品 SHA-256](artifacts.txt) · [工作区文件清单](files.txt)

## 授权、基线与边界

[当前状态](../../status.md)、[L3 路线](../../roadmap.md)、[平台状态](../../../../platform-parent/docs/governance/status.md)与[平台路线](../../../../platform-parent/docs/governance/l2-roadmap.md)已对齐负责人决定。接受 T04 原 V3 PASS 及人工实践，正式接受并关闭 T04-R01、R02、R03 和原 Review R-02。接受原始证据归档及工作空间 ZIP 优化 V1 PASS（E01–E10）。保留 R02 强制凭据交接的历史验收，现行按 R03 范围确认和 V004 部署。权限管理整改收口。原 CLI 延期项转入本次单项授权。T04 整体待工具验收和标准部署 Checklist 完成后再收口，Checklist 未启动，T05 未授权。

| 仓库 | 分支 | 开工 HEAD | 本轮范围 |
| --- | --- | --- | --- |
| platform-reference-app | dev | `cf698fb89584090d0b2c2e7750c5bfc57e8b5c71` | 新工具、验证入口、使用说明、治理及本报告，server 只增加打包声明 |
| platform-parent | prod-L2-20261202 | `5022bc85e7e8ee2dfb7cf917eb9b64426ecb6981` | 两份治理文档 |
| platform-sql-exporter | main | `0e9ba40c4de7a42d66b1c5f5a7f17b631fec9adb` | 无变更 |

三仓开工工作区和暂存区干净。交付时分支与 HEAD 未变，暂存区空，未提交、推送、发布或部署。核对全局和工程 AGENTS、Engineering Assets 1.0.0 的 Java、Shell 与验证规范，以及 [BST01–BST20](../bootstrap-tool/README.md)、原运行器、BootstrapCommand、DeploymentApproval、ReferenceApplication 和密钥脚本。历史结论仅作基线，本次工具结果均来自新执行。

V2 的依据是变更限于独立本机客户端和目标应用兼容声明。未调整 L2 公共 API/SPI、业务鉴权、授权来源、秘密传递通道、开户事务、门闩、表结构、V001–V004 或 Web 入口。终端输入、驱动和进程管理均有变化，补做双 JDK、独立客户夹具、实库并发与回滚、中断和丢回执、启动和登录验证。未把隔离试验扩大到原 T04 权限全矩阵、前端、SQL exporter、全部密钥轮换、L0–L2 无关模块或 V4 商业发布。未访问负责人实践库、既有密钥和本机虚拟环境。

## 制品与设计决定

[独立 POM](../../../bootstrap-tool/pom.xml) 构建 `com.platform.tools:bootstrap-tool:1.0.0-SNAPSHOT`，release 17。14 个生产 Java 源文件按交互、制品、JDBC、密钥、授权、进程及回执分工。入口 `com.platform.bootstrap.BootstrapCli`。在 L3 根目录构建，部署时只需工具 JAR 和已核准的应用 JAR。

```bash
mvn -B -f bootstrap-tool/pom.xml clean verify
java -jar bootstrap-tool/target/bootstrap-tool.jar --help
java -jar bootstrap-tool/target/bootstrap-tool.jar --jar "$APP_JAR"
```

本机另放置已验证的 JDK 21 构建组合于 `target/bootstrap-java-01/`，未覆盖 `server/target`。两份制品摘要见索引 JDK 21 行。运行要求可信 macOS/Linux UTF-8 POSIX 环境、可用 JNI 及 Java 17 或 21。受信任的终端需能关闭回显。已完成开户的实例不要再次执行。

| 依赖及许可 | 用途与核对 |
| --- | --- |
| JLine reader、terminal-jni 及传递的 terminal、native 4.7.1，BSD-3-Clause | 中文编辑、补全、关闭回显。核对 [版本记录](https://github.com/jline/jline3/releases) 和 [公开公告](https://github.com/jline/jline3/security/advisories)，只装配本地终端，禁用历史，未引入远程 Shell 服务。保留 LICENSE-JLine.txt。 |
| MySQL Connector/J 26.10.0，GPLv2 + Universal FOSS Exception 1.0 | 经典 JDBC，排除 X DevAPI 的 protobuf-java。比对 [Oracle 2026 年 10 月 CPU](https://www.oracle.com/security-alerts/cpuoct2026.html) 列出的 26.7.0 影响项和 [26.10.0 发行说明](https://dev.mysql.com/doc/relnotes/connector-j/en/news-26-10-0.html)。包内保留 LICENSE。应用仍沿用 Boot 3.5.16 管理的 9.7.0，两个驱动分 JVM 工作。 |
| Maven Shade 3.6.2、Antrun 3.1.0，Apache-2.0 | 合并 JDBC 服务声明、生成可执行包、校验脚本。仅构建期使用，参考 [插件说明](https://maven.apache.org/plugins/maven-shade-plugin/plugin-info.html) 和 [Maven 安全信息](https://maven.apache.org/security.html)。clean 3.4.1、resources 3.3.1、compiler 3.14.1、Surefire 3.5.6、jar 3.4.2 同为 Apache-2.0。 |
| JUnit Jupiter 5.12.2，EPL-2.0 | 测试作用域，用于契约及故障回归，未打入工具。 |

版本核对和实测不保证不存在安全问题。对外再分发前须另行评估驱动许可、例外适用性、第三方声明及源码交付条件。本轮未做商业授权或发布判断。

唯一密钥源码为 `platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh`，SHA-256 为 `f5f5b091526dc0a14160e7968a615284c93215f1d9e77f0de31564c3dc96c922`。process-resources 验源、强制复制，verify 对比最终条目。运行时仅 init/check 才私有释放并核对摘要，通过参数数组调用原脚本，校验退出值及标准输出的规范路径。密钥安装独立于开户，失败或取消均保留。未修改脚本、复制可编辑实现或打入私钥。

应用声明 `Platform-Bootstrap-Protocol: 1`，需具有实际可执行入口。旧包缺声明直接拒绝，须重新构建或按受控原生流程办理。声明不担保来源和行为。操作者独立核对来源、版本及摘要，工具不试运行未知应用。执行前复查应用、当前 Java、密钥和批准信息。可信目录在整个调用期间仍须防替换。

原生产入口 bootstrap.sh、runtime.py、check_database.py、requirements.txt 已在 Java 方案验证后移除。自动化改为 `--check-db` 的一行管道或 `--non-interactive --confirm` 的两行管道。原预检 JSON 入参改为显式非秘密参数和管道，保留 JSON 结果。移除 --java、--python、--key-tool，继续接受限定的 local 和回环参数。自动开户必须有外部批准及 check/skip。Python 只用于开发验证。

## BJ01–BJ24 逐项结果

[JVM 契约测试](../../../bootstrap-tool/src/test/java/com/platform/bootstrap/ContractTest.java)覆盖入口、子进程、短超时、回执、资源归属和异常分类。[黑盒测试](../../../bootstrap-tool/tests/)使用真实工具进程。[实库编排](../../../ops/verification/bootstrap_tool.py)独立建库、生成测试密钥并从 SQL 和 HTTP 验证终态。下表三元组依次表示账户行数、凭据行数和已绑定首账户的门闩数。

| 编号 | 结果 | 实测与判断 |
| --- | --- | --- |
| BJ01 | PASS | 独立 Maven clean verify，检查主类、JAR CRC 和生产入口 class 主版本 61，java -jar 可运行。 |
| BJ02 | PASS | 依赖树与最终包核对，仅 JLine 与 JDBC 运行闭包。无 Spring、MyBatis、连接池、测试夹具或 Python 运行器。 |
| BJ03 | PASS | 17、21 各构建 CLI 和应用，各通过 8 和 28 项测试。两组实库运行同一份由 21 构建的 release 17 工具，应用分别由对应 JDK 构建。 |
| BJ04 | PASS | macOS PTY 在“独立 交付”中选“北区 应用.jar”，验证 Tab 补全、含空格中文路径及 --jar 直达。 |
| BJ05 | PASS | 单测动态封装独立“北区 商店.jar”，不同入口 CustomerEntry，核对参数、环境、临时批准和回执。只验证兼容协议，不承担业务实现。 |
| BJ06 | PASS | 损坏归档、缺标记、版本 2、软链接、同名替换及 Java 摘要变化均拒绝。未以启动目标作为探测手段。 |
| BJ07 | PASS | MySQL 8.4.13，caching_sha2_password 及 REQUIRE SSL，驱动确认实际加密、目标选库和 SELECT 1。连接、读取、整体限时分别 5、10、15 秒。 |
| BJ08 | PASS | 错密和来源 Host 不匹配均返回 DB_AUTH_FAILED，另测 1044、1049、关闭端口、无响应及禁 TLS 独立实例。禁 TLS 返回 DB_TLS_FAILED。查询失败与未分类故障以 SQLException 单测覆盖。 |
| BJ09 | PASS | 错密只重输密码。返回更换库名后旧预检失效，错误库拒绝，改回重新预检。端口越界在取密前拒绝。 |
| BJ10 | PASS | 两份工具内脚本与唯一原件逐字节一致。缺源或错误摘要的隔离 process-resources 均按预期退出 1。 |
| BJ11 | PASS | 真实 init、复用、check、跳过。核对路径回执、复用前后清单一致，取消开户后密钥保留、账户未写入。 |
| BJ12 | PASS | Linux 容器仅复制两 JAR 和批准目录，PATH=/empty，绝对路径启动 Java，skip 无密钥目录仍开户成功。代码分支在释放脚本和查找工具前返回。 |
| BJ13 | PASS | 本机确认后才创建 700/400，UTF-8 回读含中文、首尾空格及反斜杠。外部目录查权限和归属，拒绝链接、缺失、重复、超限或更改，原件不覆盖。 |
| BJ14 | PASS | 提示前关闭并核查回显，密码区禁历史和补全，双输不一致重填。随机口令、长输入、错密、取消、成功的输出检查未见测试秘密，中文、引号、反斜杠和首尾空格经实际登录验证。 |
| BJ15 | PASS | 空行 Backspace 未删提示，中文连续删除、左右移动插入得到预期显示名。Linux PTY 中文删除后库名正确并通过预检。 |
| BJ16 | PASS | :h、:b、:q、Ctrl+C、path 和回车取消。五步分组、字段解释及分类摘要，最终只接受小写 yes。回车未启动子进程。 |
| BJ17 | PASS | 预检一行、开户两行 UTF-8 LF，每行上限 4096 字节，10 秒内 EOF。拒绝缺行、多行、非法编码、CR、NUL、普通文件和管道不关闭。 |
| BJ18 | PASS | 父进程注入冲突的 Spring 及 JVM 参数。子进程从空环境指定 classpath:/、local、禁 SQL 初始化、批准目录和相同的 DataSource/Hikari 配置。原生 --bootstrap-admin 非 Web 入口正常完成。 |
| BJ19 | PASS | 真应用回执绑定审批编号且唯一，数据库 1/1/1，主键与凭据、first_user_id、closed_by 及 closed_at 一致。错误编号、重复回执或仅退出 0 均不报成功。 |
| BJ20 | PASS | 短密码拒绝时 0/0/0，重新确认授权和执行后 1/1/1。撤销凭据 INSERT 后回滚 0/0/0，工具保守返回 5。两进程竞争仅一份提交，退出 0 和 4，重复执行 4。 |
| BJ21 | PASS | 运行中 INT、TERM 均返回 5、子进程已回收，实库 0/0/0。测试应用副本屏蔽真实回执后返回 5、实库已 1/1/1。短超时夹具 1 秒验证未知，生产为 120 秒。临时目录混入陌生文件时保留该文件并返回 6。 |
| BJ22 | PASS | 无平台源码、venv 的独立目录复制运行并实际开户，移除四个旧生产文件，更新原有测试和验证编排。 |
| BJ23 | PASS | 外部部署夹具执行 V001–V004 并核验权限、撤权及专用账号锁定 3118，10 项运行越权被拒。两个应用均实测匿名 401、登录 200、本人 200、退出 204、撤销后 401。 |
| BJ24 | PASS | 双仓治理一致，当前操作与验证入口迁移，旧验收保留。核对差异、文档目标、原始证据权限、日常 ZIP 内容和制品摘要。 |

## 操作及恢复边界

向导按应用、数据库、密钥、授权与账户、最终确认推进。部署主体 ID 用于实际部署方审计，审批编号源于真实获准记录，填写信息不授予权限。仅支持已授权可信本机 local、127.0.0.1、TLS REQUIRED，不校验证书身份。Docker 映射可能改变 MySQL 所见 Host。预检成功不证明具备建表、写入或授权资格。操作者须保证使用专用账号，工具不能通过用户名判定实际权限。远程生产环境继续由可信部署控制面走原生入口。

数据库密码按现行约定短时进入受限子进程环境，首账户密码只走 stdin。限制同机进程及调试权限，避免终端录制。清理可控缓冲仍无法保证清除 JVM、驱动或系统中的全部副本。退出 0 以绑定回执为准，2 为输入或环境问题，3 为取消，4 为明确业务拒绝。仅匹配提交前密码规则拒绝允许人工重新确认后重输。5 或无可靠状态须人工查实例、账户、凭据及门闩，不重试或补偿。6 为已提交伴随清理异常，只核查本轮临时对象。开户后由部署方完成后续 SQL、撤回专用权限和批准挂载，再以独立账号和有效密钥启动应用。

## 复验环境及命令

macOS 26.6.2 arm64，Maven 3.8.3，OpenJDK 17.0.1 x86_64、Zulu 21.0.6 arm64，Bash 3.2.57、OpenSSL 3.6.4，Python 3.12.6 仅编排。Docker Engine 29.9.3，MySQL 8.4.13，Linux aarch64 Temurin 17.0.21.1。版本为本轮实测记录，部署应使用仍维护的补丁版本。

以下按 L3 根目录记录，临时绝对路径以变量代替。PARENT 为平台 HEAD 的 git archive 导出目录。REPO 为独立 Maven 仓库，复用非平台缓存，先排除 com/platform 再从该 HEAD 安装。两个 SERVER 分别使用 L3 HEAD 的 server/src、同级 sql 和本轮 server/pom.xml，未复制本机配置。APP_JAR 指各次构建输出，APP21、APP17 指对应的应用。按运行批次同时切换 JAVA_HOME 和 PATH。

```bash
# JDK 21，平台定向安装及架构正反例
mvn -B -o -Dmaven.repo.local="$REPO" -f "$PARENT/pom.xml" \
  -pl :platform-bom,:framework-starter-web,:framework-starter-mybatis,:framework-starter-security,:capability-user-starter,:capability-auth-starter,:capability-permission-starter -am install
python3 -B "$PARENT/tools/verify-architecture.py" -o -ntp -Dmaven.repo.local="$REPO"

# JDK 17、21 分别执行，核对生效 POM、依赖树及嵌套制品
mvn -o -B -Dmaven.repo.local="$REPO" -f "$SERVER/pom.xml" clean verify help:effective-pom dependency:tree
python3 -B ops/verification/t03_artifacts.py "$REPO" "$APP_JAR" 0.2.0-SNAPSHOT --with-permission
bash -n ../platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh

# 工具两次离线构建，保留各自输出后再做下一次 clean
(cd bootstrap-tool && mvn -o -B -Dmaven.repo.local="$REPO" clean verify dependency:tree)
(cd bootstrap-tool && python3 -B -m unittest discover -s tests -v)
# 单独的源码副本，INVALID_FILE 分别为缺失路径及不匹配的样本
mvn -o -B -f "$COPY/pom.xml" -Dmaven.repo.local="$REPO" -Dauth.key.source="$INVALID_FILE" process-resources

# JDK 21 主流程，JDK 17 独立恢复与 Linux 运行
python3 -u -B ops/verification/bootstrap_tool.py target/delivery/t04 "$APP21" bootstrap-tool/target/bootstrap-tool.jar
python3 -u -B ops/verification/bootstrap_tool.py target/delivery/t04 "$APP17" bootstrap-tool/target/bootstrap-tool.jar --recovery --linux
```

平台定向 105 项、架构 7 组、应用每个 JDK 28 项、工具每个 JDK 8 项均通过，测试无失败、错误或跳过。JDK 21 黑盒 10 项通过。两个应用均核对 16 个平台嵌套 JAR 与独立仓库一致，无本地配置。用 zipfile 比对原交付的 5 份 SQL 与平台制品资源字节。每次运行独占 MySQL、随机凭据、临时测试密钥、两个新 schema，分别加载 13 张业务表，结束回收。两次编排均退出 0。脚本缺源和不匹配是预期失败。最终删除一条重复的许可证 include 后，两次打包比对仅内嵌 POM 不同，双 JDK 工具构建、黑盒、两组实库和负例均已重跑。

### 发现与复测

- 初次平台 WebSecurityErrorDispatchTest 被沙箱禁止监听，授权环境离线重跑通过。应用初次隔离导出遗漏同级 sql，补齐原目录后重建。
- 依赖首次从 Central 请求返回 404，临时全局设置通过 HTTPS 阿里云 public 镜像补齐缓存，工具目录执行 `mvn -B -gs "$SETTINGS" -Dmaven.repo.local="$REPO" clean verify dependency:tree`。未修改用户设置。Shade 报告重叠资源仅 MANIFEST.MF，最终入口经启动核对。dependency:tree 的 xml-apis 重定位提示不在工具运行闭包。
- PTY 零尺寸影响显示，夹具设置 40×120。应用光标模式下 CSI 曾被显示为普通字符，绑定 CSI 和 SS3 后用实际中文插入结果断言。禁 TLS 首次落入通用错误，按驱动 08001 和异常类型修正，提示同时核查 MySQL 握手兼容性。
- 初次 HTTP 客户端未正确处理不同路径同名 Cookie，登录返回 403。改用 T04 已有按路径维护 Cookie 的客户端，保留实际登录及注销后 401 断言。最终复核发现批准重检异常被临时资源分支捕获，原回归用例失败。将外部批准重检移到该分支之前，原断言通过。
- 三仓执行 `git status --short -uall`、`git diff --check`、`git diff --cached --check`。另核对新增文件和 Markdown 链接，在独立临时输出运行 `../zip_all_projects.command --output-dir "$REVIEW"`，逐项对照当前差异、ZIP CRC、历史入口删除及本地资源排除。未替换工作空间根目录的 ZIP。

## 终端证据与未验范围

| 环境 | 实际覆盖 |
| --- | --- |
| macOS 系统 PTY | 完整五步、密码输入、导航、密钥、真实开户与登录。单独的无秘密导航记录见下。 |
| macOS Terminal.app | 未直接操作，待负责人体验实际输入法、退格、长路径换行及密码提示。 |
| IDEA Terminal | 未直接操作，待负责人复核同项体验。 |
| Linux Docker PTY | 中文删除、数据库无回显输入、真实预检与取消。另以非交互方式完成跳过密钥的真实开户。未在 Linux 重跑完整交互密钥流程。 |

本地原件 `.local/evidence/bootstrap-java-01/20261213-023323/navigation.pty`，批次 700，文件 600，988 字节，SHA-256 `f0c75457a08663af408773f9a34b603d14f459fcbcc736bedb65745e2690aabd`。该条记录采自删除重复 POM 项之前的同一交互实现，仅含导航、中文编辑、帮助和取消。含秘密流程只在内存断言，未留原始截图、录像或密码输入。随源码保存脱敏结果和索引，原件排除于 Git 与日常包。

未验证 Windows、其他终端组合、任意第三方实际业务应用、远程生产部署、断电或 SIGKILL 后的自动回收。未知结果与异常残留按[操作手册](../../../bootstrap-tool/README.md#退出和恢复)人工处理。本轮停在负责人复核、真实体验及正式接受之前。

## 负责人接受与正式关闭

2026-12-13，负责人正式接受原 V2 技术验收 PASS（BJ01–BJ24）及 IDEA Terminal 独立实践库首次开户成果。本专项正式关闭（CLOSED）。以上为原验收时点记录。本次只追加签核，未重跑或改变原结论。见[当前状态](../../status.md)。
