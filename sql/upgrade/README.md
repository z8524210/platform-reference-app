# T05 研发库升级到 WP01

适用于已完成首次开户和授权的 MySQL 8.4 标准 T05 单范围库。[全新安装](../../docs/t04-deployment.md)跳过本目录。

1. **停旧版**，暂停其他写入。
2. **备份原库**，用数据库客户端导出一次结构和数据，保存到工程外。
3. **选中原库**，用 MySQL 管理账号在新连接中完整执行一次 [WP01__upgrade_warehouse_scope.sql](WP01__upgrade_warehouse_scope.sql)。开启遇错停止。无报错且最后显示 **`WP01_CHECKED`** 即成功。
4. **启动新版**，沿用原数据库运行账号、配置和密钥。IDEA 以 `local` 运行 `ReferenceApplication`，在项目根目录另开终端执行 `cd web && corepack pnpm dev`。使用 JAR 时，在原配置目录执行 `java -jar "$APP_JAR" --spring.profiles.active=local`，`APP_JAR` 指向新版服务包。

第 2、3 步也可在 `platform-reference-app` 根目录直接用命令完成。以下示例使用本机默认端口，填入原库名，按提示输入管理密码。备份失败会停止。

```bash
DB='改成原库名'
umask 077
BACKUP=$(mktemp "$HOME/t05.sql.XXXXXXXX") &&
mysqldump -h 127.0.0.1 -u root -p --single-transaction --no-tablespaces --set-gtid-purged=OFF --hex-blob "$DB" > "$BACKUP" &&
test -s "$BACKUP" && echo "备份已保存到 $BACKUP" &&
mysql -h 127.0.0.1 -u root -p --batch --skip-force --skip-reconnect "$DB" < sql/upgrade/WP01__upgrade_warehouse_scope.sql
```

<a id="2-存量授权核对清单"></a>

## 如何看结果

脚本检查旧结构、首户和数据，拒绝重复升级。原范围同时复制到查看和维护，保留指定仓库，已有版本加一，未配置的用户保持未配置。结果只列出受影响的用户，无需逐人确认。

- `latent_write=1` 表示保留了维护范围，当前没有有效维护资格。今后恢复账号或授予动作时留意该范围。
- `lost_create=1` 表示原建档人缺少新版要求的查询动作。脚本不会自动补权。需要明细时可选用[核对 SQL](WP01__review_warehouse_access.sql)。

管理账号需要能读取授权、修改表和转换列权限。脚本将原运行账号的 `UPDATE(mode)` 等价换为 `UPDATE(read_mode,write_mode)`，其余权限不变。没有原列授权时不新增授权。遇到 `WP01_mode_grant` 会在改表前停止，请用 `SHOW GRANTS` 核对原账号和 Host，勿授整表 UPDATE。

**执行报错或中断时保持停写。** `WP01_not_T05_columns` 常见于选错库或已经升级。`WP01_target_or_session` 表示库或会话不适用，若客户端限制全表转换，请改用上面的标准 MySQL 8.4 命令行。若已开始改表，不要直接重跑。MySQL 改表不能整体回滚，必要时将备份恢复到空库并恢复旧版运行权限（含原 `mode` 列授权，库备份不含账号权限）。已有新写入时先保留增量。
