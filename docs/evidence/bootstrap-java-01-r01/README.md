# BOOTSTRAP-JAVA-01-R01 开户工具易用性及部署适配验收

2026-12-13 · **初判 V2，终判 V2，BJR01-A01–A20 本轮技术验收 PASS**。默认本机和独立远程 MySQL 均实际提交，应用侧验证了所选 Profile、真实连接池和门闩归属。真实 IDEA Terminal 复现旧版 `$$$` 并对照确认新版标题正常。Terminal.app 仅有 PTY 对照，未作该宿主的人工通过声明。两项任务均停在负责人复核和针对性体验，未接受、未关闭。

## 1. 本机交付与体验

在 `platform-reference-app` 根目录进入新目录。以下命令分别使用，查看向导时可在普通字段输入 `:q` 取消。**不要在已完成首次开户的实践库重跑。**

```bash
cd target/bootstrap-java-01-r01
shasum -a 256 *.jar
java -jar bootstrap-tool.jar --help
java -jar bootstrap-tool.jar
java -jar bootstrap-tool.jar --jar reference-server-0.1.0-SNAPSHOT.jar \
  --profile customer-a --host mysql.example.internal
```

| 体验制品，JDK 21 构建、release 17 | SHA-256 |
| --- | --- |
| `target/bootstrap-java-01-r01/bootstrap-tool.jar` | `cbb9131b432204fa9412ee3ac9329b4d2c549aa41b7fa2a3667f869177ae6790` |
| `target/bootstrap-java-01-r01/reference-server-0.1.0-SNAPSHOT.jar` | `9a3952b66deac49f491671caf3ba036e52867e673a88205558d5497d269e9662` |

这两份副本与实测文件逐字节相同。原有各 target、实践库、密钥、虚拟环境及[历史专项报告](../bootstrap-java-01/README.md)均保留。体验包仅在本机，不随源码包分发。远程或自定义 Profile 请配套使用本轮应用。旧协议 1 标记不保证旧包能隔离配置或接收 JKS 属性。

[完整帮助原文](help.txt)由体验 JAR 直接重定向生成。实际快速开始段如下。

```text
快速开始
  java -jar bootstrap-tool.jar
  java -jar bootstrap-tool.jar --jar 应用.jar
  java -jar bootstrap-tool.jar --jar 应用.jar \
    --profile prod --host mysql.example.internal
```

## 2. 依据、边界和修改

开工时三个 Git 工程工作区与暂存区均干净。交付时分支和 HEAD 均未改变。

| 工程 | 分支与 HEAD | 本轮范围 |
| --- | --- | --- |
| platform-reference-app | `dev` · `6b840cac816cb1ee347a27a55b8d86452c46d22d` | 仅工作区，19 个已跟踪文件修改，8 个新增，暂存区为空 |
| platform-parent | `prod-L2-20261202` · `8b4055616b5c5ce9e05bd48b25c13b97e65ce2d4` | 只读基线，独立重建消费的快照，工作区及暂存区干净 |
| platform-sql-exporter | `main` · `8b17569609647eb854652abe1be36e3713af888b` | 无变更，工作区及暂存区干净 |

工作空间根与 engineering-assets 无单独 Git 修订。依据全局及工程 AGENTS、Engineering Assets 1.0.0 的 Java JD01–09、验证 EV01–04、Shell SH01–03、工程入口和原专项。原 BJ01–BJ24 和负责人实践仅作为问题与兼容基线，未计为本轮运行证据。按 D01–D14 仅开放一个受控部署入口内的参数及严格 TLS。初判以独立工具及直接应用调用方为界。终判复查了新增远程信任、子进程环境、Boot 装配、实际事务终态和客户接入。未改共享认证、授权、跨层 API、身份来源、门闩事务、SQL、依赖或版本，影响可隔离，无 V3 公共能力变更或 V4 发布。仍执行双 JDK、真实 TLS、故障、回滚和独立消费验证。

[文件及 SHA-256](files.txt)列出除本报告和索引自身外的工作区差异，含新增文件。无删除或重命名。

- [bootstrap-tool](../../../bootstrap-tool/src/main/java/com/platform/bootstrap/) 的 BootstrapCli、Wizard、Database、BootstrapJob、Secrets 和新增 TrustStore 负责帮助、第二步和摘要、地址与连接、子进程、秘密协议及信任库复核。复用现有解析器、JLine、Connector/J 和 JDK，无 POM 变动。
- [应用原生入口](../../../server/src/main/java/com/platform/reference/iam/bootstrap/) 的 BootstrapCommand 关闭初始化及迁移，新增 BootstrapEnvironment 限制工具作业的包内配置。ReferenceApplication、DeploymentApproval、User、ApplicationJar、ChildProcess、Approval、Outcome、密钥脚本沿用原件。
- [契约测试](../../../bootstrap-tool/src/test/java/com/platform/bootstrap/ContractTest.java)、[CLI 黑盒](../../../bootstrap-tool/tests/)、[应用测试及专用探针](../../../server/src/test/java/com/platform/reference/iam/bootstrap/)、[回环与恢复编排](../../../ops/verification/bootstrap_tool.py)、[远程编排](../../../ops/verification/bootstrap_remote.py)覆盖真实入口。恢复夹具改从本轮工具构建目录取测试类，避免加载旧 target。
- 同步根入口、[操作指南](../../../bootstrap-tool/README.md)、[接入](../../getting-started.md)、[部署](../../t04-deployment.md)、[架构](../../architecture.md)、[状态](../../status.md)及[路线](../../roadmap.md)。治理详单留在 L3，平台既有跨层追踪仍指向 L3，无新的跨层决策或阶段签核。

## 3. 使用反馈和兼容决策

| 负责人反馈 | 处理和影响 |
| --- | --- |
| BJ-UX01 | 确认 JLine 可选扩展探测触发显示问题。关闭该探测，保留真实终端、JNI、无回显要求和编辑，见第 5 节。 |
| BJ-UX02 | 单主机支持标准 IPv4、ASCII DNS 含内部单标签，端口 1–65535。禁止完整 JDBC URL、查询参数、协议、简写或带前导零的 IP。IPv6 暂未纳入。 |
| BJ-UX03 | 帮助按简介、快速开始、参数、预检、自动化、操作、退出和安全分区，不强制颜色。普通终端与重定向均可读。 |
| BJ-UX05 | 单 Profile 首尾为 ASCII 字母数字，中间另允许点、下划线、横线。默认 local，向导可重填命令行初值。拒绝空白、列表、表达式、路径、占位符和控制符。 |
| BJ-UX04 | 延至独立时间契约决策。未改时间字段、UTC、序列化、JDBC 时区、会话、前端或历史数据。未添加 platform.time，未作八小时补偿。 |

**预检与提交。** 五步不变。第二步重新进入时清除旧连接对象与秘密，成功预检后才可继续，最终每次都须新输入小写 `yes`。摘要覆盖应用和 SHA-256、Profile、端点、库名、专用账号、TLS、信任来源与摘要、密钥处理、部署主体和批准编号、登录名和显示名。`path` 供受信终端复核路径。提交复核 Java、制品、密钥、批准材料和信任库。独立 `--check-db` 只查名称语法、连接、实际 TLS、认证、选库与 `SELECT 1`，不验证 Spring、写权限或批准。连接、读取、总预检分别限 5、10、15 秒。

**信任和秘密。** 仅字面 `127.0.0.1` 使用 `REQUIRED`，只加密，禁止作为远程转发的身份证明。其余包括 localhost 和容器内网一律 `VERIFY_IDENTITY`，验证证书链和匹配的 DNS 或 IP，无降级。按 [Connector/J 安全属性](https://dev.mysql.com/doc/connector-j/en/connector-j-connp-props-security.html)核对工具 26.10.0、应用 9.7.0 的实际驱动及运行行为。复用 Database 中唯一的 URL、账号和凭据。默认使用同一 Java 安装的 JSSE 信任源，拒绝单方指定 JVM 信任参数。客户私有 CA 只支持 `--trust-store` 独立 JKS，须配远程 Host。绝对路径、末级非链接、组和其他用户不可写、至多 16 MiB、仅非空证书条目。文件 URL 整体编码，关闭系统信任回退。比较文件身份和摘要，不能替代运行全程的可信目录保护。

向导按提示无回显输入 JKS（如有）、数据库及两次首账户密码。自动化管道原有预检一行、开户两行不变，首行数据库密码，开户最后一行为首账户密码。显式 JKS 在首行后插入一行库密码，变为两行或三行。每行 UTF-8 最多 4096 字节，LF 结束，拒绝 CR、NUL、多余行及普通文件，10 秒内须 EOF。数据库和 JKS 密码非空且不可含属性占位符。应用对首账户另有更严格限制。数据库和库密码仅短时经受控子进程环境传递，首账户密码走 stdin。禁用调试和跟踪，限制同机进程访问。可控缓冲会清理，JVM 与驱动内部副本无法保证全部擦除。

**Profile 生效边界。** 工具从空环境填充 `SPRING_PROFILES_ACTIVE`、`SPRING_CONFIG_LOCATION=classpath:/`、非 Web、禁迁移、部署目录和通用、Hikari 两组相同的数据源属性。父进程的 Spring、JVM 选项不转发。参考 [Boot 配置顺序](https://docs.spring.io/spring-boot/3.5/reference/features/external-config.html)，高优先级 URL 无法排除低优先级连接池 Map 的其他键。配套入口在 classpath 根和 Hikari URL 两项同时出现时启用保护。Boot 导入前用其加载器检查基础和所选 Profile 的所有配置文档，拒绝 import 和额外 Profile 注册。配置选择后核对唯一活动环境，在日志初始化及应用绑定前仅保留包内 `reference.*` 与简单应用名。显式 JKS 用 `REFERENCE_BOOTSTRAP_TRUST_PASSWORD` 映射到 Hikari 原大小写属性 `trustCertificateKeyStorePassword`，密码不进 URL。直接走原生控制面的作业仍须自行保证可信配置，工具无法约束任意第三方 JAR。

## 4. BJR01 验收矩阵

三元组依次为账户数、凭据数、已绑定首账户的门闩数。每轮实库均独占容器，按交付清单给两个新库各装五份 SQL、13 张业务表。远程测试使用独立 Java 容器和 MySQL 容器，在 Docker 内部网络走非回环连接。测试 CA 和短期证书只服务于本轮夹具，未安装至宿主信任库。

| 编号 | 结果 | 本轮观察 |
| --- | --- | --- |
| BJR01-A01 | PASS | 交付双 JAR 在 Linux 共享隔离库网络命名空间零参数启动。连续回车采用 local、127.0.0.1、3306，REQUIRED 预检成功，跳过密钥，外部批准，退出 0，回执对应 T04-LAB，1/1/1 且首账户和主体一致。macOS 零参数另走映射端口并实际初始化密钥。 |
| BJR01-A02 | PASS | 远程向导从 pre 改为 customer-a。临时应用副本内 `application-customer-a.yml` 提供独有标记，ApplicationReadyEvent 同时验证活动环境、标记和实际 Bean，外部确认探针完成文件存在。 |
| BJR01-A03 | PASS | `--profile prod` 在未注入夹具的原始应用上远程自动开户成功。交互 pre 可回车或改填，独立预检不运行应用。 |
| BJR01-A04 | PASS | 实际容器 IP 和 mysql.customer.test 均通过预检。验证自定义映射端口和默认 3306。单测含单标签域名、65535 和端口越界。 |
| BJR01-A05 | PASS | 非法 Profile、复合主机、URL、查询参数、编码分隔符、控制符及未知选项被拒。CLI 非法输入退出 2，JSON 返回 DB_CONFIG_INVALID，不回显标记。 |
| BJR01-A06 | PASS | 预检和提交复用同一不可变计划。实际 Hikari URL、账号、密码及大小写准确的 JKS 属性与受控值一致，未采用 profile 内连接初始化 SQL 或 TLS 覆盖。 |
| BJR01-A07 | PASS | 127.0.0.1 在 caching_sha2_password 且 REQUIRE SSL 的账号上通过。错误密码、来源不符、1044、1049、端口关闭与不响应分别命中对应诊断。 |
| BJR01-A08 | PASS | OpenSSL 独立核对测试 CA 链。证书 SAN 含目标 DNS 和容器 IP，两者经 VERIFY_IDENTITY 预检成功，匹配域名完成真实开户。 |
| BJR01-A09 | PASS | JVM 默认库不信任测试 CA 返回 DB_CERT_UNTRUSTED。拥有可信链但别名 other.customer.test 不匹配，返回 DB_IDENTITY_FAILED。两者退出 2。 |
| BJR01-A10 | PASS | 独立无 TLS MySQL 确认 TLS 版本列表为空，127.0.0.1 与 localhost 分别走两种策略，均以 DB_TLS_FAILED 退出 2，无回退。 |
| BJR01-A11 | PASS | 含空格路径的私有 CA JKS 在双驱动实际生效。错误库密码返回 DB_TRUST_INVALID。提交前换成内容相同的新文件，退出 2，未启动应用，0/0/0。另测内容变动、权限及链接。 |
| BJR01-A12 | PASS | 冲突夹具要求 servlet、Auth、Permission、初始化和迁移并关闭 User 开户。实测非 Web，相关服务未装配，初始化和迁移关闭，故意无效的 schema.sql 未执行。配置导入被拒，固定 REFERENCE_BOOTSTRAP_FAILED，工具保守返回 5，核库 0/0/0。 |
| BJR01-A13 | PASS | 夹具含错误通用 URL、JNDI、Hikari URL、账号、初始化 SQL 与禁用 TLS 属性。实际池仍连接确认库，首库 1/1/1，另一库 0/0/0。污染的父环境未覆盖受控参数。 |
| BJR01-A14 | PASS | 双 JDK 运行体验包的帮助原文一致。检查分区、选项、独立退出码和无 ANSI。三个快速示例替换为配套文件后实际进入向导并取消。两条管道示例通过语法检查，等价参数使用夹具和受控秘密执行。 |
| BJR01-A15 | PASS | 真实 IDEA 同标签旧版有三个美元符，新版无。PTY 原始字节、JLine 调用链与可选探测开关对照一致。验证范围见第 5 节。 |
| BJR01-A16 | PASS | 密码提示时检查 ECHO 已关闭，随机标记、数据库、JKS、首账户密码未出现在所采集输出。Tab、中文、Backspace、方向键、密码不一致、字面指令、Ctrl+C、取消和终端恢复均通过。 |
| BJR01-A17 | PASS | 从最终摘要连续三次返回，pre 与 IP 改为 customer-a 与 DNS，重新输入密码，两次 DB_CHECK_OK，摘要更新并重新确认。本机换库另命中授权拒绝，再更正。 |
| BJR01-A18 | PASS | 独立 JKS 交互开户成功，核对审批回执、账户与凭据关联、first_user_id、closed_at 和 closed_by。原包在另一新库自动开户 0，再次调用 4，仍 1/1/1。回环实库撤销凭据 INSERT 时整体回滚为 0/0/0，并发两次只成功一次。 |
| BJR01-A19 | PASS | 原管道协议、JKS 扩展、超时、错属主及错误或缺失批准均回归。密钥初始化、复用、校验、跳过和取消保留通过。短密码拒绝后重新确认成功。INT/TERM 返回 5，子进程回收且 0/0/0。丢回执返回 5 但实际 1/1/1。受控清理异常返回 6。 |
| BJR01-A20 | PASS | 核对完整差异、五份能力 SQL 和应用 SQL。V001–V004 原样在隔离库执行。时间契约、历史报告、脚本、POM 及 Web 代码未改，现行文档与治理同步。 |

**诊断边界。** 预检按驱动错误码、异常类型及当前版本的主机校验位置分类，不显示驱动异常正文。证书链、主机身份或握手原因不能可靠细分时保留 TLS 或一般检查失败。驱动升级需复跑负例。已交给子进程但未取得可信回执时，按原规则保守处理，由 DBA 核对实际数据，禁止盲目重试。

## 5. IDEA 标题故障与证据

1. 真实 IntelliJ IDEA Terminal 的独立标签运行原 `bootstrap-tool/target/bootstrap-tool.jar`（现场 SHA-256 `181a2cf3f2500da8e678cf129f1ed48eb493f7347fa5c99ed7d8f7fce9b0994e`，不假定与历史报告制品相同），看到 `$$$首次账户初始化`。`:q` 后同标签运行本轮 JDK 21 工具，看到 `首次账户初始化`，标题前无杂字符。只核对首屏和取消，未在真实 IDE 输入秘密或连接任何库。通过界面自动化直接观察，未导出包含无关工程内容的整窗截图。
2. 对照 JLine 4.7.1 的 `TerminalBuilder` 与 `AbstractTerminal` 字节码。JNI 系统终端构造期间，默认字素簇支持判断触发 `supportsGraphemeClusterMode`、`ensureModesProbed`。JediTerm 标识 PTY 在应用标题之前写出 `ESC[?u ESC[?2026$p ESC[?2027$p ESC[?2048$p ESC[c`（空格仅分隔），三条 DECRQM 各包含一个 `$`。Apple_Terminal 标识下只观察到 `ESC[6n`。异常早于向导首次 println 和 flush，也早于密码区切换原始模式。
3. 用 `-Dorg.jline.terminal.graphemeCluster=false` 对照，再以 `TerminalBuilder.graphemeCluster(false)` 固化最小修改。两种 PTY 的标题前缀均变为空，真实 IDEA 对照同样消失。没有过滤美元符、修改密码输入或回退到 dumb。PTY 检查退出前后 ECHO、ICANON 和 ISIG 一致。

原始无秘密导航记录存于 `.local/evidence/bootstrap-java-01-r01/20261213-xBSUch/`。目录 700，文件 600。未将含密码交互的缓冲、应用窗口或原始记录放入 Git 和日常 ZIP。

| PTY 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| baseline-JetBrains-JediTerm.pty | 905 | `58f061023d54e58f23cbd1eaff475d15d0a135f57a6d28b50137227aedce31de` |
| baseline-Apple_Terminal.pty | 875 | `d94b8b3494c6d24c4e76cee51fc77cd843b88b86bb9a5b632d79e38d054d9466` |
| r01-JetBrains-JediTerm.pty | 871 | `6e9e965cefd7e25fcffa0d5ecd2dde917bd03e063c25cf3c56b7e072cea57936` |
| r01-Apple_Terminal.pty | 871 | `6e9e965cefd7e25fcffa0d5ecd2dde917bd03e063c25cf3c56b7e072cea57936` |

**人工复验。** 在 IDEA 与 Terminal.app 各新开一个终端，按第 1 节核对摘要、运行零参数命令。检查首行无 `$$$`，输入 `:h`、中文并退格清空，再用 `:q` 取消。确认退出码 3、正常回显和编辑。用预填命令回车查看 customer-a 和 mysql.example.internal，再于地址栏取消即可，不需要数据库。Terminal.app 受界面自动化权限限制未能直接操作，Apple 标识的 PTY 仅证明输出字节。负责人新版人工体验待办，不计作本轮自动化结果。

## 6. 构建、运行与复核

macOS 26.6.2 arm64，Maven 3.8.3，OpenJDK 17.0.1 x86_64、Zulu 21.0.6 arm64，Boot 3.5.16，Python 3.12.6，OpenSSL 3.6.4，Docker Desktop 4.99.0 / Engine 29.9.3。MySQL 8.4.13，Linux aarch64 eclipse-temurin:17-jre 实测 17.0.21.1。运行环境请选维护中的安全补丁版本。本轮未更新依赖。

| 范围 | 本轮结果 |
| --- | --- |
| JDK 21 平台消费链 | 独立仓库移除旧平台快照影响。消费模块及上游 install 成功，共 105 项测试。架构脚本 test-only、production、transitive、reverse-test、unapproved-layer、boot-version、release 七组通过。 |
| JDK 17 和 21 分别构建 L3 | 各自工具 11、应用 29，失败、错误、跳过均 0。各自独立 CLI 黑盒 11 项通过。实际依赖树、应用有效 POM、JAR CRC、应用内 16 个平台库逐一核对，未打入 local 配置或测试探针。 |
| 资源与基线 | [制品索引](artifacts.txt)含隔离仓库的 16 份平台 JAR、24 份 POM、5 份 SQL 及双 JDK 成品摘要。逐份校验既有导出清单及 Starter 内 SQL 字节。双工具包脚本与唯一原件相同，SHA-256 `f5f5b091526dc0a14160e7968a615284c93215f1d9e77f0de31564c3dc96c922`。 |
| 本机与恢复 | JDK 21 主路径，JDK 17 恢复及 Linux。两轮隔离实库均验证部署衔接、锁定账号 3118、运行权限拒绝 10 项，匿名 401、登录 200、本人 200、注销 204、注销后 401。 |
| 远程和默认端口 | JDK 21 构建的双 JAR 在独立 Linux Java 17 环境实测。原包、仅测试的 Profile 副本及额外全默认交付副本结果见矩阵。实验容器和内部网络已回收。 |

**实际命令。** 从 L3 根执行，下文以变量代替私有路径，重复调用合并展示。`B` 为本轮新建的私有临时构建目录，`R` 为 `$B/repo`，预置离线第三方缓存，排除 com/platform。平台用当前干净 HEAD 归档。L3 两套独立目录只复制 POM、受控源码、测试和 SQL，不引入原 target、个人配置和密钥。

```bash
git -C ../platform-parent archive HEAD | tar -xf - -C "$B/parent"
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export PATH="$JAVA_HOME/bin:$PATH"
mvn -B -o -Dmaven.repo.local="$R" -f "$B/parent/pom.xml" \
  -pl :platform-bom,:framework-starter-web,:framework-starter-mybatis,:framework-starter-security,:capability-user-starter,:capability-auth-starter,:capability-permission-starter \
  -am install
python3 -B "$B/parent/tools/verify-architecture.py" -o -ntp -Dmaven.repo.local="$R"
bash -n ../platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh
```

```bash
for version in 17 21
do
  export JAVA_HOME="$(/usr/libexec/java_home -v "$version")"
  export PATH="$JAVA_HOME/bin:$PATH"
  S="$B/$version"
  mkdir -p "$S"
  for unit in server bootstrap-tool
  do
    git ls-files -co --exclude-standard "$unit/pom.xml" "$unit/src" "$unit/tests" sql |
      tar -cf - -T - | tar -xf - -C "$S"
  done
  key_source="$B/parent/platform-capability/capability-auth/key-tool/auth-key.sh"
  mvn -o -B -Dmaven.repo.local="$R" -Dauth.key.source="$key_source" \
    -f "$S/server/pom.xml" clean verify dependency:tree help:effective-pom
  mvn -o -B -Dmaven.repo.local="$R" -Dauth.key.source="$key_source" \
    -f "$S/bootstrap-tool/pom.xml" clean verify dependency:tree
  python3 -B ops/verification/t03_artifacts.py "$R" "$S"/server/target/*.jar \
    0.2.0-SNAPSHOT --with-permission
  (cd "$S/bootstrap-tool" && python3 -B -m unittest discover -s tests -v)
done
```

实库编排需要本机已有镜像、可用 Docker、JDK、OpenSSL、keytool、完整交付清单和同轮 `target/test-classes`。仅从构建目录执行编排。`target/bootstrap-java-01-r01` 中纯 JAR 组合用于交付体验，未附测试类。`target/delivery/t04` 是本机已有且逐字节核对的 SQL 输出，其他环境可用[部署说明](../../t04-deployment.md)导出的同版新目录替换。

```bash
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export PATH="$JAVA_HOME/bin:$PATH"
S="$B/21"
python3 -u -B ops/verification/bootstrap_tool.py target/delivery/t04 \
  "$S/server/target/reference-server-0.1.0-SNAPSHOT.jar" "$S/bootstrap-tool/target/bootstrap-tool.jar"
python3 -u -B ops/verification/bootstrap_remote.py target/delivery/t04 \
  "$S/server/target/reference-server-0.1.0-SNAPSHOT.jar" "$S/bootstrap-tool/target/bootstrap-tool.jar"
export JAVA_HOME="$(/usr/libexec/java_home -v 17)"
export PATH="$JAVA_HOME/bin:$PATH"
S="$B/17"
python3 -u -B ops/verification/bootstrap_tool.py target/delivery/t04 \
  "$S/server/target/reference-server-0.1.0-SNAPSHOT.jar" "$S/bootstrap-tool/target/bootstrap-tool.jar" \
  --recovery --linux
```

补充全默认体验使用一次性 Python 标准输入编排，复用 `Lab.start_lab`、`assert_lab`、`provision`、`Terminal` 和 `state`。按 linux 函数共享新库网络命名空间，复制体验包和本轮外部批准。以 `docker exec -it -e TERM=xterm-256color "$worker" java -jar /tool.jar` 零参数输入 `/app.jar`，三次回车，选本轮新库和专用账号、跳过密钥、外部批准、确认提交。独立 SQL 校验关联、关闭时点和主体，使用后只回收本轮容器。

**排障与警告。** 首次平台测试因沙箱禁止测试端口而失败，获准后原门禁离线重跑通过。离线 Maven 插件前缀搜索提示未缓存的可选插件描述，Shade 提示重复 Manifest，另有 xml-apis 重定位提示。所需目标均实际执行，已核对可执行入口、依赖和资源。远程夹具首次复制到运行中 tmpfs 后 OpenSSL 仍看到默认证书，调整夹具直接写入本轮容器的实际挂载并核对摘要及证书链。测试批准副本首次属主不符而被拒，修正容器内副本归属后复跑。均未放宽校验。

**交付复核。** 执行 `git status --short -uall`、`git diff`、`git diff --cached` 及两侧 `--check`，另读新增文件。核对两套构建输入、源码摘要、相对链接、Bash 示例语法及原始证据权限。在独立新目录执行 `../zip_all_projects.command --output-dir "$B/review"`，验证日常 ZIP 的 CRC、工作区差异字节和原始证据排除情况。

## 7. 退出和限制

- 本次范围内无未完成的强制技术门禁。尚无负责人对 R01 的人工接受。真实 IDEA 仅对比标题和取消，Terminal.app 待人工体验。未覆盖所有终端、组合字素、IPv6、PKCS12、公网 CA 成功连接、客户实际部署或任意第三方应用。
- 信任快照防止确认前的意外替换。复核后驱动仍需打开文件，必须保护目录及运行账号。远程试验验证隔离真实 MySQL，不代表生产网络、DNS、证书或客户审批已验证。
- 未改 L0–L2、业务权限、前端、密码规则、时间、SQL 或密钥实现。未重复无关 T04 全量管理、前端、密钥轮换、exporter、全平台中间件和 V4 发布专项。未使用或重置负责人实践数据。
- 未暂存、提交、推送、发布或部署。BOOTSTRAP-JAVA-01 和 R01 均未关闭。BJ-UX04 延期，TIME-01、标准部署 Checklist 和 T05 未启动。

## 负责人接受与正式关闭

2026-12-13，负责人正式接受原 V2 技术验收 PASS（BJR01-A01–A20）及最终人工复验成果。BJ-UX01、BJ-UX02、BJ-UX03、BJ-UX05 已完成，BJ-UX04 转入已授权的 TIME-01。本专项正式关闭（CLOSED）。以上为原验收时点记录。本次只追加签核，未重跑或改变原结论。见[当前状态](../../status.md)。
