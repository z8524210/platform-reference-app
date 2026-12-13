# platform-reference-app

这是面向单企业的商品与库存台账参考应用。建设目标是让一个独立客户工程用实际 Maven 制品接入平台，走通从浏览器登录、按仓库调整库存到查询凭证和审计历史的业务流程，再从中提炼可重复使用的客户模板。

**当前入口包括工程概览、个人中心和按权限显示的系统管理。** 管理员可维护用户、角色及其授权。普通用户可修改本人密码。获授权的人事、运维人员还可按目标保护规则管理普通账户，详见[管理后台使用说明](docs/administration.md)。User 核验账户，Auth 在线核验会话，Security 建立可信主体，Permission 在每次受保护操作时读取当前授权。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 首次开户、本机与远程 TLS、密钥准备及自动化 | [独立 Java 开户工具](bootstrap-tool/README.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

后端和前端入口为 `server/pom.xml`、`web/package.json`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

SQL 由同级独立工程 `platform-sql-exporter` 从客户实际 Maven 装配提取。部署方按清单执行 SQL 并记录实际版本。后端与前端可独立构建和运行。

在 L3 根目录执行以下命令，生成 DBA 可审核的 SQL、执行顺序、来源清单及 SHA-256。已有交付目录须另选新批次名。

```sh
../platform-sql-exporter/export-sql.sh sql/export.properties
```

结果位于本工程的 `target/delivery/time-01/`。新库先[核对部署时区](docs/getting-started.md#部署时间约定)，按清单执行 7 份能力 SQL，经 Java 向导或原生入口开户，核对目标实例、数据库和获批首账户。由同一部署主体在专用连接执行 [TIME-01 零参数 V001](sql/time-01/V001__init_system_permissions.sql)，复核后执行 [V002、TIME-01 零参数 V003、V004 和注释 V005](docs/t04-deployment.md#r02-存量升级与新装收尾)，补充运行授权并撤回专用权限。已执行的版本保留原件与记录，禁止重跑或更换数据时间解释。详见[首次授权及增量部署说明](docs/t04-deployment.md)。[独立工具使用说明](../platform-sql-exporter/README.md) · [参考应用启动条件](docs/getting-started.md#4-核对参考应用的数据库就绪条件)

## 项目评审包

在 macOS 双击根目录的 [zip_pakage.command](zip_pakage.command)，或在项目根运行 `./zip_pakage.command`，即可在项目父目录生成 `platform-reference-app-clean.zip`。脚本需要 Bash 和 Python 3.8+。加 `--full` 生成包含 `docs/` 下 ZIP 附件的完整包；两种模式均排除 Git、开发缓存、构建产物、运行日志和本地环境文件。使用 `--output-dir "../评审包"` 可指定源外目录。校验成功后会替换该目录下同名的旧包。
