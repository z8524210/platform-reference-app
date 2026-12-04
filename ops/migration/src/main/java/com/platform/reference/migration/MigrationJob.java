package com.platform.reference.migration;

import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.MigrationInfo;

/** 独立部署作业，每次只处理明确选择的所有者。调用方先审核目标库、对象、备份和迁移窗口。 */
public final class MigrationJob {
    /** User V1 的物理表名用于元数据冲突检查，不访问账户业务数据。 */
    private static final Set<String> USER_TABLES = Set.of("user_account", "user_credential", "user_bootstrap");

    /** MySQL 库内同类外键和 CHECK 约束名称唯一，其他表占用时应在写历史之前停止。 */
    private static final Set<String> USER_CONSTRAINTS = Set.of(
            "fk_user_credential_account", "fk_user_bootstrap_first_user", "ck_user_account_username",
            "ck_user_account_status", "ck_user_account_version", "ck_user_account_audit",
            "ck_user_credential_hash", "ck_user_credential_audit", "ck_user_bootstrap_singleton",
            "ck_user_bootstrap_closure");

    /** 仅供命令行启动。 */
    private MigrationJob() {}

    /** 固定部署清单中的所有者、SQL 资源位置与专属历史。 */
    private enum Owner {
        /** 随平台制品发布的 User 迁移。 */
        USER("db/platform/user", "flyway_user_history"),
        /** 客户自有迁移。T02 的正式制品尚无业务 SQL。 */
        REFERENCE("db/reference", "flyway_reference_history");

        final String location;
        final String history;

        /** 绑定静态资源目录与历史表，禁止从命令行传入任意路径。 */
        Owner(String location, String history) {
            this.location = location;
            this.history = history;
        }
    }

    /** 执行 migrate、validate 或经批准的 baseline-0 并迁移。失败返回非零，日志不展开 JDBC 原始异常。 */
    public static void main(String[] args) {
        try {
            execute(args);
        } catch (Rejected e) {
            System.err.println(e.getMessage());
            System.exit(1);
        } catch (SQLException | RuntimeException e) {
            System.err.println("迁移失败（" + e.getClass().getSimpleName() + "），请核查迁移历史、结构及部署凭据。");
            System.exit(1);
        }
    }

    /** 约束目标库和版本，保持 MySQL 会话级部署锁直到前置检查、历史写入及最终校验结束。 */
    private static void execute(String[] args) throws SQLException {
        require(args.length == 2 || args.length == 3, "用法：user|reference migrate|validate|baseline-0 [审批编号]");
        Owner owner = switch (args[0]) {
            case "user" -> Owner.USER;
            case "reference" -> Owner.REFERENCE;
            default -> throw new Rejected("未知的迁移所有者");
        };
        boolean baseline = "baseline-0".equals(args[1]);
        require(baseline ? args.length == 3 && args[2].matches("[a-zA-Z0-9_-]{1,50}") :
                args.length == 2 && List.of("migrate", "validate").contains(args[1]), "缺少有效的动作或审批编号");
        String schema = setting("MIGRATION_SCHEMA");
        String url = setting("MIGRATION_URL");
        String username = setting("MIGRATION_USERNAME");
        String password = setting("MIGRATION_PASSWORD");
        try (Connection connection = DriverManager.getConnection(url, username, password)) {
            require(schema.equals(connection.getCatalog()), "实际连接的数据库与审核目标不一致");
            require(connection.getMetaData().getDatabaseProductVersion().startsWith("8.4."), "需要 MySQL 8.4");
            try (var sql = connection.createStatement();
                 var lock = sql.executeQuery("SELECT GET_LOCK(CONCAT('ref.', LEFT(SHA2(DATABASE(), 256), 60)), 10)")) {
                require(lock.next() && lock.getInt(1) == 1, "未取得目标库的部署锁");
            }

            // User 还需与平台的独立 User 作业共享既有锁；连接关闭时两把会话锁一起释放。
            if (owner == Owner.USER) {
                try (var sql = connection.createStatement();
                     var lock = sql.executeQuery("SELECT GET_LOCK(CONCAT('platform.user.', LEFT(SHA2(DATABASE(), 256), 40)), 10)")) {
                    require(lock.next() && lock.getInt(1) == 1, "未取得 User 部署锁");
                }
            }
            var config = Flyway.configure().dataSource(url, username, password)
                    .defaultSchema(schema).locations("classpath:" + owner.location).table(owner.history)
                    .createSchemas(false).baselineOnMigrate(false).cleanDisabled(true).validateOnMigrate(true)
                    .ignoreMigrationPatterns(new String[0]).validateMigrationNaming(true).loggers(new String[0]);
            if (baseline) {
                config.baselineVersion("0").baselineDescription("Approved " + args[2]);
            }
            Flyway flyway = config.load();
            Map<String, String> objects = objects(connection);
            boolean history = objects.containsKey(owner.history);
            require(!history || "BASE TABLE".equals(objects.get(owner.history)), "历史表名称与既有对象冲突");
            if (owner == Owner.USER) {
                checkUserObjects(connection, objects, history);
            }
            MigrationInfo[] migrations = flyway.info().all();
            var scripts = Arrays.stream(migrations).filter(migration -> migration.getResolvedChecksum() != null)
                    .map(MigrationInfo::getScript).sorted().toList();
            if (owner == Owner.USER) {
                require(scripts.equals(List.of("V1__create_user_accounts.sql", "V2__document_user_schema.sql")),
                        "User 制品的版本化 SQL 与本次批准的清单不一致");
            }
            if (owner == Owner.REFERENCE && scripts.isEmpty()) {
                require(!history && !baseline, "无 L3 迁移资源，拒绝接管已有历史或写入基线");
                System.out.println("reference：当前制品无业务迁移，未创建历史");
                return;
            }
            if (baseline) {
                require(!history && !objects.isEmpty(), "显式 baseline 0 仅适用于有其他对象且无本能力历史的共库");
                flyway.baseline();
            }
            int count = 0;
            if (!"validate".equals(args[1])) {
                require(baseline || history || objects.isEmpty(), "共库首次安装需要审核后显式执行 baseline-0");
                count = flyway.migrate().migrationsExecuted;
            }
            flyway.validate();
            System.out.println(args[0] + "：校验通过，执行脚本数=" + count);
        }
    }

    /** 握有经核实的库级读取权限后，枚举目标库表与视图并保护所有者保留名称。 */
    private static Map<String, String> objects(Connection connection) throws SQLException {
        // 权限不足会静默隐藏对象。partial_revokes 打开时库名按字面解释，关闭时须检查明确转义的授权名。
        String schema = connection.getCatalog();
        String escaped = schema.replace("\\", "\\\\").replace("_", "\\_").replace("%", "\\%");
        try (var sql = connection.prepareStatement("""
                SELECT 1 FROM information_schema.schema_privileges
                 WHERE privilege_type='SELECT'
                   AND CAST(table_schema AS BINARY) = CAST(IF(@@GLOBAL.partial_revokes, ?, ?) AS BINARY)
                   AND grantee=CONCAT(QUOTE(LEFT(CURRENT_USER(), CHAR_LENGTH(CURRENT_USER())
                         - CHAR_LENGTH(SUBSTRING_INDEX(CURRENT_USER(), '@', -1)) - 1)),
                       '@', QUOTE(SUBSTRING_INDEX(CURRENT_USER(), '@', -1)))
                """)) {
            sql.setString(1, schema);
            sql.setString(2, escaped);
            try (var rows = sql.executeQuery()) {
                require(rows.next(), "迁移账号需要目标库的直接 SELECT 授权以核实对象所有权");
            }
        }
        Map<String, String> objects = new HashMap<>();
        try (var sql = connection.createStatement();
             var rows = sql.executeQuery("SELECT table_name, table_type FROM information_schema.tables WHERE table_schema=DATABASE()")) {
            while (rows.next()) {
                String name = rows.getString(1);
                String lower = name.toLowerCase(Locale.ROOT);
                require(objects.putIfAbsent(lower, rows.getString(2)) == null, "名称仅大小写不同的既有对象须人工核查");
                if (USER_TABLES.contains(lower) || lower.equals(Owner.USER.history) || lower.equals(Owner.REFERENCE.history)) {
                    require(name.equals(lower), "保留对象名称大小写冲突");
                }
            }
        }
        return objects;
    }

    /** 无历史的同名对象拒绝接管。已迁移 V1 须仍拥有三张表；失败、残留和异主约束均在新 DDL 前拒绝。 */
    private static void checkUserObjects(Connection connection, Map<String, String> objects, boolean history)
            throws SQLException {
        boolean applied = false;
        boolean documented = false;
        if (history) {
            try (var sql = connection.createStatement();
                 var rows = sql.executeQuery("SELECT version, type, success FROM flyway_user_history")) {
                boolean recorded = false;
                while (rows.next()) {
                    recorded = true;
                    require(rows.getBoolean("success"), "存在失败的 User 历史，须审核恢复");
                    String version = rows.getString("version");
                    if ("BASELINE".equals(rows.getString("type"))) {
                        require("0".equals(version), "只支持已审核的零版本共库基线");
                    } else if ("SQL".equals(rows.getString("type")) && "1".equals(version)) {
                        applied = true;
                    } else if ("SQL".equals(rows.getString("type")) && "2".equals(version)) {
                        documented = true;
                    }
                }
                require(recorded, "已有空历史，须审核其来源及恢复方案");
                require(applied == documented, "User 版本链不完整，V1 存量升级须经专项结构及数据核验");
            }
        }
        for (String table : USER_TABLES) {
            require(applied ? "BASE TABLE".equals(objects.get(table)) : !objects.containsKey(table),
                    "User 表存在命名冲突、缺失或与成功 V1 历史不符");
        }
        try (var sql = connection.createStatement();
             var rows = sql.executeQuery("""
                     SELECT table_name, constraint_name FROM information_schema.table_constraints
                      WHERE constraint_schema=DATABASE() AND constraint_type IN ('CHECK','FOREIGN KEY')
                     """)) {
            while (rows.next()) {
                if (!USER_TABLES.contains(rows.getString(1)) &&
                        USER_CONSTRAINTS.contains(rows.getString(2).toLowerCase(Locale.ROOT))) {
                    throw new Rejected("User 约束名称已由其他表使用，须核实所有权");
                }
            }
        }
    }

    /** 读取必须由部署方提供的非空设置；缺失时只报告变量名。 */
    private static String setting(String key) {
        String value = System.getenv(key);
        require(value != null && !value.isBlank(), "缺少环境变量 " + key);
        return value;
    }

    /** 限定可直接输出的错误来源，避免驱动或 Flyway 异常暴露连接上下文。 */
    private static final class Rejected extends RuntimeException {
        /** 保存由部署作业提供的固定诊断。 */
        private Rejected(String message) {
            super(message);
        }
    }

    /** 拒绝未通过的部署前置条件，调用方只传入可公开的固定原因。 */
    private static void require(boolean condition, String message) {
        if (!condition) {
            throw new Rejected(message);
        }
    }
}
