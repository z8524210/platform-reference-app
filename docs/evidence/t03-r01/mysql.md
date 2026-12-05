# 导出 SQL 的 MySQL 8.4 实测

本轮使用 MySQL 8.4.13 官方镜像，镜像 ID 为 `sha256:07e5e8528c51230936f70d9470c51949a96c4d921614fe4231dea8a3527ca75b`。容器以 `--network none --tmpfs /var/lib/mysql:rw,size=768m --skip-networking` 启动，无宿主目录挂载和发布端口。客户端只在本次容器内通过 Unix socket 连接。实测 `@@skip_networking=1`、`utf8mb4 / utf8mb4_0900_ai_ci`。两个测试库均由本轮新建，首次执行前各自的 `SHOW TABLES` 返回空集。

## 参考应用首次安装

输入为默认导出目录 `ops/migration/target/delivery/sql`，应用为 `com.platform.reference:reference-server:0.1.0-SNAPSHOT`。User、Auth 分别来自对应的 `com.platform:capability-*-starter:0.2.0-SNAPSHOT`。本轮 `manifest.txt` 的 SHA-256 为 `d57add14761462a3b22bc5773d8757c38e54acc96d70216cd9d9664176ddd78e`，`checksums.sha256` 的 SHA-256 为 `ecda5fb0ab6aae619c0b89b25f7fb1df50b0884582f44a6121a80f3e5f1cd6d1`。交付目录中执行 `shasum -a 256 -c checksums.sha256`，四项均为 OK，退出 0。

临时测试驱动读取清单的顺序和摘要，逐文件将原始字节传给以下客户端命令。这里的 `container_id` 指本轮新建容器。任何意外非零立即中止后续文件。全程使用普通 mysql 客户端。

```sh
docker exec -i "$container_id" mysql --no-defaults --protocol=socket --batch \
  --skip-column-names --default-character-set=utf8mb4 -uroot r01_manual_fresh < "$sql_file"
```

| 顺序 | 实际输入文件 | mysql 退出码 |
| --- | --- | --- |
| 1 | `01-user/V1__create_user_accounts.sql` | 0 |
| 2 | `01-user/V2__document_user_schema.sql` | 0 |
| 3 | `02-auth/V1__create_auth_tables.sql` | 0 |
| 4 | `02-auth/V2__record_refresh_replay_on_session.sql` | 0 |

通过 `information_schema.tables`、`columns`、`statistics` 和 `table_constraints` 查询当前库，逐项比对以下结果，测试驱动退出 0。

| 实际业务表 | 列数（均有注释） | 索引数（含主键） |
| --- | ---: | ---: |
| auth_audit | 6 | 3 |
| auth_login_attempt | 5 | 2 |
| auth_refresh_token | 6 | 3 |
| auth_session | 10 | 3 |
| user_account | 12 | 2 |
| user_bootstrap | 4 | 2 |
| user_credential | 6 | 1 |

实库共有 13 个 CHECK、3 个外键、7 个主键、3 个唯一约束。`uk_user_account_username` 是 `username` 的全列唯一索引，`active_session` 是虚拟生成列，`replay_detected` 是默认 0 的非空 TINYINT。门闩只有 `id=1`，三个关闭字段均为 NULL。尝试写入 `id=2` 的门闩和没有撤销时间却声明重放的会话，分别由 `ck_user_bootstrap_singleton`、`ck_auth_session_replay` 拒绝。两条负例命令均按预期退出 1，之后门闩与会话行数仍分别为 1、0。

## ERP 客户已有版本升级

独立工程 `org.example.erp:order-entry:1.4.0` 的第一次真实导出包含 User V1/V2、Auth V1/V2 和 demo-business V1/V2。再次导出增加客户自己的 V10。旧包和新包的 `manifest.txt` SHA-256 分别为 `8807350b2d881c08bea375920984d808ffc31048a2dd4016686e1a4b89d61404` 和 `450a353b6a30d80029da9f7be48a6b2735367dae5c2368c6b854dc7ca9821fa0`。对两包分别运行 `shasum -a 256 -c checksums.sha256`，6/6、7/7 文件校验成功，命令均退出 0。对照两批交付，已有六份文件路径和字节一致。

1. 在第二个空库 `r01_customer_upgrade` 按旧包的清单顺序执行全部六份 SQL，每次 mysql 均退出 0。客户 V1 建表并初始化 `id=1`，V2 添加 `label`。
2. 模拟客户自有扩展和存量数据，执行以下 SQL，退出 0。核对两行值，按当前库、表名和索引名查询 `information_schema.statistics`，目标索引记录数为 0。

   ```sql
   ALTER TABLE demo_business_item ADD delivery_note VARCHAR(40);
   INSERT INTO demo_business_item(id,label,delivery_note) VALUES(27,'existing','retained');
   ```

3. 在新包中选择 `03-demo-business/V10__index_item_label.sql`，以同一 mysql 客户端仅向该库执行此文件，退出 0。SHA-256 为 `197f684459a9b8514b4306443bfaba5530b228ba6d77d0f9fc58ca2942dc9910`。
4. 再次核对索引的 `index_name, seq_in_index, column_name`，实际为 `idx_demo_business_label, 1, label`。执行 `SELECT id,label,delivery_note FROM demo_business_item ORDER BY id`，升级前后均为下表内容。数据库共有 8 张业务表，增量场景驱动退出 0。

| id | label | delivery_note |
| ---: | --- | --- |
| 1 | NULL | NULL |
| 27 | existing | retained |

此结果只覆盖本例的索引变更与客户扩展。实际客户仍须自行核对备份、结构、数据与历史交付版本。

## 手工建表后的启动边界

在上述已成功完成四份 SQL 的同一个库分别执行 `SELECT COUNT(*) FROM flyway_user_history` 和 `SELECT COUNT(*) FROM flyway_auth_history`，两次 mysql 均返回 ERROR 1146、退出 1。平台基线 `d3a61738f9dc8cc4686189b366ac219453295a73` 的实际启动路径如下。

- User 在创建 `UserStore` 时调用 `UserSchemaValidator.verify`，要求恰有一个符合条件的 V1 成功记录（指定 SQL 及非空 checksum，或 V1 BASELINE），同时核验零失败历史、门闩、用户名唯一键和可读列。
- Auth 在创建 `AuthStore` 时调用 `checkSchema`，查询指定名称的 V1、V2 成功 SQL 记录与非空 checksum，命中数须为 2，并探测四张表的必要列。单个 BASELINE 无法满足该检查。

手工安装通过业务对象验收；仅有这些对象的参考应用新库无法满足现行开户或 Web 启动前提。本轮未启动服务。需要完整运行时，应在新空库执行 DDL 前选择能产生真实历史的受控部署流程。已有库须核对真实历史、实际结构和交付版本。已手工建表且缺历史时保留现场，由 DBA 和模块所有者决定接管方案；不写入模拟历史，不关闭 Starter 检查。操作说明见[快速启动指南](../../getting-started.md)。

本轮两个代表性实库场景均通过。按本轮完整容器 ID 执行 `docker stop`，退出 0；随后 `docker ps -aq --filter id="$container_id"` 无输出，退出 0。容器已随 `--rm` 自动回收。
