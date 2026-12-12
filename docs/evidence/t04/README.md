# L3-T04 基础管理与菜单权限技术验收

**2026-12-12，V3 → V3，技术验收 PASS。T04-A01–A16 通过。** 隔离 MySQL、独立打包的后端和 HTTPS 下的 Chrome 已完成两种身份的管理闭环。Review R-02 技术整改完成，待负责人接受。T04 停在负责人复核和人工体验节点。

## 基线、范围和制品

| 工程 | 开工基线 | 本轮影响 |
| --- | --- | --- |
| platform-reference-app | dev，b87c4d7d62455ced49cb9109c049ecd1a6828e89 | POM 增加 BOM 管理的 Permission Starter。实现应用授权、HTTP、Vue 管理页面、部署 SQL、验证夹具和接入说明 |
| platform-parent | prod-L2-20261202，e1bbfda2d6f2f959e960adb74363792450c05263 | 从该提交的源码归档构建独立制品。工作区仅更新 L2-T19 跨层状态 |
| platform-sql-exporter | main，b0d5bc655f66f8393e4fb1f75eb798ee6dc2bdd3 | 两份现有参考应用配置及 README 增量登记 Permission，使默认导出入口与当前 L3 POM 一致 |
| engineering-assets、工作空间根 | 均为非 Git 目录 | 使用既有规范；平台能力、公共 API/SPI、SQL exporter 实现、Auth key-tool、bootstrap-tool、AGENTS.md 未修改 |

开工时三个 Git 工作树及暂存区均干净，提交号仍为表中基线。独立构建使用新目录，排除开发机被忽略的 application-local 配置。新增业务类只依赖 L2 公开 API/SPI。使用实际全局 AGENTS、三个工程 AGENTS、Engineering Assets 1.0.0 的 JD01–JD09、EV01–EV04，以及与部署说明中 Shell 片段相关的 SH01–SH03。历史 T01–T03 和前序专项的关闭记录保留。初判依据为授权、浏览器安全及真实数据库写入，终判依据为实际依赖、生产代码、初始化 DML、浏览器和客户运行入口的完整差异。无新 Maven 模块、前端依赖或持久表。

L3 候选编译目标 17，Boot 3.5.16，Maven 3.8.3。独立消费同一批次的 0.2.0-SNAPSHOT。JDK 17.0.1 和 21.0.6 各完成 25 项测试、Boot 打包及 16 个内嵌平台 JAR 的逐字节核验。JDK 21 上另显式执行 MySqlConnectionIT、CredentialFailureIT 共 2 项。Node 22.16.0、pnpm 10.20.0、MySQL 8.4.13 和实际 Chrome 环境见各专项记录。终验所用 JDK 21 JAR 摘要为 `eb715a5ffa252013e83d2e598d436017a326f7b64d877996970ea4742e4569de`。[制品摘要](runtime-sha256.txt) · [变更文件](files.txt)

## 验收矩阵

| 编号 | 结论 | 本轮实际证据 |
| --- | --- | --- |
| A01 | PASS | 解析实际依赖树及有效 POM，16 个平台库与独立仓库相同。导出 User 2、Auth 2、Permission 1 份原件共 13 张表；L3 初始 DML 单独交付。[清单](sql-manifest.txt) |
| A02 | PASS | 最终 JAR 使用 DeploymentApproval、可信 stdin 及专用数据库身份非 Web 开户；该账号读取六张 Permission 表均被 MySQL 拒绝。开户成功后专用账号锁定，新连接拒绝。[实库证据](sql.md) |
| A03 | PASS | 合法自增起点使首账户 ID 为 71。V001 关联门闩中的 71；主体 1 的角色关系为零。获批账户随后登录并管理用户及角色。 |
| A04 | PASS | 目标库及实例、审批身份、账户状态、门闩、编码冲突和中途 INSERT 拒绝均核对数据库终态；并发和重复执行只提交一次。停用、已撤权及客户数据保留，增量夹具通过。[矩阵](sql-matrix.txt) |
| A05 | PASS | 真实 Servlet 与 CLI 上下文按需装配。User 提供主体资格，两个管理 SPI 按可信身份授权。对两种权威数据源分别注入 SELECT 故障，获得 503，恢复读取权后回到 200。 |
| A06 | PASS | 管理员创建普通用户、替换资料、查询列表及详情、停用并恢复；普通用户按授权只读；重复用户名实测 409。 |
| A07 | PASS | 实际管理员重置、普通用户和受保护管理员本人改密；旧会话 401、旧密码 401、新密码登录成功。比较器故障实库 IT 核对 503 与普通登录拒绝的区别和脱敏响应。 |
| A08 | PASS | 新建、查询、修改普通角色、停用和恢复。状态变更影响普通主体后续访问。 |
| A09 | PASS | 单项绑定及解除真实提交，配置权限可查询；解绑后原 Token 失去访问资格。 |
| A10 | PASS | 单项授予和撤销角色，权威保存关系及后续 API 响应一致；Chrome 在分配弹窗逐项确认生效。 |
| A11 | PASS | 普通用户管理写入、伪造身份、附加租户、敏感权限绑定、自授角色、持有角色扩权及启用含不可委派授权的历史角色均被拒绝，核对实际关系及角色状态。 |
| A12 | PASS | 普通 API 无法授予、撤销、修改或停用系统角色、解除必要权限、停用或重置受保护账户。测试核对系统角色只绑定实际首账户。保存关系查询含停用角色及无效资格，另有策略测试覆盖。 |
| A13 | PASS | 管理员和普通用户看到不同菜单和按钮，撤权后的列表请求 403，页面返回概览，直接进入无权页面同样受控。普通用户仍可访问本人功能。[8 张页面截图](web.md) |
| A14 | PASS | 同一个客户端、完全相同的原始 Token，查询 200 → 撤角色 403，本人查询 200 → 重新授予后查询 200。另测角色启停、权限解绑及多角色合并。无刷新和重新登录，Token 仅保存在内存。[HTTP 证据](http.txt) |
| A15 | PASS | 真实 Chrome 验证旧路径单 Cookie 升级、同名双 Cookie 写入拒绝和重新签发、刷新、退出及重新登录。HTTPS 下检查 HttpOnly、Secure、Strict、host-only 与实际请求路径，管理和本人路径均无刷新 Cookie。 |
| A16 | PASS | 两轮独占 MySQL、最终 JAR、生产 dist 和真实 HTTPS 浏览器验证。补齐业务说明后在第二套空库再次部署并重采截图；前端 22 项测试、两套类型检查与构建通过。[部署](../../t04-deployment.md) · [实际使用](../../administration.md) |

## 实现及边界

[部署指南](../../t04-deployment.md)说明五份能力 SQL、已有开户命令、V001、权限撤回、正常启动和后续版本增量的顺序。部署方校验真实发布工单、库名、实例及批准目标，在单连接内失败即停并回滚。L3 维护应用 DML；SQL exporter 校验能力模块的数据所有权。使用客户已有的审批及版本记录即可完成部署，应用运行时不需要初始化服务、统一门闩、版本表或 DDL 权限。

[后台使用说明和 HTTP 接口](../../administration.md)覆盖用户、角色、权限、两类单项授权和本人密码。User 校验账户与凭据，Auth 核验在线会话，L1 Security 建立主体，Permission 判断有效动作。管理能力同时取决于已提交的权限和受保护角色资格。角色与账户保护依据真实 GLOBAL 角色关系。普通角色可委派的精确编码为 user:read、role:read、permission:read。菜单由同一次有效权限读取生成。页面状态过期时由服务端作出拒绝。

可复用的客户接入包括一个已有 Starter、两项 Permission SPI、现有 User SPI、一个按版本交付的应用 DML。部署方要承担权限审批，以及分权账号及运行数据库的配置成本。MySQL 8.4.13 的锁定读取需要额外授权，运行账号使用仅本应用库的 LOCK TABLES，故可在该库持有显式锁；门闩和权限目录保持只读。两种身份的实测证明基础管理后台可以交付使用。组织/仓库数据权限、管理员移交及高负载容量不在此次验证范围。

User 与 Permission 分别控制自身事务。撤权或资格变更对后续新授权判断生效，不取消已通过检查的在途操作。外部 DBA 改动受保护关系时需要协调维护窗口。管理请求的密码字段经过业务校验，普通 JSON 管理入口未设置登录接口专用的 16 KiB 请求体上限。前端生产构建有主块超过 Vite 默认 500 kB 提示阈值的警告。

## 命令、诊断与复核

在仅含本轮源码与交付资源的客户目录分别切换 JDK 17、21。命令中的路径变量由验证者绑定到自己的隔离目录；密钥、测试密码、Cookie 或 Token 均不作为命令参数或归档内容。

```bash
mvn -B -s "$SETTINGS" "-Dmaven.repo.local=$REPO" -f server/pom.xml clean verify
mvn -B -s "$SETTINGS" "-Dmaven.repo.local=$REPO" -f server/pom.xml org.apache.maven.plugins:maven-help-plugin:3.5.1:effective-pom org.apache.maven.plugins:maven-dependency-plugin:3.8.1:tree
python3 -B ops/verification/t03_artifacts.py "$REPO" "$FINAL_SERVER_JAR" 0.2.0-SNAPSHOT --with-permission
python3 -B ops/verification/t04_http.py "$WORK" --certificate "$TLS_CERT"
python3 -B ops/verification/t04_http.py "$WORK" --certificate "$TLS_CERT" --authority-outage
node ops/verification/t04_cookies.mjs
mvn -B -s "$SETTINGS" "-Dmaven.repo.local=$REPO" -f server/pom.xml -Dtest=MySqlConnectionIT,CredentialFailureIT test
```

HTTP、Cookie 和前端专项使用同一个回环 HTTPS 代理对接真实后端。Cookie 脚本使用 T04_TLS_CERT、T04_BROWSER_INPUT、PLAYWRIGHT_MODULE、BROWSER_EXECUTABLE。故障专项独占夹具，短暂撤回指定读取权限，在 finally 中恢复后再验证。实际数据库命令、SQL 回滚和增量证据见[数据库记录](sql.md)，前端命令及截图见[前端记录](web.md)。

中间尝试遇到离线 Maven 缺插件、分阶段 Web 尚未提供 Permission SPI、单元测试夹具缺少 GLOBAL 空租户值、隔离副本漏复制配套 SQL，以及 HTTP 验收客户端重新登录时携带已失效 Bearer。已分别改用本地第三方镜像、完成生产接线、修正测试夹具、补齐独立交付目录和修正测试客户端。数据库锁权限与前端重复导航的问题及复测结果分别记入 SQL、浏览器记录。最终验收采用修正后相同的业务代码和 SQL。历史 PASS 未计入本轮证据。

架构正反例、默认导出入口、独立 ERP 客户及八能力组合验证均实际执行。ERP 首次离线运行缺 Maven compiler 3.1 插件，使用本地第三方镜像预热独立 ERP 工程后重跑通过。[构建与验证摘要](checks.txt)。完成后已停止本轮 Web、HTTPS 代理以及两套带专属标签的 MySQL 容器，回收私有夹具和 TLS 测试私钥。

首次开户工具 CLI 排版仍为低优先级延期项。未执行 Auth key-tool、开户工具跨平台历史全矩阵、无关能力全量实库、V4 发布或生产部署。三仓暂存区为空，未暂存、提交、推送或开启后续任务。负责人接受和正式关闭仍待单独决定。
