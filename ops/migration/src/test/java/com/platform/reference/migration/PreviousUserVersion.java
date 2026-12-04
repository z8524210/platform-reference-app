package com.platform.reference.migration;

import org.flywaydb.core.Flyway;

/** 仅在隔离验收库中从真实 Starter 执行 V1，构造部署作业必须拒绝的未审核升级起点。 */
public final class PreviousUserVersion {
    /** 夹具只由验收脚本在临时数据库中启动。 */
    private PreviousUserVersion() {}

    /** 明确停在 V1，不接管非空库；不把夹具加入部署类路径。 */
    public static void main(String[] args) {
        Flyway.configure().dataSource(System.getenv("MIGRATION_URL"), System.getenv("MIGRATION_USERNAME"),
                        System.getenv("MIGRATION_PASSWORD"))
                .locations("classpath:db/platform/user").table("flyway_user_history")
                .createSchemas(false).cleanDisabled(true).baselineOnMigrate(false)
                .target("1").loggers(new String[0]).load().migrate();
    }
}
