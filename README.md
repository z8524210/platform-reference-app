# platform-reference-app

这是面向单企业的商品与库存台账参考应用。建设目标是让一个独立客户工程用实际 Maven 制品接入平台，走通从浏览器登录、按仓库调整库存到查询凭证和审计历史的业务流程，再从中提炼可重复使用的客户模板。

**当前入口是账户登录与受保护的工程概览。** User 验证凭据，Auth 签发令牌并在线核验会话，Security 将可信身份交给应用。首次启动参考应用前，先按交付清单部署版本化 SQL、核对 User 和 Auth 的业务对象及数据，再配置 RSA 部署密钥并通过非 Web 作业创建首个账户。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

后端和前端入口为 `server/pom.xml`、`web/package.json`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

SQL 由同级独立工程 `platform-sql-exporter` 从客户实际 Maven 装配提取。部署方按清单执行 SQL 并记录实际版本。后端与前端可独立构建和运行。

在 L3 根目录执行以下命令，生成 DBA 可审核的 SQL、执行顺序、来源清单及 SHA-256。已有交付目录须另选新批次名。

```sh
(cd ../platform-sql-exporter && ./export-sql.sh configs/reference-app.properties)
```

结果位于工具工程的 `target/delivery/reference-app/`。在确认的新库中顺序执行四份 SQL 后，使用分权账号完成首次开户和启动。[独立工具使用说明](../platform-sql-exporter/README.md) · [参考应用启动条件](docs/getting-started.md#4-核对参考应用的数据库就绪条件)

## 项目评审包

在 macOS 双击根目录的 [zip_pakage.command](zip_pakage.command)，或在项目根运行 `./zip_pakage.command`，即可在项目父目录生成 `platform-reference-app-clean.zip`。脚本需要 Bash 和 Python 3.8+。加 `--full` 生成包含 `docs/` 下 ZIP 附件的完整包；两种模式均排除 Git、开发缓存、构建产物、运行日志和本地环境文件。使用 `--output-dir "../评审包"` 可指定源外目录。校验成功后会替换该目录下同名的旧包。
