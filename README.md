# platform-reference-app

这是面向单企业的商品与库存台账参考应用。建设目标是让一个独立客户工程用实际 Maven 制品接入平台，走通从浏览器登录、按仓库调整库存到查询凭证和审计历史的业务流程，再从中提炼可重复使用的客户模板。

**当前可运行到工程概览。** 浏览器通过 Vite 同源代理访问 Spring Boot 状态接口，可以查看真实响应、请求标识并在故障后重试。T02 只装配 Web、MyBatis 和 MySQL，开发库可以为空。正式迁移包的清单为空；另有 User 专项包及 User、Auth、客户模块组合验收包。开发服务默认监听本机，真实身份认证与库存业务留在后续授权任务。

| 阅读目的 | 入口 |
| --- | --- |
| 本地准备数据库、安装平台制品、启动与断点调试 | [本地接入指南](docs/getting-started.md) |
| 理解首版范围、能力组合及安全与数据边界 | [架构设计与决策](docs/architecture.md) |
| 开始或复核一次研发任务 | [研发规范](AGENTS.md) |
| 查找任务依赖、最小成果与退出条件 | [研发路线](docs/roadmap.md) |
| 确认平台基线、当前授权与签核 | [任务状态](docs/status.md) |

工程入口为 `server/pom.xml`、`web/package.json` 和 `ops/migration/pom.xml`。前端默认地址为 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)。

## 数据库交付

在 L3 根目录运行 `ops/migration/build-delivery.sh`，将生成目录 `ops/migration/target/delivery/migration/` 整体交付。部署方进入该目录，运行 `./migrate.sh` 执行批准范围的迁移，或用 `./migrate.sh export --output ./customer-sql` 离线提取 SQL。当前 T02 两种操作均无需数据库连接。构建、配置、DBA 手工交付和模块选装审核见[本地接入指南](docs/getting-started.md)。

## 项目评审包

在 macOS 双击根目录的 [zip_pakage.command](zip_pakage.command)，或在项目根运行 `./zip_pakage.command`，即可在项目父目录生成 `platform-reference-app-clean.zip`。脚本需要 Bash 和 Python 3.8+。加 `--full` 生成包含 `docs/` 下 ZIP 附件的完整包；两种模式均排除 Git、开发缓存、构建产物、运行日志和本地环境文件。使用 `--output-dir "../评审包"` 可指定源外目录。校验成功后会替换该目录下同名的旧包。
