package com.platform.reference.warehouse;

import java.util.List;
import java.util.Set;

import com.platform.capability.permission.api.service.PermissionEligibilityService;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.ReferenceApplication;
import com.platform.reference.iam.authorization.ManagementAuthorization;
import com.platform.reference.iam.authorization.WarehouseScopeStore;
import com.platform.reference.warehouse.mapper.ReferenceWarehouseMapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;
import org.mybatis.spring.SqlSessionTemplate;
import org.junit.jupiter.api.Test;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.oauth2.server.resource.authentication.BearerTokenAuthenticationToken;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationProvider;
import org.springframework.security.oauth2.jwt.JwtDecoder;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static org.junit.jupiter.api.Assertions.*;

/**
 * PLAT-AUTH-01 模拟选人场景，仅在专属 MySQL 使用真实在线会话。借已有仓库动作验证经办资格，
 * 借两个已有商品动作验证被选人资格的交集，不声明库存权限或交付业务入口。
 */
class CandidateSelectionIT {
    /** 对外可见的全部字段。 */
    record Candidate(long id, String username, String nickname) {}

    /** 仅显式注册到本次测试的会话工厂。请求不能指定权限码、作用域或被选人的组织。 */
    interface CandidateMapper {
        /** 按 User V2 和 Permission V0 的 GLOBAL 语义筛完资格再续查；重复角色不能凑齐两个动作。 */
        @Select("""
                SELECT a.id, a.username, a.nickname
                FROM user_account a
                WHERE a.deleted = 0 AND a.status = 'NORMAL' AND a.eligibility_version > 0
                  AND a.id > #{after}
                  AND (LOCATE(LOWER(#{term}), LOWER(CONVERT(a.username USING utf8mb4))) > 0
                       OR LOCATE(#{term}, a.nickname) > 0)
                  AND EXISTS (
                      SELECT 1 FROM permission_subject_role s
                      JOIN permission_role r ON r.scope_id = s.scope_id AND r.id = s.role_id
                      JOIN permission_role_permission b ON b.scope_id = r.scope_id AND b.role_id = r.id
                      JOIN permission_definition p ON p.id = b.permission_id
                      WHERE s.scope_id = 0 AND s.subject_id = a.id
                        AND s.membership_id IS NULL AND s.tenant_version IS NULL
                        AND r.enabled = 1 AND p.enabled = 1 AND p.code IN ('product:read', 'product:update')
                      GROUP BY s.subject_id HAVING COUNT(DISTINCT p.code) = 2
                  )
                ORDER BY a.id LIMIT #{size}
                """)
        List<Candidate> candidates(@Param("term") String term, @Param("after") long after, @Param("size") int size);
    }

    /** 通过应用解码器构造各自的在线身份，不能以外部传入的主体编号代替。 */
    private void as(ConfigurableApplicationContext app, String key, Runnable action) {
        var context = SecurityContextHolder.createEmptyContext();
        var decoder = new JwtAuthenticationProvider(app.getBean(JwtDecoder.class));
        context.setAuthentication(decoder.authenticate(new BearerTokenAuthenticationToken(System.getenv(key))));
        try {
            SecurityContextHolder.setContext(context);
            action.run();
        } finally {
            SecurityContextHolder.clearContext();
        }
    }

    /** 测试经办人真实持有的动作和仓范围。候选资格与经办人范围是不同条件。 */
    private List<Candidate> find(ConfigurableApplicationContext app, String term, long after, int size, long warehouseId) {
        var auth = app.getBean(ManagementAuthorization.class);
        long actor = auth.requireAction(WAREHOUSE_READ);
        auth.requireAction(WAREHOUSE_UPDATE);
        long version = app.getBean(WarehouseScopeStore.class).checkedVersion(actor);
        var row = app.getBean(ReferenceWarehouseMapper.class).findAccessible(actor, version, warehouseId);
        if (row == null || !row.isMaintainable()) {
            throw new SecurityException("无对应仓库资格");
        }
        return app.getBean(SqlSessionTemplate.class).getMapper(CandidateMapper.class).candidates(term, after, size);
    }

    /** 权威对照只在测试中逐个登录已知样本。实际候选查询不逐人查权。 */
    @Test
    void filtersDistinctEffectiveGrantsBeforePagingAndRechecksWhenSelected() {
        var builder = new SpringApplicationBuilder(ReferenceApplication.class).initializers(context -> {
            var env = context.getEnvironment();
            if (!env.getRequiredProperty("spring.datasource.url").matches(
                    "jdbc:mysql://127\\.0\\.0\\.1:[0-9]+/t04matrix\\?sslMode=DISABLED&allowPublicKeyRetrieval=true")
                    || !"runtime".equals(env.getProperty("spring.datasource.username"))) {
                throw new IllegalStateException("仅限本轮隔离库");
            }
        });
        try (var app = builder.run("--server.port=0", "--server.address=127.0.0.1")) {
            app.getBean(SqlSessionTemplate.class).getConfiguration().addMapper(CandidateMapper.class);
            var permission = app.getBean(PermissionEligibilityService.class);
            long warehouse = Long.parseLong(System.getenv("PA_WAREHOUSE"));
            boolean revoked = Boolean.parseBoolean(System.getenv("PA_REVOKED"));
            var first = new Candidate(Long.parseLong(System.getenv("PA_FIRST_ID")), "seek.a", "王强");
            var last = new Candidate(Long.parseLong(System.getenv("PA_LAST_ID")), "seek.z", "小王");
            List<Candidate> expected = revoked ? List.of() : List.of(first, last);
            as(app, "PA_ACTOR", () -> {
                assertFalse(permission.hasPermission(GLOBAL, USER_READ));
                assertFalse(permission.hasPermission(GLOBAL, USER_DIRECTORY_READ));
                assertEquals(expected, find(app, "王", 0, 2, warehouse));
                assertEquals(expected, find(app, "SeEk.", 0, 10, warehouse));
                assertTrue(find(app, "%", 0, 10, warehouse).isEmpty());
                assertEquals(revoked ? List.of() : List.of(last), find(app, "王", first.id(), 1, warehouse));
                assertTrue(find(app, "王", last.id(), 1, warehouse).isEmpty());
                assertThrows(SecurityException.class, () -> find(app, "王", 0, 2,
                        Long.parseLong(System.getenv("PA_HIDDEN"))));
            });
            as(app, "PA_PARTIAL", () -> assertThrows(CoreException.class, () -> find(app, "王", 0, 2, warehouse)));
            for (String subject : List.of("PA_FIRST", "PA_LAST", "PA_PARTIAL", "PA_INACTIVE_ROLE")) {
                as(app, subject, () -> {
                    long id = app.getBean(OperatorContext.class).requireUserId();
                    boolean current = permission.effectivePermissions(GLOBAL, id)
                            .containsAll(Set.of(PRODUCT_READ, PRODUCT_UPDATE));
                    assertEquals(expected.stream().anyMatch(item -> item.id() == id), current);
                    assertFalse(permission.hasPermission(GLOBAL, WAREHOUSE_READ));
                });
            }
            assertNull(SecurityContextHolder.getContext().getAuthentication());
        }
    }
}
