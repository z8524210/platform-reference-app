# TIME-01 独立应用与真实开户验证

2026-12-13。L3 按 **V3** 验证。覆盖共享审计默认值、客户制品、新库初始化、应用时间写入及授权事务。适用 Engineering Assets 1.0.0，按 JD01–09、EV01–04 和涉及命令的 SH01–03 核对。整体验收和负责人签核由平台汇总，本记录不关闭 TIME-01 或 T04。

## 边界与制品

- L3 从 `dev@69c07737430b3995f47d6869e6bb1ee4008bc0c6` 开始，初始工作区和暂存区干净。独立消费平台 `prod-L2-20261202@8b4055616b5c5ce9e05bd48b25c13b97e65ce2d4` 加本轮改动。提取工具为 `main@8b17569609647eb854652abe1be36e3713af888b` 的生产实现。版本、POM、API 类型、应用依赖和前端不变。
- 使用本轮 JDK 21 隔离仓库副本构建 server，未带入已有 target、被忽略的个人 local 配置、审批或密钥。两版应用各自核对 Boot 实际内嵌 16 个平台 JAR 与仓库原件字节相等。消费批次为平台 r21c。与后续 r21d 逐一核对 ZIP 条目和内容，差异仅为 16 个 `pom.properties` 的生成注释，实际类与 SQL 相同。工具单独使用不含平台制品的第三方离线缓存副本，内嵌密钥脚本与受控原件一致。[65 项 SHA-256](artifacts.txt)覆盖双 JDK 双 JAR、平台 JAR/POM、L3 SQL 和实际能力交付。
- SQL Exporter 按新输出目录 `target/delivery/time-01` 配置执行。七份外部 SQL 的来源、次序、路径、SHA-256 及与实际 Starter JAR 原件一致性均通过。User V1–V3、Auth V1–V2、Permission V1–V2 共 13 张表。L3 继续单独交付五个步骤，未修改已执行的 V001–V004 字节。V002/V004 用原件。新装选 [TIME-01 V001](../../../sql/time-01/V001__init_system_permissions.sql) 和 [TIME-01 V003](../../../sql/time-01/V003__init_permission_policy.sql)，仅增加版本说明、改变取时及回执别名。新回执用 `changed_at_local`，旧回执按 `changed_at_utc` 解释。不得合并两套入口、替换已部署版本或重跑。
- 本机 `target/time-01/` 是 Git 忽略的独立复核副本。含 JDK 21 构建的 `bootstrap-tool.jar`、`reference-server-0.1.0-SNAPSHOT.jar`、`delivery/` 和只含本次五步的 `l3/`。校验清单 `checksums.sha256` 的 SHA-256 为 `a326cc9835a77a979c9b00bee5514ec2202536c9c0f95b88dcc099624129a0ec`。没有覆盖原体验包或发布。按[接入指南](../../getting-started.md#部署时间约定)核对时间与全新隔离库，在 `target/time-01` 先执行 `shasum -a 256 -c checksums.sha256`。按[部署说明](../../t04-deployment.md)完成七份能力 SQL 后，可用 `java -Duser.timezone=Asia/Shanghai -jar bootstrap-tool.jar --jar reference-server-0.1.0-SNAPSHOT.jar` 在相符的 +08:00 环境开户，再按顺序完成 L3 步骤。
- 既有实践库未连接。当前正常 UTC 部署要求 JVM 和会话按同一 UTC 约定，历史值的原约定不能由当前会话推断。切换需根据实际业务数据另定方案。无历史业务数据迁移建设、转换或恢复验收，也无需负责人对原实践库执行 SQL。

## 时间字段和实库

[运行入口](../../../ops/verification/time_01.py)使用回环独占的 MySQL 8.4.13 容器，每轮新库，仅在新实例启动时按场景指定服务端偏移。工具与运行 JDBC 都不带强制时区属性。先查 `@@session.time_zone`、`CURRENT_TIMESTAMP(6)` 和 `UTC_TIMESTAMP(6)`，再从 `performance_schema.variables_by_thread` 关联运行用户，核对 Hikari 会话。每次写入都通过实库时钟窗口核对原始值。下表的时间均为 2026-12-13 当地时间。

| 父 JVM 与 Web | MySQL / Hikari | 账户创建和更新 | 凭据创建和更新 | 门闩关闭 | V001 角色 | V003 策略 |
| --- | --- | --- | --- | --- | --- | --- |
| UTC | +00:00 | 06:29:23.312847 | 06:29:23.397416 | 06:29:23.449043 | 06:29:32.983209 | 06:29:38.949659 |
| Asia/Shanghai | +08:00 | 14:28:03.461309 | 14:28:03.488556 | 14:28:03.492551 | 14:28:09.944570 | 14:28:13.364335 |
| Asia/Tokyo | +09:00 | 15:29:31.313184 | 15:29:31.435031 | 15:29:31.494728 | 15:29:39.179171 | 15:29:43.348833 |

- **TM-A05、A16、A18、A19**。上海工具从 `TZ` 取值，UTC 和东京显式传 `-Duser.timezone`，Web 继承对应的 `TZ`。独立测试客户端检查子 JVM 的启动参数、实际 ZoneId 和空环境对 TZ 的隔离。三次真实开户用独立工具预检、外部授权和受控输入。凭据写入失败后账户、凭据和已闭合门闩均为 0。并发两次退出 0 和 4，复跑退出 4，三项计数保持 1/1/1。首次实库运行时，预置自增 ID 在失败事务后已被消费，原验证夹具用预置值恢复试验门闩时 SQL 失败。已修正专项夹具，先断言实际 ID 已递增，再用已提交的首账户 ID 验证 V001，并在新库重新运行。未调整生产代码或约束应对该问题。
- **TM-A16、A20**。同一部署主体由 `closed_by` 读取。零参数 V001 九列回执与实际账户及时间一致，重复拒绝。另起 +08:00 新实例执行 V001 竞争，两笔均观察到锁等待，只有一笔提交，目录、角色、角色权限、主体绑定为 14/1/14/1。末项 INSERT 被拒整笔回滚，禁止恢复已撤销关系，临时表清理通过。零参数 V003 新增 2/2/16，缺失授权时回滚、异常门闩和策略冲突拒绝，原有行保留。V004 后验证运行身份 10 项越界拒绝。V005 前后比较三张自有表的 SHOW CREATE TABLE（排除四列注释）和全部行，确认 `DATETIME(6) NOT NULL`、索引、约束及已提交策略均保留，四列注释更新。未新增表。
- **TM-A07**。登录后以实际 `auth_session.created_at` 秒数核对 HTTP 返回的 `accessExpiresAt`。专项显式配置 20 分钟，三组均为 1200 秒，刷新和会话分别为 7 天、30 天。真实鉴权、改密和刷新通过。原前端 `web/src/api/auth.ts` 使用 `Date.parse`，`web/src/store/modules/auth.ts` 以 `Date.now()` 比较。账户审计的 Java API 往返见平台 User 专项，L3 HTTP 账户视图不直接发布这两个字段。
- **TM-A08、A15、A17**。通过实际 Web JAR 完成角色及授权、状态切换和策略修改。Permission Java 审计、`reference_grant_confirmation.confirmed_at` 和 `reference_permission_policy_audit.changed_at` 的最早与最晚时间落在操作窗口。策略表 `update_time` 与末笔流水相同。未确认、陈旧确认及越权拒绝，两类审计失败同库回滚，三组授权并发的 HTTP 终态通过。[MySQL 与业务结果](mysql.txt)保留具体时间和请求结果，剔除临时目录与端口。
- 现行测试夹具无显式场景时从启动环境取当时的固定偏移，在私有容器启动时设置，Linux 客户测试 JVM 使用同一偏移。该调整不影响上面三组显式场景的实际启动参数，补充了建库前只读会话断言。另起新实例，`TZ=Asia/Shanghai` 证实默认 +08:00、Linux JRE 17.0.21.1 交互及管道开户、中断和丢回执的处理、V001–V005、锁定部署身份、登录及退出。另用 `TZ=Asia/Tokyo` 证实默认 +09:00、隔离网络上的 DNS 与 IP、TLS 身份、JKS、单 Profile 和原 JAR 开户。测试容器及临时密钥、审批材料已回收。未动密钥工具生产实现。

## 构建与复验命令

macOS 26.6.2 arm64、Maven 3.8.3、OpenJDK 17.0.1 x86_64、Zulu 21.0.6 arm64、Boot 3.5.16、Connector/J 9.7.0（服务）和 26.10.0（工具）、Python 3.12.6、OpenSSL 3.6.4。双 JDK 各自 server **30**、bootstrap-tool **12**，失败、错误和跳过均为 0。各自独立 CLI **11** 项通过。离线 Maven 插件前缀检索提示非必需插件缺少缓存，Shade 提示重复 Manifest，另有 xml-apis 重定位提示。目标均实际完成。

下列命令从 L3 根目录执行，合并重复步骤并以变量代替临时目录。B 为新建私有目录，R 是本轮平台仓库的 `cp -cR` 副本，T 是第三方缓存的独立副本。两个构建目录各 68 个受控输入已与最终源码和 SQL 逐字节对照。导出使用同批 POM、主资源和 SQL 的独立副本。

```bash
set -euo pipefail
umask 077
key_source="$PWD/../platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh"
for v in 21 17; do
  export JAVA_HOME="$(/usr/libexec/java_home -v "$v")"
  export PATH="$JAVA_HOME/bin:$PATH"
  S="$B/$v"
  mkdir -p "$S"
  git ls-files -co --exclude-standard server/pom.xml server/src bootstrap-tool/pom.xml bootstrap-tool/src bootstrap-tool/tests sql |
    tar -cf - -T - | tar -xf - -C "$S"
  if [[ $v == 21 ]]; then export TZ=Asia/Tokyo; else export TZ=UTC; fi
  mvn -o -B -Dmaven.repo.local="$T" -Dauth.key.source="$key_source" -f "$S/bootstrap-tool/pom.xml" clean verify dependency:tree
  (cd "$S/bootstrap-tool" && python3 -B -m unittest discover -s tests -v)
  if [[ $v == 21 ]]; then export TZ=Asia/Shanghai; fi
  mvn -o -B -Dmaven.repo.local="$R" -f "$S/server/pom.xml" clean verify dependency:tree help:effective-pom
  python3 -B ops/verification/t03_artifacts.py "$R" "$S"/server/target/*.jar 0.2.0-SNAPSHOT --with-permission
done

export JAVA_HOME="$(/usr/libexec/java_home -v 21)"
export PATH="$JAVA_HOME/bin:$PATH"
mkdir -p "$B/export"
git ls-files -co --exclude-standard server/pom.xml server/src/main sql | tar -cf - -T - | tar -xf - -C "$B/export"
../platform-sql-exporter/export-sql.sh "$B/export/sql/export.properties" -- -o "-Dmaven.repo.local=$R"
D="$B/export/target/delivery/time-01"
(cd "$D" && shasum -a 256 -c checksums.sha256)
J="$B/21/server/target/reference-server-0.1.0-SNAPSHOT.jar"
K="$B/21/bootstrap-tool/target/bootstrap-tool.jar"
for zone in Asia/Shanghai UTC Asia/Tokyo; do
  python3 -Bu ops/verification/time_01.py "$D" "$J" "$K" "$zone"
done
TZ=Asia/Shanghai python3 -Bu ops/verification/bootstrap_tool.py "$D" "$J" "$K" --recovery --linux
TZ=Asia/Tokyo python3 -Bu ops/verification/bootstrap_remote.py "$D" "$J" "$K"
```

另以 `TZ=Asia/Shanghai python3 -Bu -` 编排 [V001 实库矩阵](../../../ops/verification/t04_mysql_matrix.py)。仅在临时目录创建 Lab，依次 `start_lab('+08:00')`、`assert_lab()`、`provision(D)`、`verify(lab, J)`，在 finally 核验独占容器标签并回收。另以 Python 标准库检查 SQL 来源和 JAR 字节、Git 原件、部署指南链接及命令语法。

**L3 结论为 V3 范围内通过。** 本轮仅涉及上述时间行为和直接消费路径。未复跑 R01 全量人工终端、旧 T04 前端整套浏览器、密钥轮换或历史 T03 专项，未用历史 PASS 代替本轮证据。未修改页面、依赖、数据库字段类型、安全机制或认证有效期。真实数据库与 HTTP 使用 JDK 21 构建的制品，Linux 用独立 JRE 17 运行，未将两套后端构建计为两套完整实库验收。未连接客户环境、未发布或操作 Git 历史。TIME-01 待负责人复核。
