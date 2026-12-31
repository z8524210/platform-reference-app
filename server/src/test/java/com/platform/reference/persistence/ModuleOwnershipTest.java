package com.platform.reference.persistence;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

import org.junit.jupiter.api.Test;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;

import static org.assertj.core.api.Assertions.assertThat;

/** 从实际 Starter 的完整 SQL 识别受保护的表。检查应用运行源码，不将经批准的部署脚本当作业务代码。 */
class ModuleOwnershipTest {
    private static final Pattern INTERNAL = Pattern.compile("com\\.platform\\.capability\\.\\w+\\.internal\\b");
    private static final Pattern TABLE = Pattern.compile("\\bcreate\\s+table\\s+(?:if\\s+not\\s+exists\\s+)?(\\w+)");
    private static final Pattern WRITE = Pattern.compile(
            "\\b(?:(?:insert|replace)(?:\\s+ignore)?(?:\\s+into)?|update(?:\\s+ignore)?"
            + "|delete(?:\\s+\\w+)?\\s+from|(?:alter|drop|truncate)\\s+table|references)\\s+"
            + "(?:\\w+\\.)?(\\w+)|@tablename\\(\\s*(?:value\\s*=\\s*)?\"(\\w+)\"");

    /** 核固定名称的 JDBC、MyBatis 和实体映射。不把此检查当成动态 SQL 或资源授权的证明。 */
    @Test
    void applicationOwnsItsQueriesButCannotWriteModuleTables() throws IOException {
        var protectedTables = new HashSet<String>();
        var resolver = new PathMatchingResourcePatternResolver();
        for (var script : resolver.getResources("classpath*:db/platform/*/*_latest_V*.sql")) {
            var names = TABLE.matcher(normalized(script.getContentAsString(StandardCharsets.UTF_8)));
            var owned = names.results().map(match -> match.group(1)).toList();
            assertThat(owned).as(script.getFilename()).isNotEmpty();
            protectedTables.addAll(owned);
        }
        assertThat(protectedTables).contains("user_account", "permission_role", "auth_session",
                "organization_unit", "audit_event");
        try (var paths = Files.walk(Path.of("src/main"))) {
            for (var path : paths.filter(p -> p.toString().matches(".*\\.(java|xml|sql)")).toList()) {
                String source = Files.readString(path);
                assertThat(INTERNAL.matcher(source).find()).as(path.toString()).isFalse();
                assertThat(writesModule(source, protectedTables)).as(path.toString()).isFalse();
            }
        }
    }

    /** 拒绝显式写入、映射内部表和引用内部 Java 类型，保留有权范围内的只读 JOIN。 */
    @Test
    void distinguishesProjectionFromOwnedWritesAndInternalTypes() {
        var tables = Set.of("user_account", "organization_unit");
        assertThat(writesModule("SELECT w.id, u.name FROM reference_warehouse w "
                + "LEFT JOIN organization_unit u ON u.id=w.organization_id AND u.scope_id=0 AND u.deleted=0", tables))
                .isFalse();
        assertThat(writesModule("UPDATE reference_warehouse SET version=version+1 WHERE id=?", tables)).isFalse();
        for (String sql : List.of("UPDATE /* hint */ `user_account` SET nickname=? WHERE id=?",
                "INSERT INTO db.organization_unit (name) VALUES (?)", "DELETE FROM user_account WHERE id=?",
                "DELETE u FROM user_account u WHERE u.id=?", "REPLACE INTO user_account VALUES (?)",
                "@TableName(\"organization_unit\")", "FOREIGN KEY (subject_id) REFERENCES user_account(id)")) {
            assertThat(writesModule(sql, tables)).as(sql).isTrue();
        }
        assertThat(INTERNAL.matcher("import com.platform.capability.user.internal.persistence.mapper.UserAccountMapper;")
                .find()).isTrue();
        assertThat(INTERNAL.matcher("com.platform.capability.user.api.service.UserManagementService").find()).isFalse();
    }

    private static boolean writesModule(String source, Set<String> tables) {
        var found = WRITE.matcher(normalized(source));
        while (found.find()) {
            if (tables.contains(found.group(1) == null ? found.group(2) : found.group(1))) {
                return true;
            }
        }
        return false;
    }

    private static String normalized(String input) {
        return input.toLowerCase(Locale.ROOT).replaceAll("(?s)/\\*.*?\\*/|<!--.*?-->", " ").replace("`", "");
    }
}
