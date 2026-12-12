# T04 数据库部署与验收

2026-12-12，在 macOS 26.6.2 arm64、Docker 本地镜像 `mysql:8.4.13`（ID 前缀 `07e5e8528c51`）、Python 3.12.6 和 Maven 3.8.3 上执行。实库返回 8.4.13。每个实例独享 tmpfs，端口只绑定到 127.0.0.1，工作目录权限 0700。以下命令以实际私有工作目录、仓库与制品路径的变量名表示。

## 制品与数据所有权

从 L3（dev，基线 `b87c4d7`）当前服务器 POM 消费平台 `e1bbfda2` 构建的独立制品，使用原始 exporter（main，`b0d5bc6`）导出 User 2 份、Auth 2 份、Permission 1 份。检查五份文件与本轮隔离仓库三个 Starter 的 JAR 条目逐字节相同，并使用 shasum 核对全部导出摘要。原始资源路径、执行顺序、GAV 及五份原件摘要见 [manifest](sql-manifest.txt)。

| 原件来源 | Starter JAR SHA-256 |
| --- | --- |
| User | `435f727d10ab84b9bbcdefee77b0c23f137882d795dc635be520ad05520da35d` |
| Auth | `0e06f16d8c9b258cfdfa10e210d03a0c575d29cbd2299612c381509e39c39e00` |
| Permission | `2c0eaf1fbe9d2904f8ab3266ee7bd828975657c052a59bee31dd81f1a60d480b` |

[应用 V001](../../../sql/initialization/V001__init_system_permissions.sql) 的最终 SHA-256 是 `f4d2694507d7f072fe96c735433d9055d8b8a2399ee6b47803622d098186f77f`。它与能力清单并列交付。未增加持久表、所有权声明和应用启动迁移。三个能力冻结的 V1/V2 原件保持原摘要。

## 命令与实库证据

在 L3 根目录，先运行 exporter 与校验，再使用本轮独立的测试夹具。matrix 使用第二套实例的 t04matrix，t04run 保留给正式候选的正常部署与浏览器。

```bash
../platform-sql-exporter/export-sql.sh sql/export.properties -- -s "$SETTINGS" "-Dmaven.repo.local=$REPO"
(cd target/delivery/t04 && shasum -a 256 -c checksums.sha256)
python3 ops/verification/t04_mysql.py start
python3 ops/verification/t04_mysql.py provision "$WORK" target/delivery/t04
python3 ops/verification/t04_mysql.py matrix "$WORK" "$BOOTSTRAP_JAR"
```

A01 的实库部分两次从空库按清单执行 5 份导出 SQL，每库均为 13 张所属能力的业务表，无迁移历史表。A03、A04 使用 MySQL 原生自增起点 71，调用实际 Java 开户入口后按门闩的 `first_user_id` 关联。第二套实例采用最终列级读取权限，部署身份只能读取 user_credential.user_id，无法查询密码摘要。全部数据库句柄采用新连接。业务 DML 持有 Permission 固定写锁；审批、账户资格和闭锁记录都在事务内校验。

完整矩阵输出见[逐项核验](sql-matrix.txt)。每个预期拒绝均比较前后五张 Permission 业务表的全行内容。错误码及行数只用于报告，断言还检查记录内容。测试专用增量只写入矩阵库。

| 初次排查与修正 | 实库处理 |
| --- | --- |
| 只给写锁 SELECT，部署及运行读取 FOR UPDATE 均返回 MySQL 1142 | 实测表级 LOCK TABLES 返回 1144。V001 部署身份限列 UPDATE(id) 且 CHECK 固定 id=1；运行身份使用单库 LOCK TABLES 并保留目录只读。再次验证写锁、目录锁定读取成功，目录更新、门闩更新及永久 DDL 均拒绝。 |
| 第一套预览中 14 项业务说明为空 | 在应用 V001 补齐全部 14 条具体说明，重复部署也逐条比较。第二套全新实例重跑目录完整性、并发提交、客户修改说明拒绝、失败回滚和增量授权。第一套预览不能作为最终目录验收。 |

隔离矩阵用 JDK 17.0.1 运行已含新 BootstrapCommand、Permission 依赖的分阶段 server JAR（SHA-256 `493fa62f9a8f84e38a6185dad9145735dc06ca5e57083d90f08eaaa0b37fb80e`）。矩阵中临时关闭外键检查仅限 DBA 制造孤儿首账户的一次测试连接；被测 V001 连接始终启用外键检查。并发的两个独立 mysql 进程只有一个提交，后一个报告已有一致状态，未填充任何 Permission 应用管理审计。

业务运行账号无目录写权限。事务内发生最后一步主体分配 INSERT 被撤回后，14 条目录、角色与角色绑定均回滚。后续增量验证明确给已批准系统角色增加单项新编码，既有撤销绑定/撤销主体未恢复，普通角色权限未变化。测试版 `fixture:read` 仅存在于矩阵代码，未注册进正式目录。


## 最终候选实际部署

在第二个实例的全新 t04run 数据库使用最终 JDK 21 候选 `eb715a5ffa252013e83d2e598d436017a326f7b64d877996970ea4742e4569de`。令 JAVA_HOME 指向 Zulu 21.0.6，再执行以下命令。

```bash
python3 ops/verification/t04_mysql.py bootstrap "$WORK" "$FINAL_SERVER_JAR"
python3 ops/verification/t04_mysql.py initialize "$WORK"
```

两条命令退出 0。首账户实际 ID 为 71。开户者读取六张 Permission 表分别返回 1142；V001 部署者尝试读取密码摘要返回 1143。2026-12-11 18:58:31.179412 UTC，测试变更 T04-LAB 提交，数据库身份 deploy@%、获批部署主体 73002、系统角色实际 ID 1。独立查询结果如下。

| 数据库事实 | 实际值 |
| --- | --- |
| user_bootstrap.first_user_id | 71 |
| 启用且有业务说明的目录 | 14 |
| 启用的 GLOBAL system-admin 权限绑定 | 14 |
| 首账户与 system-admin 的关系，GLOBAL 两项租户资格为空 | 1 |
| subject_id=1 的角色关系 | 0 |

随后锁定专用 bootstrap 和 deploy 身份，两者新连接均返回 3118，移除临时审批挂载。Web 联调只使用单独的 runtime 身份。后续 HTTP、Chrome 和故障专项完成后，两套带本轮标签的 tmpfs 实例及其临时凭据均已回收。SQL 导出与数据所有权、非 1 首账户绑定、重复/冲突/回滚、版本增量专项已取证；业务 API 与浏览器的证据由 T04 总报告归档。
