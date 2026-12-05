# 导出应用实际使用的 SQL

在本目录运行一次即可从应用 Maven 装配生成 SQL 交付目录。

```sh
./export-sql.sh
```

默认读取脚本旁的 `sql-export.properties`，输出到本目录的 `target/delivery/sql/`。导出期间无需启动应用、连接数据库、输入凭据或构建迁移 JAR。查看参数可执行 `./export-sql.sh --help`。

## 指定应用与输出

默认配置为 UTF-8 文本，每个键填写一次。

```properties
application.pom=../../server/pom.xml
modules=user,auth
output=target/delivery/sql
```

- `application.pom` 指定可独立解析依赖的 Maven 应用 POM。准备好它使用的父 POM、BOM、实际运行依赖和 Maven 插件。若使用本地开发 SNAPSHOT，先将正确修订安装到导出所用的同一仓库。[参考应用制品准备](../../docs/getting-started.md#2-准备-maven-制品和应用)
- `modules` 填写本次装配中全部迁移描述声明的模块标识，用逗号分隔。依赖优先，无依赖先后约束的模块按配置顺序处理。版本化 SQL 按数值段排序，例如 V2 先于 V10。模块选择需与实际装配一致。
- `output` 指向尚不存在的新目录。再次导出时改用新路径，保留上次交付用于核对。父路径各级须由系统或当前用户拥有，且其他用户无法替换下级目录，支持带 sticky 位的共享临时目录。使用真实路径；macOS 的系统别名 `/tmp`、`/var` 可直接使用。配置值中的相对路径均相对于该配置文件。中文和空格按原文填写，配置中的路径不加引号。

例如某客户在 `客户项目/sql-export.properties` 中配置独立应用 `erp-backend/pom.xml`。若该应用装配 User、Auth，并声明自有模块 `demo-business`，可使用：

```properties
application.pom=erp-backend/pom.xml
modules=user,auth,demo-business
output=交付记录/首批 SQL
```

从任意工作目录执行下列命令，将示例路径替换为本机实际位置。命令行上的带空格路径须加引号。`-f` 的相对路径从命令调用目录解析。指定 settings、profile、属性或离线模式等 Maven 选项时，放在 `--` 之后；选项中的 settings 路径从调用目录解析。

```sh
"/path/to/ops/migration/export-sql.sh" -f "/path/to/客户项目/sql-export.properties"
# settings、插件和所有依赖均已就绪时，可指定离线 Maven 仓库
"/path/to/ops/migration/export-sql.sh" -f "/path/to/客户项目/sql-export.properties" -- -o -s "$SETTINGS" "-Dmaven.repo.local=$REPO"
```

支持可独立构建的单模块 Maven JAR 应用。导出机器需 JDK 17+、Maven 3.6.3+ 和 Python 3.8+，Maven 实际使用的 JVM 也须为 17+。客户无需平台源码；开发与验收应使用项目明确支持的 JDK 版本。

导出器需要在目标 POM 所在目录写入临时 POM，使相对父 POM、外部资源目录、profile 和过滤配置仍从应用所在目录解析。每次将构建及输出指向新建临时目录。Maven 只处理生产资源、按应用的普通 JAR 打包规则生成本次资源制品，并用 `dependency:list` 解析实际 runtime 依赖。应用资源过滤和 JAR 的包含/排除规则会影响最终交付内容；请确保迁移 SQL 在正常 Maven 打包后仍保留预期字节。此流程跳过应用编译、测试及 Spring Boot 重新打包。

应用若依赖其他 reactor 模块，先将必需制品提供给当前 Maven 仓库。当前入口支持标准主资源与普通 JAR 绑定，允许 Spring Boot 后续 repackage。遇到不能确认对主资源影响的自定义打包执行会报出插件和执行 ID。依赖先前 `target` 的生成资源、重定向插件的主输入输出，以及将临时构建路径或时间戳写入迁移 SQL 的构建超出支持范围。此类客户可将版本化 SQL 与描述随独立普通依赖 JAR 提供。

客户自有 SQL 可放在应用资源或自有普通依赖 JAR 中，每个模块提供唯一的 `META-INF/platform/migration.properties` 和对应版本化 SQL。描述中的 `module`、`location`、`requires` 和数据对象归属须与资源相符。可对照独立 ERP 客户夹具的 [应用 POM](src/test/fixtures/customer-erp/erp-backend/pom.xml)、[导出配置](src/test/fixtures/customer-erp/sql-export.properties) 和 [模块描述](src/test/fixtures/customer-erp/sql-resources/src/main/resources/META-INF/platform/migration.properties)。

## 交给 DBA

默认参考应用的交付目录形如：

```text
target/delivery/sql/
├── 01-user/              # User V1、V2
├── 02-auth/              # Auth V1、V2
├── README.md             # 本次交付的实际执行顺序与说明
├── manifest.txt          # 应用、模块、依赖、来源坐标、原路径、交付路径及摘要
└── checksums.sha256      # 每个 SQL 的 SHA-256
```

在交付目录执行以下任一命令，确认全部文件校验成功。将清单及本次实际执行的版本随发布记录留存。SHA-256 用于发现文件内容变化；制品来源可信性、SQL 业务正确性与目标库兼容性仍须单独核对。

```sh
shasum -a 256 -c checksums.sha256   # macOS
sha256sum -c checksums.sha256      # Linux
```

**首次安装**。参考应用的 SQL 面向 MySQL 8.4。确认目标库、字符集、已有对象及备份策略后，在符合要求的新库内使用 Navicat 或 MySQL 客户端，按包内 README 所列模块和版本逐个执行。每个文件执行成功再进行下一项。MySQL DDL 可能隐式提交，失败后应停止，核对已生效对象与数据后再决定如何恢复。手工执行不会产生 Flyway 历史；如还需启动本参考应用，先阅读 [User/Auth 的数据库就绪条件](../../docs/getting-started.md#4-核对参考应用的数据库就绪条件)。

**已有库升级**。开发者新增版本化 SQL 并验证后，更新相应 Maven 制品，选择新输出目录并重新导出全部资源。DBA 按客户上一批实际执行记录、清单和当前数据库结构，挑选本次新增 SQL。先备份，在副本审查新增脚本与客户字段、索引、约束和数据的兼容性。保留已发布 SQL 的原始版本和内容。完整交付目录不应在存量库整体重放。导出器只生成交付文件，客户版本判定、SQL 审核及数据库执行由具体项目负责。

## 常见失败

| 现象 | 处理 |
| --- | --- |
| Java 或 Maven 使用 JDK 8 | 检查 `java -version`、`javac -version` 和 `mvn -version` 所列 Java；按第 1 节环境说明在当前终端选择工程支持的 JDK 17 或 21。Maven 实际 JVM 也须满足要求。[环境与目录](../../docs/getting-started.md#1-环境与目录) |
| 缺少父 POM、BOM、插件或依赖 | 核对目标 POM、Maven settings、镜像和本地仓库。首次解析可能需要访问制品仓库；导出无需访问目标数据库。 |
| dependency:list 配置或属性筛选了依赖 | 按诊断核对 Maven 插件、属性和命令行选项，确保列出当前应用全部 runtime 依赖。仅供分析的依赖筛选请放在单独的插件执行中。 |
| 选择模块与实际模块不同，或依赖 JAR 含迁移 SQL 却缺少描述 | 对照报错中的所选、发现、缺少、多余模块及制品坐标、实际路径。检查生效的 profile、运行依赖、描述文件和资源打包。相同 SNAPSHOT 坐标不能保证内容最新；如制品陈旧，在同一仓库安装或获取正确版本后重试。工具不会自动判定所有快照的新旧。 |
| 输出路径已存在 | 查看 `output` 相对于配置文件的解析结果；保留旧包，将 `output` 改为新的交付路径。只把成功导出并通过校验的目录交付客户。 |

`build-delivery.sh`、`plans/application.properties` 和相应批准锁仅供冻结的 P01 自动迁移执行器使用。日常 SQL 导出只维护 `sql-export.properties`，本批资源清单与校验值由导出器生成。Flyway 继续用于已有测试以及经项目确认需要的历史兼容部署。
