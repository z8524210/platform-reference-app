# L3-T03-R03 参考应用与 SQL 交付验证

2026-12-05 至 12-06，参考应用在 `dev` 的 `4ac4858544090fe133fabb0c485823325927fb6d` 上实施，SQL 工具在 `main` 的 `55652cb35391ee57f687fcc5302552d608ce04d3` 上实施。两个工作树开工时均干净。本记录覆盖专项的 SQL 导出、L3 构建与独立实库部分。专项统一结论见[平台治理报告](../../../../platform-parent/docs/governance/l3-t03-r03/README.md)。

## 制品和执行环境

- 从平台最终 `runtime-repo` 封存的 Maven 仓库复制已构建的 28 个 JAR 和配套 POM。目标仓库事前排除了全部 `com/platform`，第三方镜像也排除了该目录。八个 Starter 的每份资源与本次工作树逐字节一致。[平台 JAR SHA-256](platform-jars.sha256)
- 参考应用与 SQL 工具使用各自独立的源码副本，从 Maven 解析依赖。JDK 17.0.1 和 21.0.6 的后端 `clean verify` 各执行 13 项测试。JDK 17 使用现有 17.0.1 x86_64，Maven JVM 设置了 `-XX:TieredStopAtLevel=1 -XX:+UseSerialGC`。JDK 21 为原生 arm64。每个 Boot 包内的 14 个平台 JAR 都与同一批制品逐字节一致，正式包内没有 Flyway。Boot 默认的 dependencyManagement 仍包含其上游管理项，参考应用的实际 Maven 依赖树没有选用这些组件。
- 环境为 macOS 26.6.2、Maven 3.8.3、Python 3.12.6，MySQL 8.4.13 镜像 ID 为 `sha256:07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b`。前端 Node 22.16.0 的 17 项测试、类型检查及独立输出目录的 Vite 构建均通过，构建保留既有的 chunk 体积提示。
- 客户装配、命令、环境、退出码、关键拒绝场景和实际结果见[运行记录](verification.txt)。其中 `$WS` 为工作区，`$RUN` 为本次独立验收目录，`$INSTANCE` 为夹具打印并在结束时回收的私有目录。业务账号只在隔离实例上创建，审批文件、密码和密钥只由本轮夹具在其私有目录或进程内生成。

## SQL 交付

八项能力均由实际 Maven 原件导出。User 和 Auth 各有两份 SQL，Permission、Tenant、Organization、Settings、File、Audit 各一份。全量包共 10 份，User/Auth 参考应用包共 4 份。两种 JDK 下参考应用分别通过默认及显式配置入口导出，交付目录逐文件相等。检查了每个模块单独选择、Settings/User/File 组合和全量装配。每次核对描述来源、清单模块、顺序、原 JAR 文件字节和 SHA-256。[四类实际交付清单](manifests.txt)

ERP 客户消费两个平台 JAR 和自己的原始资源，新增 V10 后按数值排序生成 7 份 SQL。无平台依赖的普通 Maven 客户导出自己的 3 份 SQL。独立客户验证覆盖模块环、缺失依赖、重复数值版本、表及约束所有权冲突、资源跨来源冲突、五类旧部署字段拒绝、旧缓存、篡改副本、非法配置及并发导出。输出保护单测 2 项通过。实际完整交付位于 SQL 工具的 `target/delivery/l3-t03-r03-runtime-eight/` 和 `target/delivery/l3-t03-r03-runtime-reference/`。

全量客户验证首次构造 POM 时缺少 Boot 依赖管理，第三方传递依赖尝试解析 3.5.9 而离线镜像缺件。按项目正式客户用法继承 Boot 3.5.16，导入同批平台 BOM 后重新执行完整客户装配。独立普通 Maven 客户继续使用自己的 POM。

### 在同批制品上复验

在参考应用根目录设置 `REPO` 为已安装本批制品的 Maven 仓库，`BUNDLE` 为刚导出的参考应用 SQL 目录，`SERVER_JAR` 为从同仓库构建的 Boot JAR。记录 start 输出的私有目录为 `INSTANCE`。本夹具只操作自己带标签的新容器。

```bash
python3 -B ops/verification/t03_artifacts.py "$REPO" "$SERVER_JAR" 0.2.0-SNAPSHOT --delivery "$BUNDLE"
python3 -B ops/verification/t03_mysql.py start "$BUNDLE"
# 将 INSTANCE 设为上一步打印的本次目录，后续命令在同一个 Bash 中运行。
(
  set -eu
  trap 'python3 -B ops/verification/t03_mysql.py stop "$INSTANCE"' EXIT
  python3 -B ops/verification/t03_mysql.py bootstrap "$INSTANCE" "$SERVER_JAR"
  python3 -B ops/verification/t03_http.py verify "$INSTANCE" "$SERVER_JAR"
)
```

快速启动指南第 3 节的 Bash 脚本已原样在 Bash 3.2 上验证，使用实际 Maven 3.8.3、上述离线仓库和测试镜像设置。同一指南中的建号及授权片段由 DBA 身份在已选中的新测试库执行。两项结果见运行记录中的 `guide-export` 与 `guide-grants`。

## MySQL 开户与认证

测试部署账号在自建 tmpfs 容器的两个库分别通过 MySQL CLI 执行来自参考应用交付目录的 4 份 SQL。执行前核对清单来源、版本顺序、清单中的摘要及 checksums.sha256，并与实际 JAR 的 SQL 原件核对。两个库刚安装后均只有 7 张业务表。一个库保持无历史表全程运行，另一个库在安装后放入两张不可访问的同名旧表，用来观测兼容性。这是无任何迁移行的不透明表夹具。测试期间平台账号没有旧表权限，MySQL 记录旧表读写次数均为 0。实际历史版本及数据升级的覆盖另见平台实库验收。

| 验证范围 | 最终候选实测 |
| --- | --- |
| 账号与权限 | 运行及开户账号尝试 CREATE 均收到 MySQL 1142。指南的 SQL 片段在已选中的隔离库原样执行成功，开户只获 3 张 User 业务表权限，运行只获 7 张业务表权限。正式引导完成后锁定开户账号，再连接返回 3118。 |
| 开户 | 未批准、审批文件可写、错误密码策略、运行账号代开户均拒绝并无残留。撤回凭据 INSERT 后验证事务回滚。并发两进程恰好成功一次，账户/凭据/闭合门闩为 1/1/1。丢失成功回执后可核查终态，重跑拒绝。 |
| 正式应用运行 | 普通账号启动 `java -jar`，登录、受保护请求、在线身份均为 200，匿名为 401。实库 `MySqlConnectionIT` 1 项通过。最终实库使用的 Boot JAR 摘要为 `d77a30511bb3b1a14df03060219eb8207ab9520e6ad78eb145db8e256667aaed`。 |
| Auth 默认值 | 通过第三个隔离库对照 SHOW CREATE、业务账号的只读 DEFAULT 函数、真实 INSERT 和正式包启动行为。初次使用 DROP DEFAULT 恢复后登录返回 503。其 SQLState 为 HY000、MySQL 错误码为 1364，即使字典仍返回 COLUMN_DEFAULT IS NULL。最终正式包拒绝两列各自的 DEFAULT 0、DEFAULT 1 和 DROP DEFAULT，共六次启动均退出 1 且指出列名。逐列 SET DEFAULT NULL 后，省略该列的实际 INSERT 返回 NULL，重新启动的服务均响应 200。[默认值复核](default-semantics.txt) |
| 认证安全 | 跨 JVM 合法会话 200，错误受众、密钥、签名和过期令牌 401。停用/恢复/改密/重置后旧资格在有效期内失效。刷新轮换、旧凭据重放、撤销后继会话、退出、CSRF/Origin 拒绝和 Cookie 属性均符合原断言。 |
| 故障终态 | 依次模拟账户、会话、密钥权威不可用，各返回 503，恢复后原令牌 200。HTTP 专库最终为 2 个账户、2 份凭据、1 个重放撤销、0 个租户绑定会话。夹具以不可预测的创建标签核对归属，回收容器和本轮全部凭据。 |

早期候选在跨 JVM 重启测试中使用 10 秒有效期的令牌，重启后实际返回 401。随后将重启与资格撤销的测试令牌设置为 3 分钟，明确检查令牌尚未到期。用独立的 3 秒签发进程先验 200、等到真实到期再验 401。生产认证策略未调整。表中结果全部来自最终候选重新建立的新库。

末轮复核补充了 Auth 等能力依赖列的默认值运行契约，通过只读 `DEFAULT(列) ... LIMIT 0` 识别 MySQL 字典中无法区分的缺省状态。最终封存批次重建 User、Auth、Organization、Settings、File 五个 Starter，另外 23 个 JAR 与前一批次逐字节一致。运行记录列出全部 28 个 JAR 的比较结果。本页 Maven、SQL 导出和实库证据均在最终封存制品上重新执行。前端源码没有本轮改动，复用本专项同源码上的 Node 测试、类型检查和 Vite 构建结果。

本轮没有连接或部署负责人的真实数据库。Navicat 的图形界面操作和负责人 T03 人工验证按授权继续暂停。P01、R01、R02 原始证据与 L3 开工 HEAD 逐字节相等，Git 树分别为 `f2881b7442de11d6b2b8ad81abb4f5e392b7ee16`、`d9af0ac6e415f7292c318ffec656c07830835a4d`、`08300d3ad3abd4a1c20759c6d956bd1f4ea676ce`。[负责人实践步骤](../../getting-started.md)
