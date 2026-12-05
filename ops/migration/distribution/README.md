# P01 数据库迁移执行器（冻结）

本说明供已选用该历史执行器的部署人员使用。研发侧的标准 SQL 交付入口为工程中的 `ops/migration/export-sql.sh`。以下连接设置、批准锁和自动迁移操作只适用于此迁移 JAR。

准备 Java 17 或更高版本。脚本使用 JAVA_HOME/bin/java，也支持 PATH 中的 java。在本目录运行下列命令，或者从任意目录使用脚本的完整路径。每一行是单独的操作。

```sh
./migrate.sh
./migrate.sh info
./migrate.sh validate
./migrate.sh export --output ./customer-sql
java -jar migration.jar migrate
java -jar migration.jar export --output ./customer-sql
```

数据库操作处理包内清单批准的模块。T03 正式包包含 User、Auth。全新空库按审批执行 `./migrate.sh baseline-0 "$APPROVAL_ID"`，随后运行 `info`、`validate` 及常规 `migrate`。User 兼容专项和 User、Auth、客户测试模块的组合专项仅在独立验收库使用。每个包的应用和平台版本、模块顺序、来源坐标和批准摘要记录在 JAR 根目录的 `migration-plan.properties`，模块原始描述位于 `META-INF/migration/descriptors/`，输入制品摘要和原始许可声明位于 `META-INF/migration/`。部署连接配置只接受数据库参数；更换迁移模块须由研发重新核对应用装配、审批锁定计划并构建。

有迁移任务时，管理员先准备 MySQL 8.4 目标库，并按获批脚本授予专用迁移账号所需 DDL、历史记录访问及数据变更权限。业务运行账号使用独立凭据。核对备份与维护窗口后，把 `migration.properties.example` 复制成 JAR 同目录的 `migration.properties`，填写目标库名、JDBC 地址和账号。可用 `MIGRATION_CONFIG` 指定另一个配置文件。相对配置路径以调用目录为准。环境变量 `MIGRATION_SCHEMA`、`MIGRATION_URL`、`MIGRATION_USERNAME` 优先。交互终端按提示输入密码，自动化部署通过受保护的 `MIGRATION_PASSWORD` 注入。避免在终端命令、工程文件和日志中记录凭据。

User 专项使用独立测试库。迁移账号需对目标库直接拥有 SELECT，以识别既有对象。其余权限按目标表授予，User 历史表需要 CREATE、INSERT、UPDATE、INDEX，三张 User 业务表需要 CREATE、ALTER、INSERT、REFERENCES。共库首次安装须由 DBA 核对现存对象和备份、批准后显式执行 `./migrate.sh user baseline-0 "$APPROVAL_ID"`。已有手工初始化、未知结构或失败记录时，请先保留现场，交 DBA 复核。

多模块清单首次安装到全新空库时，经 DBA 核对库内没有对象并审批，可执行 `./migrate.sh baseline-0 "$APPROVAL_ID"`。此入口在一把整体部署锁内按清单顺序安装各模块，仅适用于全新空库的多模块交付。已有对象的共库只能按模块逐项审核。

单模块首次安装与已批准的增量升级均运行 `./migrate.sh`。运行 `info` 读取版本与待执行项，运行 `validate` 校验历史与资源。退出码 0 表示成功，非零表示失败。失败后保留输出、备份和实际数据库状态，与 DBA 核查已执行模块、历史、权限和对象结构。MySQL DDL 可能部分提交。

`export` 离线提取批准的原始 SQL，默认生成调用目录下的 `sql-export/`。可用 `--output` 指定新目录，相对路径按调用目录解析。父目录须已存在，使用当前用户或系统拥有的真实路径。路径上的权限及 ACL 应只允许受信账号替换下级目录，支持具有 sticky 位的共享临时目录。若遇到符号链接，可先用 `pwd -P` 查看实际路径。如果输出目录中留有 `INCOMPLETE` 标志，请勿交付。按导出包 README 的模块和版本顺序，用 Navicat 的「运行 SQL 文件」或 MySQL 客户端的 SOURCE 命令逐个执行已审核脚本。升级时先核对现有版本和适用路径。手工执行后如需切换到 Flyway，必须先核对数据库结构与历史并取得明确的基线审批。
