# 首次账户初始化工具

在已完成数据库交付的 L3 参考应用中，用一次非 Web 作业创建首个可登录的账户。成功后一次性门闩永久关闭。命令名中的 admin 不授予管理角色、菜单或全局业务权限。已有账户、遗忘密码或不确定上次结果时，先走部署方核验和恢复流程。

## 开始前

- 仅供已获真实授权的本机开发部署。确认目标库、审批记录和部署主体，DBA 已按 T04 清单部署 User、Auth、Permission 原始 SQL 并按应用接入指南分权。专用开户账号只需对账户、凭据表 SELECT/INSERT，对门闩表 SELECT/UPDATE。不要交付管理员或日常运行凭据。预检不能证明权限范围。
- 使用受控的 macOS 或 Linux、Bash 3.2+、POSIX 本地文件系统、可写的私有临时空间和可信 PATH。检查工具、解释器、JAR、上级目录、ACL 与本机作业身份。避免终端录制、Shell 跟踪、日志采集、进程转储和共享 OS 用户。请直接运行文件，不要 source 或通过脚本软链接调用。
- 需要实际 Java 17/21 可执行文件和兼容的 L3 Spring Boot 可执行 JAR，含支持受控密码反馈的 User 及对应依赖。先核对交付来源、签核摘要、内嵌配置和依赖。工具只检查清单、入口类和本轮文件摘要，无法鉴定来源。不得使用自定义数据源、配置导入、额外的 Profile 激活或会改写连接的制品。
- 需要 CPython 3.9–3.13、标准库 venv 和固定的官方 Connector/Python 9.4.0。只运行已有环境时不要求 venv 创建能力。无需 MySQL CLI、Maven、Node 或 Docker。选择密钥操作时另需可信的 Auth key-tool 和 OpenSSL 3。
- 只支持明确的 `local`、`127.0.0.1` 和启用 TLS 的 MySQL 8.4。加密但不校验证书链或主机身份，**只限可信回环开发环境**。不支持远程、生产、明文、代理、多主机、自定义 JDBC 属性、客户端证书或组织 CA 等配置。此类部署请由控制面按实际 TLS 和身份验证要求使用原生 Java 入口，禁止改认证插件、借用运行账号或为通过预检降低要求。

## 运行向导

从项目根目录执行 `./bootstrap-tool/bootstrap.sh`，或进入工具目录执行 `./bootstrap.sh`。用 `./bootstrap.sh --help` 查看参数。内部路径以脚本实际目录为基准，所有显式路径用绝对路径。目录可完整复制，保留执行位，勿附带虚拟环境、本机配置、缓存、日志、批准文件、私钥或真实密码。单独交付示例（先按实际位置设置这些非秘密路径）：

```bash
./bootstrap.sh --jar "$APP_JAR" --java "$JAVA_HOME/bin/java" \
  --python "$VENV/bin/python" --key-tool "$KEY_TOOL"
```

没有平台源码也可使用。若工具未自动找到合适的环境，按提示选择解释器、提供文件或重新检测。脚本不构建应用、不安装系统软件、不执行数据库迁移、授权或补偿操作。

1. **环境**。核对 Java、Python 和 JAR 的实际路径。只自动选择上一级 `server/target/` 中唯一满足结构的 JAR，多候选须显式指定。需要其他版本时用 `--java`、`--python` 或 `--jar`。缺少驱动可确认安装、更换解释器、重新检测或退出。
2. **数据库**。输入 local、回环地址、端口（默认 3306）、库名（1–64 位 ASCII 字母、数字或下划线）、专用账号（1–32 位，另允许点和横线）。确认后无回显输入数据库密码。立即检查连接、认证、目标库访问和固定查询。每次运行最多预检五次。失败可只改密码、账号、地址与端口、库名，或全部重填。返回连接步骤即废弃原预检，需重输密码。不会自动尝试其他凭据。
3. **Auth 密钥**。依次使用 `--key-tool`、`BOOTSTRAP_KEY_TOOL` 或同一工作空间的 `platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh`。可重新指定工具，不搜索 PATH 中的同名脚本。核对实际路径，选择 check 检测或 init 生成/复用，输入仓库外的可信目录。确认后调用原工具，检查退出码和返回目录，执行开户前再做 check。已有有效安装独立保留，开户取消或失败不会删除或轮换。选择跳过必须另行输入 yes，最终显示 SKIP。跳过 Auth 签名密钥准备不会影响首次账户创建。但后续正常启动认证服务前，必须准备有效的 RSA 签名密钥并配置正确的密钥目录，否则应用可能无法正常启动或提供认证服务。
4. **部署批准**。按下节选择已获授权的本机辅助准备或外部挂载。核对实际获批目标。批准文件不授予权限。
5. **首次账户密码**。无默认值。等到出现“（无回显）”再输入，两次必须一致。按单行 UTF-8 传递，保留大小写、Unicode、引号、反斜杠和首尾空格。禁止 NUL、CR、LF、无效编码及二进制输入。工具传输上限每行 4096 字节，终端还受系统行编辑限制。数据库密码同时拒绝 Spring 占位符开头 `${`。账户密码业务规则全部由 Java 判定。不要把密码粘贴到普通提示。
6. **执行**。核对制品、Profile、预检、密钥、授权和目标。仅输入 yes 执行，默认取消。实际调用 `java -jar "$APP_JAR" --bootstrap-admin`，不增加启动参数。部署授权由 Java 终审，User 在同一事务内写入账户和凭据并关闭门闩。

普通提示下 `:h` 帮助、`:b` 返回、`:q` 取消。用 `::q` 表示字面量 `:q`。回车采用方括号中的值。密码区不识别导航，输入前可返回，输入中可 Ctrl+C。密码不一致会重收。只有匹配 Java 退出状态和完整反馈的 REQUIRED、TOO_SHORT、TOO_LONG、INVALID_FORMAT、REJECTED 五类新密码拒绝才可在确认审批仍有效后重输，每次仍需确认执行。策略服务、凭据服务、存储或门闩故障请维护人员核对，不自动重跑。

## 解释器与离线交付

显式 `--python` 优先，其次检测工具上一级的 `.local/bootstrap-venv/bin/python`、PATH 中的 python3 和 /usr/bin/python3。使用隔离模式，用户 site 和 PYTHONPATH 不参与。兼容环境可在同机同路径复用。向导仅在明确同意后创建全新环境并安装固定 wheel，不会覆盖已有目录。驱动元数据标明 GNU GPLv2（含 FOSS License Exception），另行分发 wheel 前需按交付方式核对许可。手工准备时在工具目录确认目标尚不存在后执行：

```bash
(
  set -e
  umask 077
  v=../.local/bootstrap-venv
  mkdir -p ../.local
  mkdir "$v"
  python3 -I -m venv "$v"
  "$v/bin/python" -I -m pip --isolated install --no-deps --only-binary=:all: -r requirements.txt
)
```

失败时先检查权限、网络和 wheel 可用性。不要在未知或不完整的环境上覆盖安装。换机器或目录应重新创建。离线交付可在联网的可信准备机运行 `python3 -m pip download --only-binary=:all: --no-deps --platform any -r requirements.txt -d "$WHEELS"`，核对来源、许可和校验值后单独转交通用 wheel。在目标机的上述安装命令加入 `--no-index --find-links "$WHEELS"`。Java 本身无需 Python，镜像不必包含该工具。

## 独立 MySQL 预检

只需 `check_database.py` 和有固定驱动的解释器。由可信调用方通过管道写入单个 UTF-8 JSON 对象并关闭写端，最多 32768 字节。不要把数据库密码作为命令参数。下例用 Python 在交互终端安全收集，按实际填写数据库名和账号。

```bash
../.local/bootstrap-venv/bin/python -I - <<'PY'
import getpass, json, subprocess, sys
request = dict(profile="local", host="127.0.0.1", port=3306,
               database="reference_app", user="reference_bootstrap",
               password=getpass.getpass("专用开户数据库密码 "))
run = subprocess.run([sys.executable, "-I", "check_database.py"], input=json.dumps(request).encode())
sys.exit(run.returncode)
PY
```

仅接受这六个字段，port 为整数。stdout 只有一份 JSON，含布尔 success、字符串 code 和安全中文 message。仅 DB_CHECK_OK 退出 0，其余退出 2。连接、读取、写入各 5 秒，脚本闹钟 15 秒，向导另设 18 秒进程超时。返回空、格式异常、未知码、退出码不匹配均停止。

| 状态 | 核查方向 |
| --- | --- |
| DB_CONFIG_INVALID / DB_DRIVER_MISSING | 输入边界、解释器或版本 |
| DB_CONNECTION_FAILED / DB_CONNECTION_TIMEOUT | 目标与网络响应，不能据此断言服务停止 |
| DB_AUTH_FAILED / DB_ACCESS_DENIED / DB_NOT_FOUND | 登录来源和凭据、目标库授权、库名及交付记录 |
| DB_TLS_FAILED | 服务端 TLS 能力和协商设置 |
| DB_QUERY_FAILED / DB_CHECK_FAILED | 固定 SELECT 1 结果或未能可靠分类的故障 |

两端使用同一组字段，JDBC 为 `jdbc:mysql://127.0.0.1:<port>/<database>?sslMode=REQUIRED&connectTimeout=5000`。Python 使用固定版本的纯 Python 驱动，借用其握手解析，在认证前检查 TLS 标志，连接后再检查 is_secure。升级驱动时须复验该内部接口、无 TLS 拒绝和缓存未预热的认证。预检不会查询应用表，不证明 JDBC、表结构、写权限、授权或门闩满足业务要求。

## 批准与非交互作业

只有部署控制面已核实作业身份、目标和真实审批后才能操作。本机模式先确认授权，按批准记录输入正整数 actorId（部署主体，Java long）、approvalId（首位字母或数字，余下允许字母、数字、点、横线、下划线，总长不超过 64）、username 和 nickname。只在最终确认后于 /tmp 创建专属 700 目录并写入 400 文件，按 UTF-8 转义反斜杠及空格，拒绝控制字符和超过 4096 字节的内容。

外部模式只读指定绝对目录中的 `approval.properties`。目录权限 700 或 500，文件 400，均由当前作业 OS 用户拥有，末级不能是软链接，父目录由部署方保护。仅接受四行 UTF-8 的 `actorId=…`、`approvalId=…`、`username=…`、`nickname=…`，键唯一，可换序。空格可转义，首空格必须转义，反斜杠写成双反斜杠。注释、续行、Unicode 转义及其他复杂 Properties 请由部署方核实后走原生入口。工具不改写或撤回外部批准。

非交互要求 `--non-interactive --confirm`、全部连接字段、外部批准和明确密钥策略。下例中函数名代表部署方已有的可信秘密提供器，必须**依次输出数据库密码、账户密码各一行，以 LF 结束并关闭管道**。禁止命令行带密码、将密码存入脚本或重定向到普通文件。输入超时 10 秒，缺失或额外行均拒绝。作业不会申请授权、创建审批、安装依赖或自动重试。

```bash
provide_bootstrap_secrets | ./bootstrap.sh --non-interactive --confirm \
  --profile local --host 127.0.0.1 --port 3306 --database "$DB_NAME" --user "$DB_USER" \
  --approval-dir "$APPROVAL_DIR" --jar "$APP_JAR" --keys check \
  --key-tool "$KEY_TOOL" --key-dir "$KEYS_DIRECTORY"
```

若已批准暂不准备密钥，用 `--keys skip` 替换 check 及密钥目录选项。非交互的 confirm 同时确认 SKIP 警告。Java 环境按白名单新建，配置位置限定 classpath，显式指定 Profile、数据源及 Hikari 属性、禁止 SQL 自动初始化，传入 REFERENCE_DEPLOYMENT_DIR。账户密码仅通过可信 stdin 传给 Java。数据库密码在预检管道及 Java 子进程环境内短时存在。Shell 无法保证擦净全部内存副本，须限制同机进程和环境读取权限。

## 结果与恢复

| 退出码 | 操作 |
| --- | --- |
| 0 | 已取得匹配审批编号的 Java 成功回执。不要再次开户。 |
| 2 / 3 | 参数、环境、预检或复核未通过 / 操作者取消。按提示核实后处理。 |
| 4 | Java 明确拒绝。按稳定错误码处理，门闩关闭时复用已有账户。 |
| 5 | 结果未知或需人工核验。包括执行中断、Java 120 秒超时、回执缺失、持久化异常等。禁止自动重试。 |
| 6 | 已确认提交但临时授权清理异常。保留账户和门闩，仅处理残留。 |

即使外层终端断开或没有退出码，也先由可信 DBA 核对目标库的开户主体、账户、凭据与门闩闭合时间，再用正式登录确认。不要删除账户、重置门闩或根据临时文件推断提交状态。工具只会清理自身可确认归属的临时授权，保留已安装密钥。SIGKILL、断电可能留下 `/tmp/reference-bootstrap-*`。人工核对作业进程已退出、路径、所有者、时间和审批记录后，仅处理本轮明确归属的文件与空目录。遇到未知文件或链接先隔离核查，禁止批量删除。

T04 首次开户成功后，按[部署指南](../docs/t04-deployment.md)核对实例、数据库和获批首账户。由同一部署主体使用独立部署账号，在专用连接直接执行零参数 V001，核对系统角色和 14 项权限。使用 R03 时再按同一指南完成 V002、零参数 V003、V004 和运行授权。本工具不会自动执行授权。

完成后由 DBA 锁定或撤回开户账号并收回授权专用权限，控制面撤回外部批准挂载。常规 Web 使用独立低权限账号、有效 RSA 目录、关闭引导的原生 Spring Boot/IDEA 入口。不要继承开户环境。未来可在同一应用镜像中分开执行一次性 Java 作业与常规 Web 服务，分别投递身份及资源。本工具不提供日常启动或容器编排。

工具自测可在工具目录用已准备的解释器执行 `../.local/bootstrap-venv/bin/python -B -m unittest discover -s tests`，实库联合测试仅在应用工程的隔离验收环境执行。
