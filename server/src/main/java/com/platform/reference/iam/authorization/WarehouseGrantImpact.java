package com.platform.reference.iam.authorization;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;

import static com.platform.reference.iam.authorization.ManagementPermissions.*;
import static com.platform.reference.iam.authorization.WarehouseScopeService.Mode;

/** 单次办理的仓库授权统计。按账户合并启用来源，只展示人数，不下发成员、仓库或角色明细。 */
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
            actions.add(new Coverage(WAREHOUSE_UPDATE, "维护中的编辑"));
        }
        if (codes.contains(WAREHOUSE_STATUS)) {
            actions.add(new Coverage(WAREHOUSE_STATUS, "维护中的启停"));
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

    /** 单人也保留明确的变化方向，避免将解除某一关系误认为已完全撤权。 */
    String describe() {
        if (gained + lost + kept + absent == 0) {
            return "当前没有关联账户，仓库授权不变。";
        }
        var lines = new ArrayList<String>();
        if (checkCreation) {
            var changes = new ArrayList<String>();
            count(changes, "新增满足", gained);
            count(changes, "不再满足", lost);
            count(changes, "仍满足", kept);
            count(changes, "仍不满足", absent);
            lines.add("集中建档授权条件（查看、新增及全部仓库查看范围）：" + String.join("，", changes)
                    + "。实际建档还需选择有效组织。");
        }
        actions.forEach(item -> lines.add(item.describe()));
        return String.join(" ", lines);
    }

    /** 不显示空统计项。 */
    private static void count(List<String> parts, String label, long value) {
        if (value > 0) {
            parts.add(label + " " + value + " 人");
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

        /** 范围描述仅覆盖办理后仍持有该动作的正常账户。 */
        String describe() {
            var parts = new ArrayList<String>();
            count(parts, "新增", added);
            count(parts, "失去", removed);
            count(parts, "仍有效", retained);
            if (parts.isEmpty()) {
                return label + "动作未生效。";
            }
            var scopes = new ArrayList<String>();
            count(scopes, "覆盖全部仓库（含未来新增）", all);
            count(scopes, "覆盖指定仓库", specified);
            count(scopes, "没有相应仓库范围", none);
            return label + "动作：" + String.join("，", parts) + "。"
                    + (scopes.isEmpty() ? "" : "办理后" + String.join("，", scopes) + "。");
        }
    }
}
