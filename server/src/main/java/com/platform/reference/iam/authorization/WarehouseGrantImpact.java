package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import com.platform.capability.permission.api.enums.PermissionAction;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static com.platform.reference.iam.authorization.WarehouseScopeService.Mode;

/** 按账户合并有效来源。个人角色变更说明操作影响，共享变更只展示统计，不下发成员、仓库或角色明细。 */
final class WarehouseGrantImpact {
    static final String UNKNOWN = "仓库资格影响尚需由有权核对成员、权限和仓库范围的管理员核对。";
    private final boolean checkCreation;
    private final List<Coverage> actions = new ArrayList<>();
    private long gained;
    private long lost;
    private long kept;
    private long absent;

    /** 只核对本次可能改变的动作，避免把其他业务权限计入人数。 */
    WarehouseGrantImpact(Set<String> codes) {
        checkCreation = codes.contains(WAREHOUSE_READ) || codes.contains(WAREHOUSE_CREATE);
        if (codes.contains(WAREHOUSE_READ)) {
            actions.add(new Coverage(WAREHOUSE_READ, "查看"));
        }
        if (codes.contains(WAREHOUSE_UPDATE)) {
            actions.add(new Coverage(WAREHOUSE_UPDATE, "修改"));
        }
        if (codes.contains(WAREHOUSE_STATUS)) {
            actions.add(new Coverage(WAREHOUSE_STATUS, "启停"));
        }
    }

    /** 仅处理本轮已接入的仓库业务。 */
    static boolean relevant(Set<String> codes) {
        return codes.contains(WAREHOUSE_READ) || codes.contains(WAREHOUSE_CREATE)
                || codes.contains(WAREHOUSE_UPDATE) || codes.contains(WAREHOUSE_STATUS);
    }

    /** 动作集合来自所有有效角色。停用账户的实际动作集合为空。 */
    void include(WarehouseScopeStore.Revision scope, Set<String> before, Set<String> after) {
        for (var action : actions) {
            action.include(scope, before, after);
        }
        Mode read = scope.read();
        boolean had = eligible(read, before);
        boolean has = eligible(read, after);
        if (had && has) {
            kept++;
        } else if (had) {
            lost++;
        } else if (has) {
            gained++;
        } else {
            absent++;
        }
    }

    /** 只评估授权条件，业务组织在实际建档时另行校验。 */
    private static boolean eligible(Mode read, Set<String> codes) {
        return read == Mode.ALL && codes.contains(WAREHOUSE_READ) && codes.contains(WAREHOUSE_CREATE);
    }

    /** 仅在调用方已核实角色、有效动作及个人范围时描述复岗结果。查询入口与维护动作分别授权。 */
    static String describeRestoration(WarehouseScopeStore.Revision scope, Set<String> codes) {
        boolean read = codes.contains(WAREHOUSE_READ);
        boolean create = eligible(scope.read(), codes);
        var maintenance = new ArrayList<String>();
        if (codes.contains(WAREHOUSE_UPDATE)) {
            maintenance.add("修改");
        }
        if (codes.contains(WAREHOUSE_STATUS)) {
            maintenance.add("启停");
        }
        if (read && scope.read() != Mode.NONE && !create && maintenance.isEmpty()) {
            return "恢复后，该账户只能查看" + range(scope.read()) + "，不能新增、修改或启停仓库。";
        }
        var facts = new ArrayList<String>();
        if (!read) {
            facts.add("缺少仓库查询权限，无法进入仓库管理。");
        } else if (scope.read() == Mode.NONE) {
            facts.add("可以进入仓库管理，但没有可查看的仓库。");
        } else {
            facts.add("可查看" + range(scope.read()) + "。");
        }
        if (create) {
            facts.add("具备新增仓库资格，实际新增时仍须选择有效组织。");
        } else if (codes.contains(WAREHOUSE_CREATE)) {
            facts.add("未同时具备查询权限和全部仓库查看范围，不能新增仓库。");
        }
        if (!maintenance.isEmpty()) {
            String actions = String.join("和", maintenance);
            if (scope.write() == Mode.NONE) {
                facts.add("有" + actions + "仓库权限，但未分配维护范围，暂时无法" + actions + "任何仓库。");
            } else {
                facts.add((scope.write() == Mode.ALL ? "可" : "仅可") + actions + range(scope.write()) + "。");
            }
        }
        return "恢复后，该账户" + String.join("", facts);
    }

    /** 仅用于已分配的查看或维护范围，不列出仓库明细。 */
    private static String range(Mode mode) {
        return mode == Mode.ALL ? "全部仓库（含未来新增）" : "指定仓库";
    }

    /** 按办理对象选择表达方式。共享角色即使只有一位成员也应保留影响人数。 */
    String describe(PermissionAction operation) {
        if (operation != PermissionAction.REVOKE_ROLE && operation != PermissionAction.ASSIGN_ROLE) {
            return describe();
        }
        if (gained + lost + kept + absent != 1) {
            return UNKNOWN;
        }
        var lines = new ArrayList<String>();
        if (checkCreation && gained > 0) {
            lines.add("将获得新增仓库资格。实际新增时仍须选择有效组织。");
        } else if (checkCreation && lost > 0) {
            lines.add("将失去新增仓库资格。");
        }
        for (var action : actions) {
            lines.add(action.describePersonal(operation == PermissionAction.REVOKE_ROLE));
        }
        if (checkCreation && kept > 0) {
            lines.add("仍具备新增仓库资格。实际新增时仍须选择有效组织。");
        } else if (checkCreation && absent > 0) {
            lines.add("仍不具备新增仓库资格。");
        }
        return String.join(" ", lines);
    }

    /** 共享配置按动作统计实际人数，避免将资格变化误读为增减人员。 */
    String describe() {
        if (gained + lost + kept + absent == 0) {
            return "当前没有关联账户，仓库授权不变。";
        }
        var lines = new ArrayList<String>();
        if (checkCreation) {
            var changes = new ArrayList<String>();
            count(changes, "将获得新增仓库资格", gained);
            count(changes, "将失去新增仓库资格", lost);
            count(changes, "仍有新增仓库资格", kept);
            count(changes, "仍无新增仓库资格", absent);
            lines.add(String.join("，", changes) + "。");
            if (gained + kept > 0) {
                lines.add("实际新增时仍须选择有效组织。");
            }
        }
        boolean single = gained + kept + lost + absent == 1;
        actions.forEach(item -> lines.add(item.describe(single)));
        return String.join(" ", lines);
    }

    /** 不显示空统计项。 */
    private static void count(List<String> parts, String label, long value) {
        if (value > 0) {
            parts.add(value + " 个账户" + label);
        }
    }

    /** 动作仍生效和范围实际覆盖分别计数。即使未配置范围，重叠角色也可能继续提供同一动作。 */
    private static final class Coverage {
        private final String code;
        private final String label;
        private long added;
        private long removed;
        private long retained;
        private long all;
        private long specified;
        private long none;

        /** 每一个动作独立计数，不能将编辑资格当作启停资格。 */
        Coverage(String code, String label) {
            this.code = code;
            this.label = label;
        }

        /** 角色办理不会自动改动用户的资源范围。 */
        void include(WarehouseScopeStore.Revision scope, Set<String> before, Set<String> after) {
            if (!after.contains(code)) {
                if (before.contains(code)) {
                    removed++;
                }
                return;
            }
            if (before.contains(code)) {
                retained++;
            } else {
                added++;
            }
            Mode mode = WAREHOUSE_READ.equals(code) ? scope.read() : scope.write();
            switch (mode) {
                case ALL -> all++;
                case SPECIFIED -> specified++;
                case NONE -> none++;
            }
        }

        /** 个人解除后保留的权限来自其他角色。范围仅表示授权边界，不保证实际操作成功。 */
        String describePersonal(boolean revoking) {
            boolean read = WAREHOUSE_READ.equals(code);
            String permission = switch (code) {
                case WAREHOUSE_READ -> "仓库查询权限";
                case WAREHOUSE_UPDATE -> "修改仓库资料的权限";
                case WAREHOUSE_STATUS -> "启用或停用仓库的权限";
                default -> throw new IllegalStateException("未定义的仓库权限");
            };
            if (removed > 0) {
                return "将失去" + permission + (read ? "，无法再进入仓库管理。" : "。");
            }
            if (added == 0 && retained == 0) {
                return permission + "未生效。";
            }
            String source = revoking ? "其他角色仍提供" : "仍有";
            String effect = (added > 0 ? "将获得" : source) + permission;
            if (none > 0) {
                return effect + (read ? "，但没有可查看的仓库。" : "，但没有可维护的仓库。");
            }
            return effect + (all > 0 ? "，范围为全部仓库（含未来新增）。" : "，仅限指定仓库。");
        }

        /** 范围描述仅覆盖办理后仍持有该动作的正常账户。 */
        String describe(boolean single) {
            var parts = new ArrayList<String>();
            String permission = label + "仓库权限";
            count(parts, "将获得" + permission, added);
            count(parts, "将失去" + permission, removed);
            count(parts, "仍有" + permission, retained);
            if (parts.isEmpty()) {
                return "当前没有账户可通过此次变更获得" + permission + "。";
            }
            String result = String.join("，", parts) + "。";
            if (added + retained == 0) {
                return result;
            }
            String missing = "未分配" + (WAREHOUSE_READ.equals(code) ? "查看" : "维护")
                    + "范围，暂时无法" + label + "任何仓库";
            if (single && none == 1) {
                return result + "该账户尚" + missing + "。";
            }
            var scopes = new ArrayList<String>();
            count(scopes, "的范围为全部仓库（含未来新增）", all);
            count(scopes, "仅限指定仓库", specified);
            count(scopes, missing, none);
            return result + "获得或保留该权限的账户中，" + String.join("，", scopes) + "。";
        }
    }
}
