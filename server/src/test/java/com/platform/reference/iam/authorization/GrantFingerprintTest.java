package com.platform.reference.iam.authorization;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.LongStream;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.platform.capability.permission.api.dto.PermissionBatchRequest;
import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.RoleMemberCursor;
import com.platform.capability.permission.api.dto.RoleMemberPage;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.enums.PermissionBatchAction;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.core.context.OperatorContext;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantService.AccountImpact;
import com.platform.reference.iam.authorization.GrantService.Direction;
import com.platform.reference.iam.authorization.GrantService.Kind;
import com.platform.reference.iam.authorization.GrantService.Target;
import com.platform.reference.iam.authorization.PermissionPolicies.Rule;
import com.platform.reference.iam.authorization.PermissionPolicies.Snapshot;
import com.platform.reference.iam.authorization.WarehouseScopeService.Mode;
import com.platform.reference.iam.authorization.WarehouseScopeStore.Revision;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.support.DefaultListableBeanFactory;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.ArgumentMatchers.eq;
import static org.mockito.ArgumentMatchers.nullable;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

/** WP05R 第一阶段冻结的合成样本。独立核对编码字节、锁内角色摘要及由业务类型还原的总指纹。 */
class GrantFingerprintTest {
    private static final String DIRECTORY = "user:directory:read";
    private static final String READ = "user:read";
    private static final String UPDATE = "user:update";
    private static final PermissionRole OPERATIONS = new PermissionRole(2, GLOBAL, "ops", "值班:𠮷", null, true);
    private static final PermissionRole DAY = new PermissionRole(12, GLOBAL, "day", "早班", null, true);
    private static final PermissionDefinition D = new PermissionDefinition(3, DIRECTORY, "目录", null, true);
    private static final PermissionDefinition R = new PermissionDefinition(4, READ, "资料", null, true);
    private static final PermissionDefinition U = new PermissionDefinition(5, UPDATE, "编辑", null, false);
    private static final Snapshot RULES = new Snapshot(Map.of(DIRECTORY, new Rule(DIRECTORY, true, false),
            READ, new Rule(READ, true, true), UPDATE, new Rule(UPDATE, true, false)));
    private static final Revision NONE = new Revision(Mode.NONE, Mode.NONE, 0);
    private static final Revision ALL = new Revision(Mode.ALL, Mode.ALL, 3);
    private static final long LARGE = 9_007_199_254_740_993L;

    /** 冻结 TSV 随测试源码独立装配。JSON 只用于表示规范树，业务总指纹另从下方手工构造的事实复算。 */
    @Test
    void reproducesAllFourteenFrozenVectors() throws Exception {
        byte[] table;
        try (var input = getClass().getResourceAsStream("/grant-v4-vectors.tsv")) {
            assertThat(input).isNotNull();
            table = input.readAllBytes();
        }
        assertThat(sha256(table)).isEqualTo("dc24c30aa857edd34b6744ac2916268902ce33951f14d344d6bfbe1b11eb9720");
        var json = new ObjectMapper();
        var hashes = new LinkedHashMap<String, String>();
        for (String line : new String(table, StandardCharsets.UTF_8).lines().skip(1).toList()) {
            String[] fields = line.split("\\t", -1);
            String name = fields[0];
            JsonNode tree = json.readTree(fields[2]);
            var bytes = new ByteArrayOutputStream();
            encode(tree, new GrantEncoding(bytes));
            assertThat(HexFormat.of().formatHex(bytes.toByteArray())).as(name).isEqualTo(fields[3]);
            if (fields[1].equals("NONE")) {
                assertThat(fields[4]).isEqualTo("null");
            } else {
                assertThat(sha256(bytes.toByteArray())).as(name).isEqualTo(fields[4]);
            }
            if (fields[1].equals("role")) {
                var ids = new ArrayList<Long>();
                tree.get(2).forEach(id -> ids.add(id.longValue()));
                Collections.reverse(ids);
                assertThat(GrantFingerprint.members(tree.get(1).longValue(), ids)).as(name).isEqualTo(fields[4]);
            }
            hashes.put(name, fields[4]);
        }
        assertThat(hashes).hasSize(14);
        assertThat(GrantFingerprint.VERSION).isEqualTo("grant-account-v4");
        for (String sample : List.of("D", "empty", "two", "swap", "revision", "one", "merge")) {
            String actual = sample(sample, hashes);
            assertThat(actual).as(sample).isEqualTo(sample.equals("D") ? null : hashes.get(sample));
        }
    }

    /** 原始规范字节直接按公开类型标记还原，长整型严禁经过浮点中转。 */
    private static void encode(JsonNode node, GrantEncoding output) {
        if (node.isArray()) {
            output.open();
            node.forEach(child -> encode(child, output));
            output.close();
        } else if (node.isObject() && node.size() == 1 && node.path("absent").asBoolean()) {
            output.absent();
        } else if (node.isNull()) {
            output.value(null);
        } else if (node.isTextual()) {
            output.value(node.textValue());
        } else if (node.isBoolean()) {
            output.value(node.booleanValue());
        } else {
            assertThat(node.isIntegralNumber() && node.canConvertToLong()).isTrue();
            output.value(node.longValue());
        }
    }

    private static String sha256(byte[] bytes) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }

    /** 从业务输入发起计算，排除直接用规范 JSON 拼接或回读预期角色摘要得到正确总值的可能。 */
    private static String sample(String name, Map<String, String> expected) {
        if (name.equals("merge")) {
            return merge(expected);
        }
        if (name.equals("one")) {
            return assignment();
        }
        boolean ordinary = name.equals("D");
        boolean empty = name.equals("empty");
        PermissionDefinition item = ordinary ? D : R;
        var target = new Target(PermissionAction.BIND_PERMISSION, null, 2L, item.id());
        var fingerprint = new GrantFingerprint(7, target, item, Map.of(2L, OPERATIONS), Map.of(2L, List.of()),
                RULES, Set.of(item.code()), !ordinary);
        if (!ordinary && !empty) {
            fingerprint.person(name.equals("swap") ? 11 : 10, List.of(2L), AccountStatus.NORMAL, 1,
                    NONE, Set.of(READ), null, null);
            fingerprint.person(LARGE, List.of(2L), AccountStatus.DISABLED, name.equals("revision") ? 3 : 2,
                    ALL, null, null, null);
        }
        String label = "值班:𠮷（ops） → " + item.name() + "（" + item.code() + "）";
        var impact = new AccountImpact(Direction.GRANT, true, List.of(item.code()), false, null, 2L, item.id());
        Kind kind = ordinary ? Kind.NONE : (empty ? Kind.NOTICE : Kind.TEXT);
        String result = fingerprint.finish(label, kind, ordinary ? List.of() : List.of(READ),
                ordinary ? List.of() : List.of("资料（user:read）"), false, impact,
                ordinary || empty ? 0 : 2, ordinary || empty ? 0 : 1);
        assertThat(fingerprint.members()).isEqualTo(ordinary ? Map.of() : Map.of(2L, expected.get(name + "-2")));
        return result;
    }

    /** 单人授予没有成员扫描。打乱原定义、规则及新增编码顺序。 */
    private static String assignment() {
        var codes = new LinkedHashSet<>(List.of(READ, DIRECTORY));
        var target = new Target(PermissionAction.ASSIGN_ROLE, 10L, 2L, null);
        var fingerprint = new GrantFingerprint(7, target, null, Map.of(2L, OPERATIONS), Map.of(2L, List.of(R, D)),
                RULES, codes, false);
        fingerprint.person(10, List.of(), AccountStatus.NORMAL, 1, NONE, codes, null, null);
        var impact = new AccountImpact(Direction.GRANT, true, List.of(DIRECTORY, READ), false, 10L, 2L, null);
        String result = fingerprint.finish("test（甲） → 值班:𠮷（ops）", Kind.CHECK, List.of(READ),
                List.of("资料（user:read）"), false, impact, 1, 1);
        assertThat(fingerprint.members()).isEmpty();
        return result;
    }

    /** 两个角色各有两位成员，重叠主体只计一次且保留两项来源。 */
    private static String merge(Map<String, String> expected) {
        var roles = new LinkedHashMap<Long, PermissionRole>();
        roles.put(12L, DAY);
        roles.put(2L, OPERATIONS);
        var target = new Target(PermissionAction.ENABLE_PERMISSION, null, null, 5L);
        var fingerprint = new GrantFingerprint(7, target, U, roles, Map.of(12L, List.of(U), 2L, List.of(U)),
                RULES, Set.of(UPDATE), true);
        fingerprint.person(10, List.of(2L), AccountStatus.NORMAL, 1, NONE, Set.of(UPDATE), null, null);
        fingerprint.person(11, List.of(12L), AccountStatus.NORMAL, 1, NONE, Set.of(UPDATE), null, null);
        fingerprint.person(LARGE, List.of(12L, 2L), AccountStatus.NORMAL, 2, ALL, Set.of(UPDATE), null, null);
        var impact = new AccountImpact(Direction.RESTORE, true, List.of(UPDATE), false, null, null, 5L);
        String result = fingerprint.finish("编辑（user:update）", Kind.CHECK, List.of(UPDATE),
                List.of("编辑（user:update） · 当前停用"), false, impact, 3, 3);
        assertThat(fingerprint.members()).isEqualTo(Map.of(2L, expected.get("merge-2"), 12L, expected.get("merge-12")));
        return result;
    }

    /** 两条成员流各 101 人，交集 2 人。跨页归并和仓库范围披露分别核对。 */
    @Test
    void preservesHashesAcrossPagesAndIncludesWarehouseFacts() {
        String expected = warehouse(100, List.of(2L, 12L), true, ALL);
        for (int limit : List.of(1, 2, 99, 100)) {
            assertThat(warehouse(limit, List.of(12L, 2L), true, ALL)).isEqualTo(expected);
        }
        assertThat(warehouse(100, List.of(2L, 12L), false, ALL)).isNotEqualTo(expected);
        assertThat(warehouse(100, List.of(2L, 12L), true, new Revision(Mode.ALL, Mode.ALL, 4)))
                .isNotEqualTo(expected);
    }

    /** 以公开分页返回值驱动真实归并。模拟仅提供分批数据与本次回调，不据此判断实际授权。 */
    private static String warehouse(int limit, List<Long> order, boolean disclose, Revision last) {
        var operator = mock(OperatorContext.class);
        when(operator.getUserId()).thenReturn(7L);
        when(operator.getTenantId()).thenReturn(null);
        when(operator.requireUserId()).thenReturn(7L);
        var service = mock(PermissionManagementService.class);
        var beans = new DefaultListableBeanFactory();
        beans.registerSingleton("permissions", service);
        var configured = new ConfiguredPermissions(operator, beans.getBeanProvider(PermissionManagementService.class));
        var members = Map.of(2L, LongStream.rangeClosed(10, 110).boxed().toList(),
                12L, LongStream.rangeClosed(109, 209).boxed().toList());
        when(service.configuredRoleMembers(eq(GLOBAL), anyLong(), nullable(RoleMemberCursor.class), eq(limit)))
                .thenAnswer(call -> {
                    long role = call.getArgument(1);
                    RoleMemberCursor after = call.getArgument(2);
                    assertThat(configured.approve(new PermissionBatchRequest(7, null, GLOBAL,
                            PermissionBatchAction.ROLE_MEMBERS, List.of(role), after, limit))).isTrue();
                    var ids = members.get(role);
                    int first = after == null ? 0 : ids.indexOf(after.afterSubjectId()) + 1;
                    int end = Math.min(first + limit, ids.size());
                    var next = end == ids.size() ? null : new RoleMemberCursor(GLOBAL, role, ids.get(end - 1));
                    return new RoleMemberPage(ids.subList(first, end), next);
                });
        String code = "warehouse:update";
        var definition = new PermissionDefinition(5, code, "仓库编辑", null, false);
        var target = new Target(PermissionAction.ENABLE_PERMISSION, null, null, 5L);
        var fingerprint = new GrantFingerprint(7, target, definition, Map.of(2L, OPERATIONS, 12L, DAY),
                Map.of(2L, List.of(definition), 12L, List.of(definition)),
                new Snapshot(Map.of(code, new Rule(code, true, false))), Set.of(code), true);
        new GrantMembers(configured, target, limit).scan(order, batch -> batch.forEach((id, related) ->
                fingerprint.person(id, related, AccountStatus.NORMAL, 1, id == 209 ? last : ALL, Set.of(code),
                        disclose ? Set.of("warehouse:read") : null, disclose ? Set.of(code, "warehouse:read") : null)));
        var impact = new AccountImpact(Direction.RESTORE, true, List.of(), false, null, null, 5L);
        String result = fingerprint.finish("仓库编辑（warehouse:update）", Kind.CHECK, List.of(code),
                List.of("仓库编辑（warehouse:update） · 当前停用"), disclose, impact, 200, 200);
        members.forEach((role, ids) -> assertThat(fingerprint.members().get(role))
                .isEqualTo(GrantFingerprint.members(role, ids)));
        return result;
    }

    /** 锁内已有全集的乱序替换实现和默认服务的升序集合结果一致，超过单个窗口也不能截断。 */
    @Test
    void lockComparisonIsCompleteAndRejectsDuplicateRelationships() {
        var ids = LongStream.rangeClosed(1, 10_001).boxed().toList();
        assertThat(GrantFingerprint.members(2, ids.stream().sorted(Comparator.reverseOrder()).toList()))
                .isEqualTo(GrantFingerprint.members(2, ids));
        assertThatThrownBy(() -> GrantFingerprint.members(2, List.of(2L, 1L, 1L))).isInstanceOf(CoreException.class);
        assertThatThrownBy(() -> GrantFingerprint.members(2, List.of(0L))).isInstanceOf(CoreException.class);
    }

    private static GrantFingerprint binding() {
        return new GrantFingerprint(7, new Target(PermissionAction.BIND_PERMISSION, null, 2L, 4L),
                R, Map.of(2L, OPERATIONS), Map.of(2L, List.of()), RULES, Set.of(READ), true);
    }

    /** 上游归并后的主体必须严格递增。发现缺失、重复或不属于该角色的数据时不出具部分摘要。 */
    @Test
    void rejectsIncompleteOrAmbiguousFacts() {
        assertThatThrownBy(() -> binding().members()).isInstanceOf(CoreException.class);
        for (List<Long> ids : List.of(List.of(2L, 2L), List.of(12L), List.<Long>of())) {
            assertThatThrownBy(() -> binding().person(10, ids, AccountStatus.NORMAL, 1, NONE, null, null, null))
                    .isInstanceOf(CoreException.class);
        }
        for (long id : new long[] {10, 9}) {
            var fingerprint = binding();
            fingerprint.person(10, List.of(2L), AccountStatus.NORMAL, 1, NONE, Set.of(READ), null, null);
            assertThatThrownBy(() -> fingerprint.person(id, List.of(2L), AccountStatus.NORMAL, 1, NONE,
                    Set.of(READ), null, null)).isInstanceOf(CoreException.class);
        }
    }
}
