import org.flywaydb.core.Flyway;

/** 在唯一的临时升级库执行正式包中的 Auth V1，供现有部署作业核验 V1 → V2。 */
public final class T03PreviousAuth {
    /** 隔离脚本只向此进程传递临时迁移账号，Flyway 不接受非空库自动基线。 */
    public static void main(String[] args) {
        var url = System.getenv("MIGRATION_URL");
        if (url == null || !url.matches("jdbc:mysql://127\\.0\\.0\\.1:[0-9]+/t03upgrade\\?.*")) {
            throw new IllegalArgumentException("需要本夹具的升级库");
        }
        var installed = Flyway.configure().dataSource(url, System.getenv("MIGRATION_USERNAME"),
                System.getenv("MIGRATION_PASSWORD")).locations("classpath:db/platform/auth")
                .table("flyway_auth_history").createSchemas(false).baselineOnMigrate(false)
                .cleanDisabled(true).target("1").loggers(new String[0]).load().migrate();
        if (installed.migrationsExecuted != 1) throw new IllegalStateException("未建立已审核的 Auth V1");
    }
}
