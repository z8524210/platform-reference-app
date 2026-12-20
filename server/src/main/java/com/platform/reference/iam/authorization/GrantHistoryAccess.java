package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.TreeSet;
import java.util.function.ToLongFunction;

import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.dto.RoleMemberCursor;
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
    private final Set<Long> excludedSubjects = new TreeSet<>();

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

    /** 批次内每类目录各读一次。独立核验返回键和对象，显式缺失才可跳过。 */
    List<Entry> visible(List<Entry> batch) {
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
            var protectedIds = protectedSubjects(subjects);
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
        Map<Long, Optional<PermissionRole>> roles = roleIds.isEmpty() ? Map.of()
                : configured.historyRoles(actor, List.copyOf(roleIds));
        Map<Long, Optional<PermissionDefinition>> permissions = permissionIds.isEmpty() ? Map.of()
                : configured.historyPermissions(actor, List.copyOf(permissionIds));
        validate(roleIds, roles, PermissionRole::id);
        validate(permissionIds, permissions, PermissionDefinition::id);
        return candidates.stream().filter(row -> {
            var target = row.target();
            return (target.role() == null || roles.get(target.role()).filter(GrantHistoryAccess::ordinary).isPresent())
                    && (target.permission() == null || permissions.get(target.permission())
                    .filter(item -> mutableOrBinding(item, target)).isPresent());
        }).toList();
    }

    /** 无权数据和存储异常分开处理，漏键、乱序或对象错配必须中止。 */
    private static <T> void validate(Set<Long> expected, Map<Long, Optional<T>> values, ToLongFunction<T> id) {
        if (!new ArrayList<>(expected).equals(new ArrayList<>(values.keySet()))) {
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

    /** 只保留系统管理角色配置成员与本批主体的交集。停用账户也不得绕过保护。 */
    private Set<Long> protectedSubjects(TreeSet<Long> subjects) {
        var protectedIds = new HashSet<Long>();
        RoleMemberCursor after = null;
        long last = 0;
        do {
            var page = configured.protectedMembers(actor, systemRole, after);
            var ids = page.subjectIds();
            if (ids.isEmpty() || ids.size() > GrantMembers.BATCH) {
                throw invalid();
            }
            for (long id : ids) {
                if (id <= last) {
                    throw invalid();
                }
                last = id;
                if (subjects.contains(id)) {
                    protectedIds.add(id);
                    if (excludedSubjects.size() < GrantMembers.BATCH) {
                        excludedSubjects.add(id);
                    }
                }
            }
            after = page.next();
            if (after != null && (ids.size() != GrantMembers.BATCH || !GLOBAL.equals(after.scope())
                    || after.roleId() != systemRole || after.afterSubjectId() != last)) {
                throw invalid();
            }
        } while (after != null && last < subjects.last());
        return protectedIds;
    }
}
