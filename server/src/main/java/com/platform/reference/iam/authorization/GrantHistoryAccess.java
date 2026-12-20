package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.Function;
import java.util.function.ToLongFunction;

import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.PermissionRoleMembershipRequest;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.reference.iam.authorization.GrantOperationStore.Entry;
import com.platform.reference.iam.authorization.GrantService.Target;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.GrantMembers.invalid;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 一次本人列表请求的当前资格。只读固定八类动作和本批实际出现的配置，不能据此直接写入。 */
final class GrantHistoryAccess {
    private final ConfiguredPermissions configured;
    private final long actor;
    private final long systemRole;
    private final List<PermissionAction> actions;
    private final boolean directoryReadable;
    private final Set<Long> excludedSubjects = new LinkedHashSet<>();

    /** 共享单号查证的动作映射。分配额外需要完整读取，撤销保留原路径。 */
    GrantHistoryAccess(ConfiguredPermissions configured, long actor, long systemRole, Set<String> permissions) {
        this.configured = configured;
        this.actor = actor;
        this.systemRole = systemRole;
        directoryReadable = canReadDirectory(permissions);
        var supported = EnumSet.of(ASSIGN_ROLE, REVOKE_ROLE, BIND_PERMISSION, UNBIND_PERMISSION,
                ENABLE_ROLE, DISABLE_ROLE, ENABLE_PERMISSION, DISABLE_PERMISSION);
        actions = supported.stream().filter(action -> systemRole > 0 && permits(action, permissions)).toList();
    }

    /** 入页和披露前共用动作条件，解除角色始终不要求完整人员读取。 */
    static boolean permits(PermissionAction action, Set<String> permissions) {
        return permissions.contains(GrantOperationAccess.requiredAction(action))
                && (action != ASSIGN_ROLE || permissions.contains(USER_READ));
    }

    /** 只用于排除受保护的角色键，未取得系统管理资格时动作集合必为空。 */
    long systemRole() {
        return systemRole;
    }

    /** 供本人流水查询在取页前排除已失权动作。 */
    List<PermissionAction> actions() {
        return actions;
    }

    /** 只作本请求的预筛。能看记录不等于能读人员摘要，实际批读还须经 User 独立授权。 */
    boolean directoryReadable() {
        return directoryReadable;
    }

    /** 仅限本次请求已核实的受保护目标。控制 SQL 参数上限，未列入的目标仍按正常规则复核。 */
    List<Long> excludedSubjects() {
        return List.copyOf(excludedSubjects);
    }

    /** 续页定位行和第一批记录一起核对。定位行只能用于查证，不能作为本页记录返回。 */
    List<Entry> visibleAfter(Entry anchor, List<Entry> batch) {
        if (anchor == null) {
            return visible(batch);
        }
        var combined = new ArrayList<Entry>(batch.size() + 1);
        combined.add(anchor);
        combined.addAll(batch);
        var checked = visible(combined);
        if (checked.isEmpty() || !checked.get(0).id().equals(anchor.id())) {
            throw GrantOperationConflict.changed();
        }
        return checked.subList(1, checked.size());
    }

    /** 优先按本段实际目标去重。独立核验返回键和对象，显式缺失才可跳过。 */
    List<Entry> visible(List<Entry> batch) {
        return visible(batch, () -> {});
    }

    /** 每次独立核对前检查本次请求的剩余预算，禁止超限后继续提交下一批。 */
    List<Entry> visible(List<Entry> batch, Runnable checkpoint) {
        var candidates = batch.stream().filter(row -> row.actor() == actor && actions.contains(row.target().action()))
                .filter(row -> !Long.valueOf(actor).equals(row.target().subject()))
                .filter(row -> !Long.valueOf(systemRole).equals(row.target().role())).toList();
        var subjects = new TreeSet<Long>();
        for (var row : candidates) {
            if (row.target().subject() != null) {
                subjects.add(row.target().subject());
            }
        }
        if (!subjects.isEmpty()) {
            var protectedIds = protectedSubjects(subjects, checkpoint);
            retainExclusions(candidates, protectedIds);
            candidates = candidates.stream().filter(row -> row.target().subject() == null
                    || !protectedIds.contains(row.target().subject())).toList();
        }
        var roleIds = new TreeSet<Long>();
        var permissionIds = new TreeSet<Long>();
        for (var row : candidates) {
            Target target = row.target();
            if (target.role() != null) {
                roleIds.add(target.role());
            }
            if (target.permission() != null) {
                permissionIds.add(target.permission());
            }
        }
        var roles = directory(roleIds, ids -> configured.historyRoles(actor, ids), PermissionRole::id, checkpoint);
        var permissions = directory(permissionIds, ids -> configured.historyPermissions(actor, ids),
                PermissionDefinition::id, checkpoint);
        return candidates.stream().filter(row -> {
            var target = row.target();
            return (target.role() == null || roles.get(target.role()).filter(GrantHistoryAccess::ordinary).isPresent())
                    && (target.permission() == null || permissions.get(target.permission())
                    .filter(item -> mutableOrBinding(item, target)).isPresent());
        }).toList();
    }

    /** 大段流水可能有超过 100 个不同目录键。每批分别精确授权和校验，禁止前一批授权续用。 */
    private static <T> Map<Long, Optional<T>> directory(TreeSet<Long> keys,
            Function<List<Long>, Map<Long, Optional<T>>> read, ToLongFunction<T> id, Runnable checkpoint) {
        var result = new HashMap<Long, Optional<T>>();
        var ids = List.copyOf(keys);
        for (int i = 0; i < ids.size(); i += GrantMembers.BATCH) {
            var batch = ids.subList(i, Math.min(i + GrantMembers.BATCH, ids.size()));
            checkpoint.run();
            var values = read.apply(batch);
            validate(batch, values, id);
            result.putAll(values);
        }
        return result;
    }

    /** 无权数据和存储异常分开处理，漏键、乱序或对象错配必须中止。 */
    private static <T> void validate(List<Long> expected, Map<Long, Optional<T>> values, ToLongFunction<T> id) {
        if (values == null || !expected.equals(new ArrayList<>(values.keySet()))) {
            throw invalid();
        }
        values.forEach((key, value) -> {
            if (value == null || (value.isPresent() && id.applyAsLong(value.get()) != key)) {
                throw invalid();
            }
        });
    }

    /** 停用的普通角色仍可复查。系统角色永远受保护。 */
    private static boolean ordinary(PermissionRole role) {
        if (!GLOBAL.equals(role.scope()) || role.code() == null || role.code().isBlank()) {
            throw invalid();
        }
        return !ManagementAuthorization.systemRole(role);
    }

    /** 角色绑定允许原目录项，启停仅限原白名单。 */
    private static boolean mutableOrBinding(PermissionDefinition permission, Target target) {
        if (permission.code() == null || permission.code().isBlank()) {
            throw invalid();
        }
        return target.role() != null || STATUS_MUTABLE.contains(permission.code());
    }

    /** 按流水遇到的先后保留最近已证保护的目标，与 ID 大小无关。被替出的主体再次出现须重新核对。 */
    private void retainExclusions(List<Entry> candidates, Set<Long> protectedIds) {
        for (var row : candidates) {
            var subject = row.target().subject();
            if (subject != null && protectedIds.contains(subject)) {
                excludedSubjects.remove(subject);
                excludedSubjects.add(subject);
                if (excludedSubjects.size() > GrantMembers.BATCH) {
                    excludedSubjects.remove(excludedSubjects.iterator().next());
                }
            }
        }
    }

    /** 每批只核配置命中。完整未命中与资格无效的历史绑定须明确区分，不能拿有效权限替代。 */
    private Set<Long> protectedSubjects(TreeSet<Long> subjects, Runnable checkpoint) {
        var protectedIds = new HashSet<Long>();
        var ids = List.copyOf(subjects);
        int size = PermissionRoleMembershipRequest.MAX_SUBJECTS;
        for (int i = 0; i < ids.size(); i += size) {
            var batch = ids.subList(i, Math.min(i + size, ids.size()));
            checkpoint.run();
            var values = configured.protectedMembers(actor, systemRole, batch);
            if (values == null || !batch.equals(new ArrayList<>(values.keySet()))) {
                throw invalid();
            }
            for (var id : batch) {
                var hit = values.get(id);
                if (hit == null) {
                    throw invalid();
                }
                if (hit) {
                    protectedIds.add(id);
                }
            }
        }
        return protectedIds;
    }
}
