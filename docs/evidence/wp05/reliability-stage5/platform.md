# WP05 修正第五阶段 · 平台、契约及源外客户

2026-12-17，v1.2 §7。初判和终判 V3。平台 prod-L2-20261202 @ 3d76058fefdb91d13d4850b018a8dcae7f82cf26 保持只读、无 Git 差异。授权限联合复核。受限原件均在工作区 .local-archive/wp05/reliability-stage5-20261217-001/platform。

## 本轮实跑

在同一工作树用平台 `tools/verify-iam-candidate.py --cache-repo <同 JDK 独立缓存> --run-dir <本轮独占目录> -- -o` 分别复制 482 份实际输入至全新临时输出并排除缓存内全部平台旧件。根 reactor 在隔离仓执行 `mvn -B -o -Dmaven.repo.local=… clean install`，不向个人仓库安装。两次 `tools/compatibility/wp05/verify.py --old <原 WP05 第二阶段同 JDK 仓> --new <修正第二阶段封存仓> --output <新目录>` 直接对实际历史和当前制品复验兼容。

| 运行 | 根构建 | 交付内容比对 | 独立兼容 |
| --- | --- | --- | --- |
| Oracle JDK 17.0.1 x86_64 | 41 模块、292 通过，2 分 41 秒 | 28 JAR 共 935 条目、408 class，主版本 61 | 保留原 284 项，新增 52 项 |
| Zulu JDK 21.0.6 arm64 | 41 模块、292 通过，32.452 秒 | 28 JAR 共 925 条目、398 class，主版本 61 | 保留原 284 项，新增 52 项 |

两次实际构建均 0 错误、0 失败、0 跳过。主机 macOS 26.6.2，Maven 3.8.3，Python 3.12.6，Asia/Shanghai。JDK 运行版本、Maven 版本与上批一致。两组 API 的 javap 声明、描述符、原件清单及差量与修正第二阶段相同。核实旧字节码直接运行、重新编译、默认拒绝、旧代理不适配及显式适配，默认方法重名的两项负例按预期编译失败，显式覆盖均成功。没有授予旧实现未实现的新能力。

[重构及封存内容](platform-build.tsv)逐件列明来源。每套 41 个 POM 逐字节一致。各自 28 个重构 JAR 与其原件的整包摘要不同，解压清单一致，每包仅 1 项 pom.properties 注释不同，其余内容包括 class、资源和 SQL 字节完全相同。重构件只作本轮独立可构建性核对。L3 及源外客户对照以已确认的修正第二阶段同 JDK 封存原件为准。

## 对同批封存证据的复核

本轮执行 audit.py 对照平台 docs/governance/archive/wp05-reliability-stage2 的 archive.sha256、cases.tsv、commands.tsv 和工作区受限 reliability-stage2-20261217-001。1,471 份归档、786 份当前平台输入全部匹配。各 JDK 的 482 个 reactor 输入、测试和客户验证器、平台 POM 和 JAR 69 件、四阶段实际缓存及 repo 清单完全对应。构建校验中曾遇环境文本脱敏差异，排除本机 runtime 路径后重新逐行核对，其余项一致。旧 JDK 21 首轮 l2 失败只作历史记录。使用已修正登记与全量 build2 的 l2final 及终版客户批次。

以下均为同批既有实测复用，未计作本轮新执行。复核实际命令、脚本输入、逐例全名与状态、服务版本、输出和实例清理记录。Docker 29.9.3，MySQL 8.4.13 与 Redis 7.4.12 均与本机镜像 ID 相同。每 JDK 397 个用例中 292 个根测试本轮独立重取，其余 105 个按封存实证核对。

| 复用范围 | 各 JDK 实测数与限制 |
| --- | --- |
| architecture、l2final | 7 与 329 项含依赖方向、字节码、装配覆盖及缺失拒绝。核对原命令及专用架构缓存 6 份登记，本轮常规离线缓存不包含这 6 件，未以普通 Maven 构建代替专用架构证据 |
| permissioncomplete | API-only 独立运行，C04 客户主体与非 Web 23、C05 外部身份 1，不带 User。另有 C04/C05 进程及数据库终态 |
| userfinal | API-only、旧客户、40 项实库、首次开户及重复执行拒绝，C02 和 C09 独立运行 |
| iamfinal | C03/C06/C07 真实 HTTP 与成品进程 4/3/3。C03 仅 User 与 Auth，修改资料无附加读取权。L3 管理编辑仍须读取及修改双权。C06 使用真实 Permission，C07 加 Tenant、Redis |
| tenantfinal、isolation | C08 23 项，L1 独立隔离 8 项。L1 专项按原门禁独立安装对应未变源码，不能把其不同整包摘要套给 L3 |

[逐组核对](platform-cases.tsv) · [运行依赖](platform-delivery.tsv) · [执行与复用区分](platform-runs.tsv)。逐件核实 C02～C09 各自 46、73、45、71、75、109、45、46 个运行依赖摘要与对应 JDK 的本地实际制品一致。独立消费仅代表合成客户。替换 SPI、自有动态代理、真实网络和审批流程须由具体客户另核，禁止新旧 API、策略、Starter 混装。本结论不代替联合性能、L3 业务实办、客户切换或正式验收。
