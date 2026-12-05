# T03 正式包实库与 HTTP 验收

2026-12-05，在 macOS 26.6.2 arm64 上，使用 Zulu JDK 21.0.6、Docker CLI 29.9.3、Python 3.12.6 和 OpenSSL 3.6.4 执行下列检查。MySQL 实际返回 8.4.13。容器镜像 ID 为 `sha256:07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b`，MySQL 数据目录使用独享 tmpfs，端口仅映射至宿主机回环。所有账户、口令和密钥均为本轮生成。快速启动指南中的开户权限另在全新实例复验，开户者仅可读取 User 历史，在账户及凭据表上拥有 SELECT、INSERT，在门闩表上拥有 SELECT、UPDATE。正式包使用这些权限完成了并发开户、回滚和结果核对。

| 实测制品 | SHA-256 |
| --- | --- |
| P01 正式 User、Auth migration.jar | `31be8919f05943ac0d0b87604bb0c1b0cea3cc80e8c8ba0cb0564e1509641d1f` |
| 源外独立构建 reference-server-0.1.0-SNAPSHOT.jar | `e121f1794d42b6c51a84b06eb521e1b733cfe66c21f913a4d037b0a9144b32cc` |

## 命令与制品使用方式

在 L3 根目录执行。设置 `SERVER_JAR` 为本轮冻结的独立构建文件，`WORK` 为 `start` 输出的临时目录。下列命令使用变量表示该次运行的临时路径。初次联调曾在迁移前授予运行账户表级 SELECT，MySQL 返回 1146。夹具现先执行迁移再授予运行权限。机器默认的 Java 8 无法运行 release 17 制品，以下命令显式选择 JDK 21。每次完整复验创建一个新实例。独立脚本不接受外部 MySQL 目标。部署、运行和受控账户夹具各使用独立数据库账户。测试预期的子进程拒绝均由夹具断言。每个验证阶段进程的实际退出码均为 0。

```bash
export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
MIGRATION_JAR=ops/migration/target/t03/delivery/migration/migration.jar
python3 ops/verification/t03_mysql.py start
python3 ops/verification/t03_mysql.py migrate "$WORK" "$MIGRATION_JAR"
python3 ops/verification/t03_mysql.py bootstrap "$WORK" "$SERVER_JAR"
python3 ops/verification/t03_http.py verify "$WORK" "$SERVER_JAR"
python3 ops/verification/t03_http.py seed-browser "$WORK" "$SERVER_JAR"
python3 ops/verification/t03_mysql.py migration-guards "$WORK" "$MIGRATION_JAR"
# 在该实例的浏览器验收也已完成后执行
python3 ops/verification/t03_mysql.py stop "$WORK"
```

`bootstrap` 调用正式 `java -jar "$SERVER_JAR" --bootstrap-admin`，使用保护目录和标准输入。HTTP 测试运行 `java -jar "$SERVER_JAR"`，由操作系统选择空闲回环端口。第二账户和资格变更由测试进程从制品提取依赖，以 `javac --release 17` 编译单独的非 Web 测试入口，使用 `UserAuthentication.verify` 确认实际操作人，随后调用 `UserManagement` 的公开 API。测试端读取数据库的聚合值核对终态。开发机启用 HTTP 回环例外，另启仅信任 HTTPS 来源的后端检查 Secure 属性。测试运行使用 10 秒 Access Token、连续失败阈值 3、冷却 3 秒和失败统计窗口 5 秒。

## 逐项结果

| 项 | 预期与实测 |
| --- | --- |
| A03 正式迁移 | 两个新库各执行 `baseline-0 T03-VERIFY`。User、Auth 分别执行 2 条脚本，各库共 7 张业务表和 2 张历史表。User 历史为 V1/V2 成功，Auth 历史为经批准的 BASELINE 0 及 V1/V2 成功。正式 `validate` 成功，重跑 `migrate` 均为 0/0。 |
| A04 审批、结构、锁及升级 | 缺审批首次安装、已占用 User 对象的整批零基线、显式 User 零基线均拒绝。冲突库只保留原测试对象。独占目标库锁时正式读取作业超时拒绝。另一次实际从 MySQL 观察到同一正式作业连接持有 ref、Auth、User 三把锁，作业结束时三把锁均释放。由正式资源建立 Auth V1，正式包执行 1 条脚本升级到 V2。由正式资源建立的 User V1 拒绝升级，历史仍只有 V1。 |
| A06 首次账户 | 错误密码策略输入、缺少批准挂载、批准文件权限为 0600、仅有 Web 数据库权限的进程均失败且保持 0/0/0。批准文件 0400、目录 0700、部署主体与独立开户账户均匹配时成功。门闩关联同一账户与凭据，并保存批准主体。 |
| A07 并发与重复 | 两个真实 JVM 同时对同一空账户库引导，恰有一个退出 0。再次执行失败。账户数、凭据数和已关闭门闩数均为 1。 |
| A08 失败与结果核对 | DBA 暂时撤回开户者对凭据表的 INSERT，真实引导报错，账户、凭据、已闭门闩数均为 0，恢复授权后可完成。另一库丢弃成功作业的输出，按可信数据库状态核对三者均为 1 和门闩的关联，再次引导仍被拒绝。这里验证成功回执丢失。事务故障通过真实写入拒绝单独验证。 |
| A09 运行隔离 | Web 显式开启 `platform.user.bootstrap-enabled` 导致启动进程非零退出。合法 Bearer、来源和 CSRF 请求访问引导 URL 返回 404。运行账号尝试同一个 CLI 无法创建账户。按指南锁定专用开户账号后，实测新连接被 MySQL 3118 拒绝，并移除测试专属批准文件。 |
| A10 登录、A12 在线认证 | 匿名访问系统状态为 401，真实账户规范化登录返回 200，带 Bearer 访问状态和本人资料均为 200。成功体只有 Access Token 与其到期时刻。Refresh Token 仅经 Cookie 发放。 |
| A11 登录保护 | 不存在、非法格式的名称与错误密码收到相同公开业务码和 401。大小写及外部空白变体累计到一个实际冷却记录，冷却内正确密码仍为 401，冷却及窗口结束后正确密码登录成功。 |
| A13 JWT 检查及重启 | 由其他受众与其他 RSA 密钥的合法服务签发的凭据、签名字节有变化的凭据和自然过期的凭据均为 401，返回 Bearer Challenge。先关闭签发 JVM，再用同一部署密钥启动新的 JVM，原有效会话访问为 200。 |
| A14 可信身份 | 两个真实主体的 8 个交错请求全部取得各自的字符串用户 ID。请求自报身份头、查询参数不改变本人资料，仅凭该头访问得到 401。 |
| A15 资格失效 | 对第二账户执行停用、恢复、本人改密、管理员重置，返回的资格版本依次为 2、3、4、5。每一步后旧资格的 JWT 在自然过期前被拒绝。禁用中登录为 401，恢复或更换密码后的合法登录为 200。 |
| A16 注销 | 注销返回 204，清除刷新 Cookie。数据库已撤销行数增加 1，同一未过期 JWT 再次访问为 401。 |
| A17 刷新、A18 重放 | 正常刷新为 200，更新两个凭据，新 Access Token 可用。使用当前有效 CSRF 并再次提交已消费的旧刷新凭据为 401，已发出的后继 Access Token 在自然过期前也为 401。数据库恰有一个记录重放且已撤销的会话。 |
| A21 Cookie 与 CSRF | 实测 Refresh Cookie 为 host-only、HttpOnly、SameSite=Strict、Path=/api/auth，具有正 Max-Age。HTTPS 配置发 Secure，显式本地回环 HTTP 例外清除该属性。注销同名同路径 Max-Age=0。登录、刷新、退出分别验证缺失 CSRF、错误 CSRF 和错误 Origin，共 9 个 403。所有检查的认证响应含 no-store。 |
| A22 权威依赖 | 合法 JWT 发出后依次撤回运行账户对 User 账户表及 Auth 会话表的 SELECT，并短暂移开验收实例专属的密钥清单。三次在线身份请求分别为 503，故障响应通过内部诊断文本检查，每次恢复后同一个 JWT 立即返回 200。 |

两个账户、两份凭据、一个已记录重放撤销的会话、零条租户会话是 HTTP 专库的最终聚合状态。临时验收脚本保存的脱敏标准输出见 [mysql-output.txt](mysql-output.txt)。真实浏览器交互、两个标签页和网络时序由浏览器验收单独记录。

## 临时资源

首轮配置排查、先行联调、最终候选、最小授权复验所使用的实例和临时目录均已回收。最小授权复验使用相同的两个正式包，按上述 start、migrate、bootstrap、verify、stop 顺序完成，五个命令均以 0 退出。实库夹具的清理命令先按不可预测的标签核对容器归属，然后停止自带 `--rm` 的容器并移除本次生成的私有临时目录。

在两个浏览器后端和前端全部停机后执行最后一次 stop。`docker ps -aq --filter label=reference.t03` 输出为空，四个本轮临时目录均不存在。数据库口令文件、测试账户输入、临时 RSA 密钥和引导批准文件均随所属目录回收。
