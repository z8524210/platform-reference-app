# 首次账户初始化工具

仅供**取得实际批准的可信部署作业**使用。工具完成参数核对和调用，开户由目标应用的 User 原生入口完成。已开户的库不要再执行。日常启动沿用应用自身的启动方式。

## 获取和运行

交付物是 `bootstrap-tool.jar`。在 macOS 或 Linux 的可信 UTF-8 POSIX 终端，使用 Java 17 或 21，确保有可用的系统临时目录、JNI、`/dev/fd` 和可访问的 MySQL 8.4。交互终端须有行列尺寸并支持关闭回显，拒绝 dumb 和重定向。请选择仍在维护的安全补丁版本。工具和目标应用应放在受控路径，运行期间禁止其他人替换。无需 Maven、Python、venv、pip 或平台源码。

```bash
java -jar bootstrap-tool.jar --help
java -jar bootstrap-tool.jar
# 也可以提前指定应用
java -jar bootstrap-tool.jar --jar "/受控交付/客户 应用.jar"
# 远程示例，按实际部署替换环境与主机
java -jar bootstrap-tool.jar --jar 应用.jar \
  --profile customer-a --host mysql.example.internal
```

从源码构建时，在 L3 根目录执行以下命令。实际验收使用 Maven 3.8.3，Java release 17。使用可信 Maven 镜像及匹配的 Java 环境。应用另按[接入指南](../docs/getting-started.md#2-准备-maven-制品和应用)构建。

```bash
mvn -B -f bootstrap-tool/pom.xml clean verify
java -jar bootstrap-tool/target/bootstrap-tool.jar --jar server/target/reference-server-0.1.0-SNAPSHOT.jar
```

只交付 `target/bootstrap-tool.jar`，勿分发 Shade 的中间文件 `original-*.jar`。部署前独立核对两个 JAR 的来源、版本和 SHA-256。JLine 4.7.1（BSD-3-Clause）用于交互和 JNI 终端，Connector/J 26.10.0（GPLv2 + Universal FOSS Exception 1.0）用于经典 JDBC，不带 X DevAPI 的 Protobuf 依赖。Maven Shade 3.6.2、Antrun 3.1.0（Apache-2.0）仅在构建时使用。JAR 保留驱动 LICENSE 和 JLine 许可。对外再分发前须另行审查许可和交付条件。

**密钥脚本只有一份维护源。** 默认从同级 `platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh` 读取。源外构建可追加 `"-Dauth.key.source=$APPROVED_SCRIPT"`，指向同一已审核原件的绝对路径。POM 锁定 SHA-256 为 `f5f5b091526dc0a14160e7968a615284c93215f1d9e77f0de31564c3dc96c922`。构建先验源再强制复制，verify 对比最终包字节。脚本变化须审核原件并更新锁值、复验，不要通过命令行改写摘要。

## 兼容应用的协议 1

可执行 JAR 的主 Manifest 必须声明 `Platform-Bootstrap-Protocol: 1`，有合法 Main-Class 和对应入口类。工具检查普通文件、归档条目、CRC、入口及摘要，展开总量上限 2 GiB。不会为探测兼容性启动应用。旧应用缺少声明、协议未知、路径为末级软链接或制品变更时停止。应取得重新构建的合规应用，或按可信控制面流程走原生入口。声明不能证明来源或运行行为，不能给任意旧包补标签后直接运行。

**开户时区。** 在启动工具前[核对部署时间约定](../docs/getting-started.md#部署时间约定)。可用宿主系统时区、容器 `TZ` 或 `java -Duser.timezone=Asia/Shanghai -jar bootstrap-tool.jar`。工具从 `ZoneId.systemDefault()` 读取有效时区，以独立 `-Duser.timezone` 参数传给目标应用。即便清空子进程环境，开户与父 JVM 仍采用同一时区。工具不透传任意 JVM 参数或环境变量，不设置数据库时区。预检成功不保证部署时区一致。

客户可自行命名应用和启动类。协议要求应用接受当前 JVM 的 `java -Duser.timezone="$EFFECTIVE_ZONE" -jar "$APP_JAR" --bootstrap-admin`，只启用非 Web 的 User 首次开户，关闭 Auth 和 Permission。工作目录为 `/`，子进程从空环境设置系统 PATH 和 UTF-8 LANG、`SPRING_CONFIG_LOCATION=classpath:/`、`SPRING_PROFILES_ACTIVE`（最终确认的单个名称）、`SPRING_MAIN_WEBAPPLICATIONTYPE=none`、禁用 Flyway 和 Liquibase 的环境变量、`SPRING_SQL_INIT_MODE=never`、`REFERENCE_DEPLOYMENT_DIR`。数据源 URL、USERNAME、PASSWORD 同时设置于 `SPRING_DATASOURCE_*` 和 `SPRING_DATASOURCE_HIKARI_*`（后者 URL 键为 JDBCURL）。应用不得以包内其他配置覆盖该连接或引入额外初始化。首次账户密码由 stdin 接收一行，禁止记录原始输入。

**远程及自定义 Profile 请使用配套应用。** 协议 1 标记本身无法识别旧应用是否支持配置隔离或独立 JKS。私有 CA 模式下，应用还须把子进程环境中的 `REFERENCE_BOOTSTRAP_TRUST_PASSWORD` 作为 Connector/J 属性 `trustCertificateKeyStorePassword` 传给连接池，保留大小写。请先验证客户应用，勿凭标记直接混用旧包。

参考应用的工具作业仅从 `classpath:/` 选择基础配置和对应 Profile。包内配置只保留 `reference.*` 和简单的 `spring.application.name`，不能通过 Profile 更换数据库、连接池属性、Web 模式或能力开关。基础及所选文件的任一文档含 `spring.config.import`、`spring.profiles.*` 等扩展配置时拒绝启动。请预先核实包内配置。选择环境不授权外部配置、JVM 注入或加载其他环境。

应用必须将账户、凭据及一次性门闩同事务提交。成功退出 0，在 stdout 输出唯一一行形如 `首次账户已创建 userId=<正整数> approvalId=<本次审批编号>` 的回执。拒绝须按原生入口退出 1，stderr 仅含 `引导失败：<公开消息>` 和 `错误码：<稳定编码>` 两行，均以 LF 结束。只有[已识别的精确拒绝](src/main/java/com/platform/bootstrap/Outcome.java)可判定为明确拒绝，其他一律人工核验。

### 首次开户故障定位

本参考应用仅在独立的 `--bootstrap-admin` 作业中使用[开户专用日志配置](../server/src/main/resources/com/platform/reference/iam/bootstrap/logback-bootstrap.xml)。不向标准流写入日常应用日志，不新增诊断文件。日常 Web 启动不加载这项配置。直接运行时保留 stdout、stderr 和进程退出状态，勿合并两路输出。

命令捕获异常时会尝试向 stdout 另写一行 `REFERENCE_BOOTSTRAP_STAGE=<阶段>`。它只说明最后进入的步骤，不能证明开户成功、未提交或可以重试。工具先用原始双流和退出状态判断业务结果，失败时只翻译唯一且完全匹配的已知标记。缺失、重复、畸形或未知的标记不会改变业务结果。应用进程尚未进入命令、被中断或管道故障时可能没有阶段信息。

| 阶段 | 建议核查 |
| --- | --- |
| `APPROVAL` | 批准挂载、归属、权限及格式 |
| `INPUT` | 首账户密码输入通道和编码，不输出输入内容 |
| `CONFIG` | 开户环境名称、配置来源及导入限制 |
| `START` | 应用初始化、开户数据库连接、运行契约和权限 |
| `USER` | 结合固定错误码核对 User 开户调用 |
| `RECEIPT`、`CLOSE` | 分别表示回执生成或应用关闭异常。即使看到了成功回执，也须按完整协议判定，无法确认时禁止重试 |

工具对子进程 stdout 和 stderr **分别限制 1 MiB**。任一路超限、超时、中断或无法完整采集，均须核对实际结果，不能根据截留的片段重试。工具不转发子进程任意日志。部署方应使用可信 JVM、制品及配置源，避免注入 JVM 输出、日志代理或额外的控制台写入。

直接执行时请勿为凭据映射器或其上级包显式开启 DEBUG / TRACE。即使没有控制台输出，映射器检测到调试级别也会拒绝凭据操作。遇到 `USER` 阶段和 `USER_STORAGE_FAILURE`，除核查实际提交结果、库表及授权外，也应核对包级日志配置。这个错误码本身无法确认具体原因。

密钥初始化与开户各自独立。若内置脚本报告清单已提交但后续失败，请保留新密钥和清单，先用 `check` 核实，勿重复初始化。未取得完整密钥回执时也应先核对安装状态。

## 五步操作

普通输入可用方向键、Backspace、`:h` 帮助、`:b` 返回上一步、`:q` 取消。以双冒号输入字面冒号。返回时保留普通字段供回车复用，返回连接步骤须重新输入密码和预检。**看到“无回显”再输入密码**，密码区按 Ctrl+C 取消，冒号指令按原文处理。

1. **选择应用**。输入 JAR 路径，支持中文、空格和 Tab 补全。按原路径输入，无需加 Shell 引号。核对应用路径和摘要。
2. **应用环境与数据库配置**。依次确认 Profile、地址、端口，回车采用 `local`、`127.0.0.1`、`3306` 或命令行预填值。输入库名和开户专用账号。禁止 DBA 和日常运行账号，名称拦截只能识别部分常见账号。远程另选 `JVM` 或独立 JKS 绝对路径，核对 TLS 与信任来源。使用 JKS 时先输入信任库密码，再输入数据库密码。预检失败可更正密码、账号、端口、库名，或选 5 重填整组配置，最多五次预检。
3. **Auth 密钥**。选初始化或复用、校验、跳过。前两项需要可信 `/bin/bash` 3.2+、OpenSSL 3 及[原工具要求](../../platform-parent/platform-capability/capability-auth/key-tool/README.md)的系统命令。固定搜索顺序为 `/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin`，请确认目录可信。确认后才在独占临时目录释放并复核脚本，调用 init（加 --yes）或 check 的 --non-interactive --print-path，核对退出码和目录回执。最终提交前再 check。失败或取消保留已安装密钥。跳过无需 Bash、OpenSSL 或目录，但使用 Auth 的应用正常启动前须准备有效密钥。
4. **授权与账户**。本机模式确认已获批准。部署主体 ID 是实际部署人或系统的正整数审计标识，首账户 ID 由数据库生成。审批编号来自获批记录，本机可用真实登记的测试变更编号。登录名和显示名是批准创建的首账户资料。也可选择外部批准目录。密码输入两次，保留首尾空格。当前参考应用默认至少 15 个 Unicode 码点、最多 1024 个 UTF-8 字节，实际由客户应用的 User 规则裁定。
5. **最终确认**。核对应用及摘要、Profile、主机、端口、库名、账号、TLS、信任来源及摘要、密钥结果、部署主体、批准编号、登录名和显示名。返回第二步会废弃旧预检和确认，须重新输入秘密并验证。输入 `path` 查看完整路径。仅小写 `yes` 执行，回车取消。执行前重新核对 JVM、应用、信任库、密钥及批准材料，变更须重新选择和确认。仅明确的提交前密码规则拒绝允许在重新确认授权后重设密码，仍须再次最后确认。

## 环境、地址与 TLS

向导只接受 `--jar`、`--profile`、`--host` 和 `--trust-store` 预填，连接参数可在第二步修改。`--help` 单独使用。Profile 首尾为 ASCII 字母或数字，中间另可用点、下划线和横线，例如 `prod`、`customer-a`。不接受列表、表达式或空白。地址只填标准十进制 IPv4 或 ASCII DNS 主机名（含内网单标签），不填协议、端口、路径、JDBC URL 或连接属性。本版不支持 IPv6、简写 IP 或有前导零的地址段。

| 输入地址 | 强制模式 | 部署要求 |
| --- | --- | --- |
| 字面 `127.0.0.1` | `REQUIRED` | 只加密，**不验证证书身份**。仅限可信本机实例，不可用于转发到远程数据库，不接受独立信任库。 |
| 其他 IPv4 或主机名，包括 `localhost`、Docker 网段和内网 | `VERIFY_IDENTITY` | 证书链须可信，实际主机名或 IP 须与证书匹配。IP 不匹配时改用证书覆盖的域名，或请 DBA 配置匹配 IP 的证书。失败即停，不降级。 |

默认使用同一 Java 安装的信任库（优先 `jssecacerts`，其次 `cacerts`）。远程不接受单方覆盖 `javax.net.ssl.trustStore` 系列属性。私有 CA 由部署方独立核对证书来源，准备非空、仅含可信证书条目的 JKS。用 `--host` 同时指定远程地址和 `--trust-store /受控目录/mysql-ca.jks`，或在向导中输入路径。独立库禁用系统信任回退。预检和应用共用 URL、账号、密码和信任来源。连接和读取超时分别为 5 秒和 10 秒。

信任库须为普通文件，至多 16 MiB，组和其他用户不可写。独立库须用绝对路径，末级不得为软链接。提交前复核文件标识和 SHA-256。**全程保护 JAR、JVM、信任库及上级路径**，复核后驱动仍需按路径打开文件。更新任何信任材料后重新运行和确认，勿在作业中途轮换。

## 预检和受控自动化

端口 1–65535，库名 1–64 位 ASCII 字母、数字或下划线，账号 1–32 位，另可用点和横线。预检总限时 15 秒，检查实际 TLS、认证、选库和固定 SELECT 1。通过不证明写权限、表结构、门闩或部署授权。`--check-db` 不启动 Spring，提供 `--profile` 也只校验名称。Docker 转发后 MySQL 看到的 Host 可能是网桥来源，`'账号'@'localhost'` 不一定匹配。请 DBA 核对端口映射和实际来源并限定授权范围，禁止为排错直接放宽到任意来源。

以下函数名代表部署方已有的可信秘密提供器。一行对应一个秘密，按下表从左至右写入管道。

| 模式 | 默认信任来源 | 指定独立 JKS |
| --- | --- | --- |
| `--check-db` | 数据库密码 | 数据库密码、JKS 密码 |
| `--non-interactive --confirm` | 数据库密码、首账户密码 | 数据库密码、JKS 密码、首账户密码 |

每行 UTF-8、最多 4096 字节、LF 结尾，禁止 CR、NUL、额外输入。数据库及 JKS 密码非空，不能含 `${` 占位符起始串。写完立即关闭管道，10 秒内必须收到 EOF。拒绝普通文件、终端及密码参数。

```bash
provide_db_secret | java -jar bootstrap-tool.jar --check-db \
  --port 3306 --database "$DB_NAME" --user "$DB_USER"

provide_bootstrap_secrets | java -jar bootstrap-tool.jar --non-interactive --confirm \
  --jar "$APP_JAR" --port 3306 --database "$DB_NAME" --user "$DB_USER" \
  --approval-dir "$APPROVAL_DIR" --keys check --key-dir "$KEYS_DIRECTORY"
```

远程私有 CA 自动化示例中，`provide_db_jks` 和 `provide_bootstrap_jks` 分别输出两行和三行。确认目标和批准后才可执行第二条命令。自动开户会独立进行本次预检。

```bash
provide_db_jks | java -jar bootstrap-tool.jar --check-db \
  --host mysql.example.internal --trust-store "$CA_JKS" \
  --database "$DB_NAME" --user "$DB_USER"

provide_bootstrap_jks | java -jar bootstrap-tool.jar --non-interactive --confirm \
  --jar "$APP_JAR" --profile customer-a --host mysql.example.internal \
  --trust-store "$CA_JKS" --database "$DB_NAME" --user "$DB_USER" \
  --approval-dir "$APPROVAL_DIR" --keys check --key-dir "$KEYS_DIRECTORY"
```

自动化必须预先核对目标制品及批准，提供真实外部批准目录。可将最后的密钥选项替换为 `--keys skip`，不允许自动初始化密钥。可信本机可显式指定 `--profile local --host 127.0.0.1`。选用所需 JVM 直接启动工具。独立预检使用上述参数，秘密按表通过管道输入。stdout 返回一份含 success、code、message 的 JSON，退出 0 或 2。脚本须同时核对退出状态、布尔结果和已知编码。

| 预检状态 | 含义与处理 |
| --- | --- |
| DB_CHECK_OK | TLS、认证、目标库访问和查询通过 |
| DB_CONFIG_INVALID | 核对参数、输入编码及管道 |
| DB_CONNECTION_FAILED / DB_CONNECTION_TIMEOUT | 检查端口映射、网络与响应时间 |
| DB_AUTH_FAILED / DB_ACCESS_DENIED / DB_NOT_FOUND | 分别核对凭据与 Host、库授权、库名与部署记录 |
| DB_TLS_FAILED | TLS 不可用或握手失败，核对 MySQL TLS 配置，无法细分时请 DBA 核实 |
| DB_CERT_UNTRUSTED | 证书链验证失败，核对 CA、有效期和信任来源 |
| DB_IDENTITY_FAILED | 核对连接名称或 IP 与证书覆盖范围 |
| DB_TRUST_INVALID | 核对信任库路径、权限、格式、证书条目、密码及文件是否被替换 |
| DB_QUERY_FAILED / DB_CHECK_FAILED | 查询或关闭失败、无法可靠分类的故障，交 DBA 核实 |

## 批准文件与秘密

外部绝对目录 700 或 500、`approval.properties` 400，均为作业用户本人持有的真实对象，禁止末级链接。父路径及运行环境由部署方保护。文件至多 4096 字节，UTF-8 四行，键各一次，可换序。首空格写成 `\ `，反斜杠写成 `\\`。禁止控制符、注释、续行、Unicode 转义和空白字段。审批编号首位字母或数字，后续可用点、下划线、横线，总长不超过 64。示意字段如下，尖括号内容须取自真实批准。

```properties
actorId=<正整数部署主体>
approvalId=<审批编号>
username=<获准登录名>
nickname=<显示名>
```

外部原件始终只读。本机模式仅在最终确认后创建独占 700 目录和 400 文件，按 Java Properties 转义并回读。工具仅删除身份未变的本轮临时对象。数据库和可选 JKS 密码在受控子进程环境内短时存在，首账户密码只走管道。禁用终端记录、跟踪及 JVM 调试，限制同机用户和进程权限。工具清理可控缓冲，无法保证擦除 JVM、驱动和操作系统中的全部副本。

## 退出和恢复

| 退出码 | 含义与操作 |
| --- | --- |
| 0 | 预检通过，或开户取得绑定成功回执。开户后勿重跑 |
| 2 / 3 | 参数、环境、预检或复核未通过 / 已取消。独立核对已安装密钥 |
| 4 | 应用明确拒绝。门闩已关闭时复用既有账户，不再开户 |
| 5 | 结果未知。子进程超时（120 秒）、中断、回执不完整、存储异常或未确认成功且临时授权清理失败时，禁止重试 |
| 6 | 已按完整协议判定成功，随后工具清理临时授权失败。保留业务数据，勿再开户 |

没有可靠退出状态时也按未知结果处理。可信 DBA 核对目标实例、获批账户、凭据以及 `user_bootstrap` 的 first_user_id、closed_by、closed_at。禁止重置门闩、删除账户或自动补偿。断电或 SIGKILL 后可能残留 `/tmp/reference-bootstrap-*`、`/tmp/bootstrap-key-*`。先核对作业状态、时间和归属，仅人工处理确认属于本轮的文件与空目录，禁止批量清理。

参考应用按[标准部署 Checklist](../标准部署Checklist.xlsx)在全新数据库执行 install 包中的五份平台最终版和 L3 V001。一次申请 bootstrap、runtime 两个数据库账号，由 DBA 对照「账号授权模板」统一创建和分权。本工具使用 bootstrap 完成首次开户，非 Web 上下文关闭 Auth、Permission、Organization 和 Audit。开户成功后，按[部署说明](../docs/t04-deployment.md)核对回执、首账户和初始化前提。获批 DBA 在专用连接直接执行零参数 V002，核验系统角色、28 项权限及默认策略（仅完整资料读取附加敏感）、实际首账户显式全仓范围。核验 runtime 连接后关闭临时连接、锁定 bootstrap，回收临时权限及批准挂载，使用 runtime 和有效密钥启动 Web。工具不执行迁移、授权 SQL、建库、GRANT 或 Web 启动。

## 终端与验证

IDEA Terminal 已在真实宿主对照新旧标题。JLine 关闭可选字素簇探测，保留 JNI 及无回显检查。中文编辑、返回、取消、密码和终端恢复用 PTY 验证。Apple_Terminal 环境标识的 PTY 测试不代表 Terminal.app 人工验收。命令、范围及人工复验见 [R01 报告](../docs/evidence/bootstrap-java-01-r01/README.md)，原 [Java 工具报告](../docs/evidence/bootstrap-java-01/README.md)保留。
