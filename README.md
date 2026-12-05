# platform-reference-app

这是面向单企业的商品与库存台账参考应用。建设目标是让一个独立客户工程用实际 Maven 制品接入平台，走通从浏览器登录、按仓库调整库存到查询凭证和审计历史的业务流程，再从中提炼可重复使用的客户模板。

**当前入口是账户登录与受保护的工程概览。** User 验证凭据，Auth 签发令牌并在线核验会话，Security 将可信身份交给应用。首次启动参考应用前，先核对 User、Auth 业务对象和迁移历史，再配置 RSA 部署密钥并通过非 Web 作业创建首个账户。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

后端和前端入口为 `server/pom.xml`、`web/package.json`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

从 L3 根目录执行以下命令，即可生成 DBA 可审核的原始 SQL、执行顺序、Maven 来源清单和 SHA-256 校验文件。

```sh
cd ops/migration
./export-sql.sh
```

默认交付目录为 `ops/migration/target/delivery/sql/`。其他客户应用可通过 `-f` 传入配置文件。研发使用、校验及增量交付见 [SQL 导出指南](ops/migration/README.md)。手工执行 SQL 后准备启动参考应用，请先核对 [User/Auth 历史要求](docs/getting-started.md#4-核对参考应用的数据库就绪条件)。

## 项目评审包

在 macOS 双击根目录的 [zip_pakage.command](zip_pakage.command)，或在项目根运行 `./zip_pakage.command`，即可在项目父目录生成 `platform-reference-app-clean.zip`。脚本需要 Bash 和 Python 3.8+。加 `--full` 生成包含 `docs/` 下 ZIP 附件的完整包；两种模式均排除 Git、开发缓存、构建产物、运行日志和本地环境文件。使用 `--output-dir "../评审包"` 可指定源外目录。校验成功后会替换该目录下同名的旧包。
