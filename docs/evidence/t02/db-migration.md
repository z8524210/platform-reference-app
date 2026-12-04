# T02 独立数据库迁移专项

2026-12-04，V2。以本轮隔离 Maven 仓库中的真实 User Starter 在新建 MySQL 8.4.13 上执行。数据库专项通过，覆盖 T02 的首次安装、共库存量保护和部署权限分离。当前生产 L3 作业没有业务 SQL。旧 V1 的实际升级须按平台 User 迁移规范另行审核。

## 制品与环境

| 项目 | 实际取证 |
| --- | --- |
| 构建基线 | 平台提交 `32787e3c38708e1324220e12c1db625661377998`；独立 POM 导入 `platform-bom:0.2.0-SNAPSHOT`；Maven 3.8.3、JDK 21.0.6、release 17。 |
| User 资源来源 | `capability-user-starter-0.2.0-SNAPSHOT.jar` SHA-256 为 `ac069dd1c1dda9df4c83f87276da94eb282dcdc7c2266429600967f0cdf0dc06`。运行依赖树只包含这一项平台 JAR，无 Spring 业务依赖。 |
| 迁移组件 | `flyway-core` 与 `flyway-mysql` 均为 11.20.3，`mysql-connector-j` 为 26.10.0。由作业显式选定，传递依赖为 Jackson 2.19.1 和 protobuf-java 4.36.1。 |
| SQL | Starter 的 `db/platform/user/V1__create_user_accounts.sql` SHA-256 为 `6039de176d2e712a77e5836435ce3d88bf88d3da49fcf6c041943ca93098b609`，V2 `V2__document_user_schema.sql` 为 `8de76d6b438459f0fe9a4176fe11d32683187652e252a2c0a03ac9a7062021a5`。两份 SQL 均直接从 Starter 加载。 |
| 实库 | Docker Hub `mysql:8.4.13`，本次镜像清单摘要 `sha256:dda33f32f0a2dce4cdbf3ffc3ea4db2a99d8f3fa4f22ad41986995f5b9fa46e5`。通过 `SELECT VERSION()` 确认实际服务器。 |

## 实际命令

从 L3 的 `ops/migration` 目录执行。下列变量分别指向本轮制品仓库与 Maven 设置。平台制品准备与部署用法见[接入指南](../../getting-started.md)。

```sh
mvn -B -o -s "$MAVEN_SETTINGS" -Dmaven.repo.local="$REPOSITORY" \
  package dependency:build-classpath dependency:tree \
  -Dmdep.outputFile=target/runtime-classpath.txt -Dscope=runtime \
  -DoutputFile=target/dependency-tree.txt
python3 verify_mysql.py
```

构建、数据库脚本退出码均为 0。正式测试运行使用作业 JAR 与解析的运行依赖。脚本仅为 L3 专属历史和真实旧 V1 场景附加测试类路径。Docker 仅绑定随机回环端口，数据放在内存卷，使用随机口令，结束时按本次创建返回的容器 ID 停止并由 `--rm` 回收。

## 实库结果

| 验收场景 | 数据库终态 |
| --- | --- |
| 空库与重复执行 | `user migrate` 两次的执行数为 2、0，`user validate` 成功。仅有 User 三张业务表及 `flyway_user_history`。成功 SQL 历史为 V1 和 V2，Flyway checksum 分别为 `403039688` 和 `1768929548`，22 个 User 列带有 V2 注释。 |
| 合法共库 | 有一条可核对的客户记录，普通 `migrate` 被拒；显式 `baseline-0 T02-USER` 后得到版本 0 BASELINE 和 V1/V2 两条成功 SQL。重复执行 0 个脚本，校验和与空库一致，客户记录主键和内容均保持原值。 |
| L3 独立历史 | 正式作业 `reference migrate` 在没有 L3 资源和历史时正常退出，未创建历史。仅额外加载测试目录 `db/reference` 后，显式批准生成 `flyway_reference_history` 的 0 BASELINE 和 V1 SQL，再次迁移执行数为 0。User 历史保持原值。移除测试资源，正式作业拒绝接管这张历史。 |
| 命名与所有权 | 已有同名业务表、业务视图、历史视图以及其他表持有的 User 命名约束，四个独立库均在写历史前被拒。重新查询对象集合与既有行，拒绝前后一致。 |
| 校验和、旧 V1 和失败历史 | 在专用负例库更改 V1 checksum 后，`validate` 与 `migrate` 均失败，该 checksum 仍保留。另用原始制品和原生 Flyway `target("1")` 准备真实 V1。作业拒绝直接升级，V1 历史和未加 V2 注释的结构保持原值。将测试历史标记失败后再次被拒，失败标记保留。 |
| 库级授权精确匹配 | `partial_revokes=OFF` 时，对含下划线的 `t02_explicit` 授予转义库名的 SELECT，实际执行 User V1/V2 成功。另授未转义的 `t02_scope` 通配权限，作业对 `t02_scope` 和相似库 `t02xscope` 均拒绝。仅在本次容器切换为 ON 后，原授权作为字面名称允许访问 `t02_scope`；只具连接所需表级权限的相似库仍被拒。 |
| 账号分离 | 迁移账号获得目标库直接 SELECT 以查看全部表与约束。对专属历史授 CREATE/INSERT/UPDATE/INDEX（锁定读需要 UPDATE），对三张 User 表授 CREATE/ALTER/INSERT/REFERENCES，成功执行 V1/V2。运行账号仅获 `flyway_user_history` 的 SELECT，实测身份及读取均正确；CREATE、ALTER、DROP、历史 UPDATE、User 业务 SELECT 和 UPDATE 共六项均被 MySQL 以 1142 拒绝。 |

Flyway 校验覆盖版本化脚本和历史。部署前仍需由库所有者核对备份、实际结构、既有数据和维护窗口。当前作业只处理已审核的首次安装和完整 V1/V2 的重复执行。检查到失败历史、V1 单版本或中途留下的对象时停止，由负责人决定恢复路径；本轮未演练生产备份恢复。
