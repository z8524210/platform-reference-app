package com.platform.reference.iam.authorization;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

import com.platform.capability.permission.api.dto.PermissionDefinition;
import com.platform.capability.permission.api.dto.PermissionRole;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.capability.permission.api.service.PermissionManagementService;
import com.platform.capability.user.api.dto.UserAccount;
import com.platform.capability.user.api.enums.AccountStatus;
import com.platform.capability.user.api.service.UserManagementService;
import com.platform.core.exception.CoreException;
import com.platform.core.model.PageRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.stereotype.Service;

import static com.platform.capability.permission.api.dto.PermissionScope.GLOBAL;
import static com.platform.capability.permission.api.enums.PermissionAction.*;
import static com.platform.reference.iam.authorization.ManagementPermissions.*;

/** 单实例请求锁内生成风险提示或重新计算提交范围。只读公开关系，授权和状态写入仍由 Permission 执行。 */
@Service
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
public final class GrantService {
    private final ManagementAuthorization authorization;
    private final PermissionManagementService management;
    private final UserManagementService users;
    private final ConfiguredPermissions configured;
    private final PermissionPolicies policies;
    private final GrantConfirmation confirmation;
    private final WarehouseScopeStore warehouseScopes;

    /** 预览与写入不共享历史查询结果。 */
    GrantService(ManagementAuthorization authorization, PermissionManagementService management, UserManagementService users,
                 ConfiguredPermissions configured, PermissionPolicies policies, GrantConfirmation confirmation,
                 WarehouseScopeStore warehouseScopes) {
        this.authorization = authorization;
        this.management = management;
        this.users = users;
        this.configured = configured;
        this.policies = policies;
        this.confirmation = confirmation;
        this.warehouseScopes = warehouseScopes;
    }

    /** 由四类固定路由创建，未涉及的账户、角色或权限维度为空。 */
    public record Target(PermissionAction action, Long subject, Long role, Long permission) {}

    /** 普通确认、空角色风险提示、明确勾选、批量文字确认。 */
    public enum Kind { NONE, NOTICE, CHECK, TEXT }

    /** 授权对象、敏感编码、关联账户数及新增有效权限人数。普通确认无摘要，成员身份不下发。 */
    public record Preview(String label, List<String> sensitive, List<String> descriptions,
                          long accounts, long effective,
                          Kind kind, String fingerprint) {}

    /** 固定一次写事务的精确委派编码与每个相关角色的成员摘要。 */
    record Scope(long actor, Target target, Set<String> codes, Map<Long, String> members, Preview preview) {}

    /** 已有身份和实际动作资格才可预览；不产生可代替授权的凭证。 */
    public Preview preview(Target target) {
        return inspect(target).preview();
    }

    /** 在请求独占锁内重查全部事实，然后由同库事务执行绑定和必要审计。 */
    public boolean grant(Target target, String fingerprint, String answer) {
        var scope = inspect(target);
        return confirmation.execute(scope, fingerprint, answer, () -> switch (target.action()) {
            case ASSIGN_ROLE -> management.assignRole(GLOBAL, target.subject(), target.role());
            case BIND_PERMISSION -> management.bindPermission(GLOBAL, target.role(), target.permission());
            case ENABLE_PERMISSION -> management.setPermissionEnabled(target.permission(), true).enabled();
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        });
    }

    /** 直接返回 Permission 的事务结果，避免提交后再发起可能失败的详情查询。 */
    public PermissionRole enableRole(long id, String fingerprint, String answer) {
        var scope = inspect(new Target(ENABLE_ROLE, null, id, null));
        return confirmation.execute(scope, fingerprint, answer, () -> management.setRoleEnabled(GLOBAL, id, true));
    }

    /** 预览前先检查管理资格。权限恢复遍历实际关联角色，其他操作只涉及一个角色。 */
    private Scope inspect(Target target) {
        long actor = authorization.requireAdmin(switch (target.action()) {
            case ASSIGN_ROLE -> USER_ROLES;
            case BIND_PERMISSION -> ROLE_PERMISSIONS;
            case ENABLE_ROLE -> ROLE_ENABLE;
            case ENABLE_PERMISSION -> STATUS_MANAGE;
            default -> throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        });
        var snapshot = policies.load();
        var digest = new Digest();
        digest.add(actor);
        digest.add(target);
        var permission = target.permission() == null ? null : configured.definition(target.permission());
        var roles = affectedRoles(target, permission, digest);
        var descriptions = new TreeMap<String, String>();
        var configuredCodes = new TreeSet<String>();
        var enabledCodes = new TreeSet<String>();
        for (var role : roles.values()) {
            digest.add(role.id());
            digest.add(role.code());
            digest.add(role.name());
            digest.add(role.enabled());
            for (var item : configured.permissionsOf(role.id())) {
                descriptions.put(item.code(), describe(item));
                digest.add(item.id());
                digest.add(item.code());
                digest.add(item.enabled());
                digest.add(snapshot.require(item.code()));
                configuredCodes.add(item.code());
                if (item.enabled()) {
                    enabledCodes.add(item.code());
                }
            }
        }
        Set<String> codes = permission == null ? Set.copyOf(configuredCodes) : Set.of(permission.code());
        if (permission != null) {
            descriptions.put(permission.code(), describe(permission));
        }
        var sensitive = new TreeSet<String>();
        for (String code : codes) {
            var rule = snapshot.require(code);
            digest.add(rule);
            if (!rule.delegable() && (target.action() != ENABLE_PERMISSION
                    || roles.values().stream().anyMatch(role -> !ManagementAuthorization.systemRole(role)))) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
            if (rule.sensitive()) {
                sensitive.add(code);
            }
        }
        String label = permission == null ? "" : permission.name() + "（" + permission.code() + "）";
        if (target.role() != null) {
            var role = roles.get(target.role());
            label = role.name() + "（" + role.code() + "）" + (role.enabled() ? "" : " · 已停用")
                    + (permission == null ? "" : " → " + label);
        }
        var impact = new Impact(roles, digest);
        Kind kind = Kind.NONE;
        if (target.action() == ASSIGN_ROLE) {
            var user = users.findById(target.subject()).orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
            var held = configured.rolesOf(user.userId());
            rejectProtected(actor, user, held);
            if (user.status() != AccountStatus.NORMAL) {
                throw new PolicyConflict("账户已停用，无法授予角色。");
            }
            label = user.username() + "（" + user.profile().nickname() + "） → " + label;
            if (!sensitive.isEmpty()) {
                impact.include(user, held, roles.get(target.role()).enabled() ? enabledCodes : Set.of());
                kind = Kind.CHECK;
            }
        } else if (!sensitive.isEmpty()) {
            if (target.action() == ENABLE_ROLE) {
                enabledCodes.retainAll(sensitive);
                if (roles.get(target.role()).enabled()) {
                    enabledCodes.clear();
                }
            } else {
                enabledCodes.clear();
                if (target.action() == ENABLE_PERMISSION || permission.enabled()) {
                    enabledCodes.add(permission.code());
                }
            }
            if (!roles.isEmpty()) {
                impact.scan(actor, target, enabledCodes);
            }
            if (target.action() == BIND_PERMISSION) {
                kind = impact.accounts == 0 ? Kind.NOTICE : Kind.TEXT;
            } else if (impact.effective > 0) {
                kind = Kind.CHECK;
            }
        }
        digest.add(label);
        digest.add(kind);
        digest.add(sensitive);
        var details = sensitive.stream().map(descriptions::get).toList();
        digest.add(details);
        var preview = new Preview(label, List.copyOf(sensitive), details, impact.accounts, impact.effective, kind,
                kind == Kind.NONE ? null : digest.finish());
        return new Scope(actor, target, codes, impact.members(), preview);
    }

    /** 保留真实目录名称，标明当前停用配置，便于核对暂未生效的保护项。 */
    private static String describe(PermissionDefinition item) {
        return item.name() + "（" + item.code() + "）" + (item.enabled() ? "" : " · 当前停用");
    }

    /** 恢复目录需检查所有原有绑定。单角色变更禁止以系统角色为目标。 */
    private Map<Long, PermissionRole> affectedRoles(Target target, PermissionDefinition permission, Digest digest) {
        var roles = new TreeMap<Long, PermissionRole>();
        if (permission != null) {
            digest.add(permission.code());
            digest.add(permission.enabled());
        }
        if (target.action() == ENABLE_PERMISSION) {
            if (!STATUS_MUTABLE.contains(permission.code())) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
            if (!permission.enabled()) {
                collectRoles(permission, roles);
            }
        } else {
            var role = management.role(GLOBAL, target.role())
                    .orElseThrow(() -> new CoreException(PermissionErrorCode.NOT_FOUND));
            if (ManagementAuthorization.systemRole(role)) {
                throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
            }
            roles.put(role.id(), role);
        }
        return roles;
    }

    /** 目录恢复必须覆盖所有绑定，包含暂时停用的角色。 */
    private void collectRoles(PermissionDefinition permission, Map<Long, PermissionRole> roles) {
        long scanned = 0;
        for (int page = 1; ; page++) {
            var result = configured.roles(new PageRequest(page, 20));
            for (var role : result.items()) {
                if (configured.permissionsOf(role.id()).stream().anyMatch(item -> item.id() == permission.id())) {
                    roles.put(role.id(), role);
                }
            }
            scanned += result.items().size();
            if (scanned == result.totalItems()) {
                return;
            }
            if (scanned > result.totalItems() || result.items().isEmpty()) {
                throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
            }
        }
    }

    /** 不为普通角色提供自授或影响系统账户的确认入口。 */
    private static void rejectProtected(long actor, UserAccount user, List<PermissionRole> held) {
        if (actor == user.userId() || held.stream().anyMatch(ManagementAuthorization::systemRole)) {
            throw new CoreException(PermissionErrorCode.ACCESS_DENIED);
        }
    }

    /** 按 User 主键升序逐页处理，每个账户只计算一次。常驻摘要数由角色数决定。 */
    private final class Impact {
        private final Map<Long, PermissionRole> roles;
        private final Map<Long, Digest> hashes = new HashMap<>();
        private final Digest digest;
        private long accounts;
        private long effective;

        /** 空角色也保留空集合摘要，用于写锁内核对。 */
        Impact(Map<Long, PermissionRole> roles, Digest digest) {
            this.roles = roles;
            this.digest = digest;
            roles.keySet().forEach(id -> hashes.put(id, new Digest()));
        }

        /** 公开服务没有反向成员列表。只有获准的账户分页和已保存角色关系参与统计。 */
        void scan(long actor, Target target, Set<String> enabledCodes) {
            long scanned = 0;
            for (int page = 1; ; page++) {
                var result = users.list(new PageRequest(page, 20));
                for (var user : result.items()) {
                    var held = configured.rolesOf(user.userId());
                    boolean member = false;
                    boolean active = false;
                    for (var role : held) {
                        if (!roles.containsKey(role.id())) {
                            continue;
                        }
                        if (!ManagementAuthorization.systemRole(role)) {
                            rejectProtected(actor, user, held);
                        }
                        member = true;
                        active |= role.enabled() || target.action() == ENABLE_ROLE;
                        hashes.get(role.id()).add(user.userId());
                        digest.add(role.id());
                    }
                    if (member) {
                        include(user, held, active ? enabledCodes : Set.of());
                    }
                }
                scanned += result.items().size();
                if (scanned == result.totalItems()) {
                    return;
                }
                if (scanned > result.totalItems() || result.items().isEmpty()) {
                    throw new CoreException(PermissionErrorCode.AUTHORITY_FAILURE);
                }
            }
        }

        /** 剔除经其他启用角色已取得的权限；停用账户只计配置影响。 */
        void include(UserAccount user, List<PermissionRole> held, Set<String> enabledCodes) {
            accounts++;
            digest.add("account");
            digest.add(user.userId());
            digest.add(user.status());
            digest.add(user.eligibilityVersion());
            // 两种授权分步进行时，范围已变化的账户不能复用旧角色确认。撤权保留的版本可识别往返变化。
            digest.add(warehouseScopes.revision(user.userId()));
            if (user.status() == AccountStatus.NORMAL && !enabledCodes.isEmpty()) {
                var added = new TreeSet<>(enabledCodes);
                for (var role : held) {
                    if (role.enabled()) {
                        configured.permissionsOf(role.id()).stream().filter(PermissionDefinition::enabled)
                                .forEach(item -> added.remove(item.code()));
                    }
                }
                digest.add(added);
                if (!added.isEmpty()) {
                    effective++;
                }
            }
        }

        /** 每个角色的成员集合独立比对，不能用相同总数替代。 */
        Map<Long, String> members() {
            var result = new HashMap<Long, String>();
            hashes.forEach((id, hash) -> result.put(id, hash.finish()));
            return Map.copyOf(result);
        }
    }

    /** 长度前缀分隔每个字段。只散列后端事实，不接收客户端的权限或成员列表。 */
    static final class Digest {
        private final MessageDigest digest;

        /** Java 17 必须支持 SHA-256。 */
        Digest() {
            try {
                digest = MessageDigest.getInstance("SHA-256");
            } catch (NoSuchAlgorithmException failure) {
                throw new IllegalStateException(failure);
            }
        }

        /** 编码集合由调用方按稳定顺序提供。 */
        void add(Object value) {
            var text = value.toString();
            digest.update((text.length() + ":" + text).getBytes(StandardCharsets.UTF_8));
        }

        /** 只在全部事实收齐后调用一次。 */
        String finish() {
            return HexFormat.of().formatHex(digest.digest());
        }
    }
}
