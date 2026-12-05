package com.platform.reference.migration;

import java.nio.file.Path;
import java.sql.Connection;
import java.sql.DriverManager;
import java.sql.SQLException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

import org.flywaydb.core.Flyway;
import org.flywaydb.core.api.MigrationInfo;
import org.flywaydb.core.api.MigrationState;
import org.flywaydb.core.api.MigrationVersion;

import com.platform.reference.migration.MigrationPlan.Module;

/** 客户部署入口。先核对制品清单，再按动作进入离线导出或持锁的数据库作业。 */
public final class MigrationJob {
    private MigrationJob() {}

    /** 只公开作业生成的诊断。底层驱动、文件系统及 Flyway 原始异常可能包含敏感上下文。 */
    public static void main(String[] args) {
        try {
            run(args);
        } catch (Rejected e) {
            System.err.println(e.getMessage());
            System.exit(1);
        } catch (Exception e) {
            System.err.println("操作失败（" + e.getClass().getSimpleName() + "），请核对交付物、连接配置或目录权限。");
            System.exit(1);
        }
    }

    /** 限定调用者可以选择的操作，模块和来源只从制品清单取得。 */
    private static void run(String[] args) throws Exception {
        MigrationPlan plan;
        try {
            plan = MigrationPlan.load();
        } catch (IllegalArgumentException e) {
            throw new Rejected(e.getMessage());
        }
        System.out.println("应用版本=" + plan.appVersion() + "，迁移清单=" + names(plan.modules()));
        if (args.length > 0 && args[0].equals("export")) {
            require(args.length == 1 || args.length == 3 && args[1].equals("--output") && !args[2].isBlank(),
                    "用法：export [--output 新目录]");
            try {
                SqlExport.write(plan, Path.of(args.length == 1 ? "sql-export" : args[2]));
            } catch (IllegalArgumentException e) {
                throw new Rejected(e.getMessage());
            }
            return;
        }
        List<Module> selected = plan.modules();
        String action = args.length == 0 ? "migrate" : args[0];
        String approval = null;
        if (args.length == 2 && action.equals("baseline-0")) {
            require(selected.size() > 1 && args[1].matches("[a-zA-Z0-9_-]{1,50}"),
                    "整批初始化需要多模块清单和有效审批编号");
            approval = args[1];
        } else if (args.length >= 2) {
            selected = selected.stream().filter(module -> module.name().equals(args[0])).toList();
            require(selected.size() == 1, "指定模块未列入此制品的应用迁移清单");
            action = args[1];
            if (args.length == 3 && action.equals("baseline-0") && args[2].matches("[a-zA-Z0-9_-]{1,50}")) {
                approval = args[2];
            } else {
                require(args.length == 2, "缺少有效的动作或审批编号");
            }
        }
        require(Set.of("migrate", "validate", "info").contains(action) || approval != null,
                "用法：migrate | validate | info | export [--output 新目录] | 模块 baseline-0 审批编号");
        if (selected.isEmpty()) {
            System.out.println("当前应用无需数据库迁移，未连接数据库。");
            return;
        }
        DatabaseSettings settings = DatabaseSettings.read();
        try (Connection connection = DriverManager.getConnection(settings.url, settings.username, settings.password)) {
            try (var sql = connection.createStatement();
                 var rows = sql.executeQuery("SELECT DATABASE(), SUBSTRING_INDEX(CURRENT_USER(), '@', 1)")) {
                require(rows.next() && settings.schema.equals(rows.getString(1))
                        && settings.schema.equals(connection.getCatalog()), "实际连接的数据库与审核目标不一致");
                require(!"root".equalsIgnoreCase(rows.getString(2)), "请使用专用迁移账号");
            }
            require(connection.getMetaData().getDatabaseProductName().equals("MySQL") &&
                    connection.getMetaData().getDatabaseProductVersion().startsWith("8.4."), "需要 MySQL 8.4");
            System.out.println("目标数据库=" + settings.schema);
            lock(connection, "ref.", 60, 10, "目标库");
            Set<String> needed = dependencies(selected, plan.modules());
            for (Module module : plan.modules().stream().filter(m -> needed.contains(m.name()))
                    .sorted(Comparator.comparing(Module::lockPrefix)).toList()) {
                lock(connection, module.lockPrefix(), 40, module.lockWait(), module.name());
            }
            executeBatch(connection, settings, plan.modules(), selected, needed, action, approval);
        }
    }

    /** 清单已验证前置模块排在依赖方之前，逆序展开单模块操作也必须核验的传递依赖。 */
    private static Set<String> dependencies(List<Module> selected, List<Module> ordered) {
        Set<String> result = new HashSet<>(names(selected));
        for (int i = ordered.size() - 1; i >= 0; i--) {
            Module module = ordered.get(i);
            if (result.contains(module.name())) {
                result.addAll(module.requires());
            }
        }
        return result;
    }

    /** 使用同一会话先锁库再按锁前缀的全序锁定模块及传递依赖；正常结束、异常或进程断开均由 MySQL 释放会话锁。 */
    private static void lock(Connection connection, String prefix, int hashLength, int timeout, String subject)
            throws SQLException {
        try (var sql = connection.prepareStatement("SELECT GET_LOCK(CONCAT(?, LEFT(SHA2(DATABASE(), 256), ?)), ?)")) {
            sql.setString(1, prefix);
            sql.setInt(2, hashLength);
            sql.setInt(3, timeout);
            try (var rows = sql.executeQuery()) {
                require(rows.next() && rows.getInt(1) == 1, "未取得" + subject + "部署锁");
            }
        }
    }

    /** 所有可提前判定的错误均在数据库写入前检查；后续 SQL 故障保留已提交模块及失败现场。 */
    private static void executeBatch(Connection connection, DatabaseSettings settings, List<Module> plan,
            List<Module> selected, Set<String> needed, String action, String approval) throws SQLException {
        boolean write = action.equals("migrate") || approval != null;
        Set<String> reserved = new HashSet<>();
        for (Module module : plan) {
            reserved.add(module.history());
            module.objects().forEach(object -> reserved.add(object.table()));
        }
        Map<String, String> objects = SchemaChecks.objects(connection, reserved);
        Map<Module, Flyway> jobs = new LinkedHashMap<>();
        List<String> completed = new ArrayList<>();
        String current = "";
        boolean executing = false;
        // 整批审批限于全新库。首模块正常安装，后续模块在已记录的审批下建立各自的共库零基线。
        boolean bootstrapBatch = approval != null && selected.size() > 1;
        require(!bootstrapBatch || objects.isEmpty(), "整批零基线审批仅适用于全新空库");
        try {
            for (Module module : plan) {
                if (!needed.contains(module.name())) {
                    continue;
                }
                current = module.name();
                boolean active = selected.contains(module);
                Flyway flyway = configure(module, settings, active ? approval : null);
                boolean hasHistory = objects.containsKey(module.history());
                require(!hasHistory || "BASE TABLE".equals(objects.get(module.history())), "历史表名称与既有对象冲突");
                var installed = SchemaChecks.installed(connection, module, hasHistory);
                boolean pending = inspect(flyway, module, hasHistory, action.equals("info"));
                SchemaChecks.verify(connection, module, installed, objects);
                if (!active) {
                    require(hasHistory && !pending, "前置能力尚未完成迁移");
                    continue;
                }
                if (write) {
                    if (approval != null) {
                        require(bootstrapBatch || !hasHistory && !objects.isEmpty(), "显式 baseline 0 仅适用于有其他对象且无本能力历史的共库");
                    } else if (!hasHistory) {
                        require(objects.isEmpty(), "共库首次安装需要审核后显式执行 baseline-0");
                        require(jobs.isEmpty(), "多个新模块独立建历史需要审核：全新库可显式执行 baseline-0 审批编号");
                    }
                } else if (action.equals("validate")) {
                    require(!pending, "存在待执行版本，尚未完成迁移");
                }
                jobs.put(module, flyway);
            }
            executing = true;
            for (var entry : jobs.entrySet()) {
                current = entry.getKey().name();
                Flyway flyway = entry.getValue();
                int count = 0;
                if (write) {
                    if (approval != null && (!bootstrapBatch || !completed.isEmpty())) {
                        flyway.baseline();
                    }
                    count = flyway.migrate().migrationsExecuted;
                    require(flyway.info().pending().length == 0, "迁移后仍有待执行版本");
                    flyway.validate();
                    Module module = entry.getKey();
                    var installed = SchemaChecks.installed(connection, module, true);
                    SchemaChecks.verify(connection, module, installed, SchemaChecks.objects(connection, reserved));
                }
                System.out.println(current + "：校验通过，执行脚本数=" + count);
                completed.add(current);
            }
        } catch (RuntimeException | SQLException e) {
            List<String> unstarted = new ArrayList<>(names(selected));
            unstarted.removeAll(completed);
            if (executing) {
                unstarted.remove(current);
            }
            System.err.println((executing ? "执行" : "预检") + "失败模块=" + current + "，已完成=" + completed
                    + "，未执行=" + unstarted);
            if (executing && write) {
                System.err.println("请核对失败模块的实际对象、数据与历史，部分 MySQL DDL 可能已提交。");
            }
            throw e;
        }
    }

    /** SQL 的位置与历史表均来自构建时的可信清单。只忽略待执行脚本，失败、缺失和校验和变化都须验证。 */
    private static Flyway configure(Module module, DatabaseSettings settings, String approval) {
        var config = Flyway.configure().dataSource(settings.url, settings.username, settings.password)
                .defaultSchema(settings.schema).locations("classpath:" + module.location()).table(module.history())
                .createSchemas(false).baselineOnMigrate(false).cleanDisabled(true).validateOnMigrate(true)
                .ignoreMigrationPatterns("*:pending").validateMigrationNaming(true).skipDefaultCallbacks(true)
                .loggers(new String[0]);
        if (approval != null) {
            config.baselineVersion("0").baselineDescription("Approved " + approval);
        }
        return config.load();
    }

    /** 对比 Flyway 原生解析结果和同一制品导出清单，只允许连续成功历史、已审核的 0 基线和尾部待迁移版本。 */
    private static boolean inspect(Flyway flyway, Module module, boolean hasHistory, boolean showInfo) {
        MigrationInfo[] entries = flyway.info().all();
        var resolved = Arrays.stream(entries).filter(i -> i.getResolvedChecksum() != null)
                .map(MigrationInfo::getScript).toList();
        require(resolved.equals(module.scripts().stream().map(MigrationPlan.Script::filename).toList()),
                "Flyway 解析的脚本与交付清单不一致");
        List<String> applied = new ArrayList<>();
        List<String> pending = new ArrayList<>();
        boolean baseline = false;
        for (MigrationInfo item : entries) {
            String version = item.getVersion().getVersion();
            MigrationState state = item.getState();
            if (state == MigrationState.BASELINE) {
                require(!baseline && applied.isEmpty() && pending.isEmpty() && version.equals("0"), "历史基线须为已审核的零版本");
                baseline = true;
            } else if (state == MigrationState.SUCCESS && pending.isEmpty()) {
                applied.add(version);
            } else if (state == MigrationState.PENDING) {
                pending.add(version);
            } else {
                throw new Rejected("迁移历史异常：" + state);
            }
        }
        require(!hasHistory || baseline || !applied.isEmpty(), "已有空历史，须审核其来源及恢复方案");
        String latest = applied.isEmpty() ? "0" : applied.get(applied.size() - 1);
        if (showInfo) {
            System.out.println("模块=" + module.name() + "，历史表=" + module.history() + "，当前版本=" + latest
                    + "，已执行=" + applied + "，待执行=" + pending);
        }
        require(pending.isEmpty() || applied.isEmpty() || module.upgradeFrom().contains(MigrationVersion.fromVersion(latest)),
                "存量升级来源未列入本次审核范围");
        var validation = flyway.validateWithResult();
        require(validation.validationSuccessful, "Flyway 迁移历史或校验和验证失败");
        return !pending.isEmpty();
    }

    /** 报告中仅展示来自清单的模块标识。 */
    private static List<String> names(List<Module> modules) {
        return modules.stream().map(Module::name).toList();
    }

    /** 可安全展示的部署诊断。 */
    static final class Rejected extends RuntimeException {
        Rejected(String message) {
            super(message);
        }
    }

    /** 调用者传入受控诊断文本，避免异常中带出 JDBC 或凭据内容。 */
    static void require(boolean condition, String message) {
        if (!condition) {
            throw new Rejected(message);
        }
    }
}
