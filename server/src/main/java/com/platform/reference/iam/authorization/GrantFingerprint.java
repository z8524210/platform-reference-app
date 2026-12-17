package com.platform.reference.iam.authorization;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Collection;
import java.util.Comparator;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.core.exception.CoreException;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;

/**
 * 单次预览或提交复算的 v4 确认范围。输入只来自本次已核权的全局配置与批读结果。
 * 主体由调用方按 ID 归并后逐个送入，同步累计总摘要和所属角色摘要，不保存人员列表。
 */
final class GrantFingerprint {
    /** 同时绑定登记和执行前序，不能将旧算法的输入改签为新版。 */
    static final String VERSION = "grant-account-v4";

    private final MessageDigest digest = sha256();
    private final GrantEncoding data = new GrantEncoding(digest);
    private final Map<Long, MemberHash> byRole = new TreeMap<>();
    private final Long subject;
    private long previous;
    private long people;
    private Map<Long, String> completed;

    /** 固定目标、启停、角色、定义和策略。仅需扫描的角色保留成员摘要，空角色也必须参加。 */
    GrantFingerprint(long actor, GrantService.Target target, PermissionDefinition definition,
                     Map<Long, PermissionRole> roles, Map<Long, List<PermissionDefinition>> definitions,
                     PermissionPolicies.Snapshot snapshot, Set<String> codes, boolean scan) {
        subject = target.subject();
        if (actor <= 0 || !definitions.keySet().equals(roles.keySet())
                || !Objects.equals(target.permission(), definition == null ? null : definition.id())
                || (subject != null && scan)) {
            throw inconsistent();
        }
        data.open().value(VERSION).value(actor)
                .open().value(target.action().name()).value(subject).value(target.role()).value(target.permission()).close();
        if (definition == null) {
            data.value(null);
        } else {
            data.open().value(definition.code()).value(definition.enabled()).close();
        }
        data.open();
        for (var id : new TreeSet<>(roles.keySet())) {
            var role = roles.get(id);
            if (id <= 0 || role == null || role.id() != id || !GLOBAL.equals(role.scope())) {
                throw inconsistent();
            }
            writeRole(role, definitions.get(id), snapshot);
            if (scan) {
                byRole.put(id, new MemberHash(id));
            }
        }
        data.close().open();
        codes.stream().sorted().forEachOrdered(code -> writeRule(snapshot.require(code)));
        data.close().open();
    }

    /** 角色内按权限 ID 数值序写入。重复定义不可通过集合去重隐藏。 */
    private void writeRole(PermissionRole role, List<PermissionDefinition> definitions,
                           PermissionPolicies.Snapshot snapshot) {
        if (definitions == null) {
            throw inconsistent();
        }
        data.open().value(role.id()).value(role.code()).value(role.name()).value(role.enabled()).open();
        long last = 0;
        for (var item : definitions.stream().sorted(Comparator.comparingLong(PermissionDefinition::id)).toList()) {
            if (item.id() <= last) {
                throw inconsistent();
            }
            last = item.id();
            data.open().value(item.id()).value(item.code()).value(item.enabled());
            writeRule(snapshot.require(item.code()));
            data.close();
        }
        data.close().close();
    }

    /** 编码原始策略标志，强制保护与委派决定仍由业务层核验。 */
    private void writeRule(PermissionPolicies.Rule rule) {
        data.open().value(rule.code()).value(rule.configuredDelegable()).value(rule.additionalSensitive()).close();
    }

    /** 同一人只写一次，所有相关角色分别记入该人。单人授予的相关角色列表为空。 */
    void person(long id, List<Long> related, AccountStatus status, long eligibilityVersion,
                WarehouseScopeStore.Revision revision, Set<String> added, Set<String> before, Set<String> after) {
        if (completed != null || id <= previous || (subject == null ? related.isEmpty() : subject != id || !related.isEmpty())
                || (before == null) != (after == null)) {
            throw inconsistent();
        }
        previous = id;
        people++;
        data.open().value(id).open();
        for (var role : related.stream().sorted().toList()) {
            var hash = byRole.get(role);
            if (hash == null) {
                throw inconsistent();
            }
            hash.append(id);
            data.value(role);
        }
        data.close().value(status.name()).value(eligibilityVersion)
                .open().value(revision.read().name()).value(revision.write().name()).value(revision.version()).close();
        writeCodes(added);
        writeCodes(before);
        writeCodes(after);
        data.close();
    }

    /** 未进入分支以 x 表示，已计算但无新增则写显式空序列。 */
    private void writeCodes(Set<String> codes) {
        if (codes == null) {
            data.absent();
        } else {
            data.open();
            codes.stream().sorted().forEachOrdered(data::value);
            data.close();
        }
    }

    /** 仅全部批次核对后结束。敏感编码排序时保留逐项说明，账户影响编码沿用业务顺序。 */
    String finish(String label, GrantService.Kind kind, List<String> sensitive, List<String> descriptions,
                  boolean disclose, GrantService.AccountImpact impact, long accounts, long effective) {
        if (completed != null || accounts != people || effective < 0 || effective > accounts
                || sensitive.size() != descriptions.size()) {
            throw inconsistent();
        }
        var details = new TreeMap<String, String>();
        for (int i = 0; i < sensitive.size(); i++) {
            if (details.put(sensitive.get(i), descriptions.get(i)) != null) {
                throw inconsistent();
            }
        }
        data.close().open();
        var hashes = new TreeMap<Long, String>();
        byRole.forEach((role, hash) -> {
            String value = hash.finish();
            hashes.put(role, value);
            data.open().value(role).value(value).close();
        });
        data.close().value(label).value(kind.name()).value(List.copyOf(details.keySet()))
                .value(List.copyOf(details.values())).value(disclose)
                .open().value(impact.direction().name()).value(impact.verified()).value(impact.codes())
                .value(impact.protectionMayDecrease()).value(impact.subjectId()).value(impact.roleId())
                .value(impact.permissionId()).close().value(accounts).value(effective).close();
        completed = Map.copyOf(hashes);
        return kind == GrantService.Kind.NONE ? null : HexFormat.of().formatHex(digest.digest());
    }

    /** 交给本次写事务的只读副本。未完成的角色集合不能用于确认。 */
    Map<Long, String> members() {
        if (completed == null) {
            throw inconsistent();
        }
        return completed;
    }

    /** 锁内仅使用平台本次回调的完整主体集合。默认服务已按 ID 排序，直接流式核对。 */
    static String members(long role, Collection<Long> subjects) {
        var hash = new MemberHash(role);
        for (Long id : subjects) {
            if (id == null) {
                throw inconsistent();
            }
            if (id < hash.last) {
                return unorderedMembers(role, subjects);
            }
            hash.append(id);
        }
        return hash.finish();
    }

    /** 替换服务若提供乱序集合，以固定大小的窗口选取下一段，不能截断或重读数据库。 */
    private static String unorderedMembers(long role, Collection<Long> subjects) {
        var hash = new MemberHash(role);
        var window = new TreeSet<Long>();
        int remaining = subjects.size();
        while (remaining > 0) {
            for (Long id : subjects) {
                if (id == null || id <= 0 || (id > hash.last && !window.add(id))) {
                    throw inconsistent();
                }
                if (window.size() > 10_000) {
                    window.pollLast();
                }
            }
            if (window.isEmpty()) {
                throw inconsistent();
            }
            window.forEach(hash::append);
            remaining -= window.size();
            window.clear();
        }
        return hash.finish();
    }

    /** 独立的每角色成员归属。角色 ID 也参与摘要，重复的角色与主体关系必须拒绝。 */
    private static final class MemberHash {
        private final MessageDigest digest = sha256();
        private final GrantEncoding data = new GrantEncoding(digest);
        private long last;

        /** 空列表也有确定的角色头。 */
        MemberHash(long role) {
            if (role <= 0) {
                throw inconsistent();
            }
            data.open().value("role-members-v4").value(role).open();
        }

        /** 合并顺序严格递增，包含已停用的成员。 */
        void append(long id) {
            if (id <= last) {
                throw inconsistent();
            }
            data.value(id);
            last = id;
        }

        /** 成员列表与外层角色元组分别闭合。 */
        String finish() {
            data.close().close();
            return HexFormat.of().formatHex(digest.digest());
        }
    }

    /** 每次计算各持有自己的 SHA-256 实例。 */
    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException failure) {
            throw new IllegalStateException(failure);
        }
    }

    /** 事实不完整或不一致时中止整次计算，不返回部分范围。 */
    private static CoreException inconsistent() {
        return new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
    }
}
