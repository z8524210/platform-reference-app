package com.platform.reference.iam.authorization;

import java.time.LocalDate;
import java.util.List;

import com.platform.capability.permission.api.enums.PermissionAction;

import static com.platform.reference.iam.authorization.GrantResource.invalid;

/**
 * 本人查阅范围。按部署地的登记日取含首尾的区间，空字段表示不限。动作只缩小原授权。
 * @param from 首个登记日，可空
 * @param to 最后登记日，可空
 * @param action 本次办理方向，可空
 */
public record GrantHistoryFilter(LocalDate from, LocalDate to, PermissionAction action) {
    static final GrantHistoryFilter ALL = new GrantHistoryFilter(null, null, null);

    /** 仅允许主库 DATETIME 的日历范围及原办理协议的八个方向。 */
    public GrantHistoryFilter {
        if (outside(from) || outside(to) || from != null && to != null && from.isAfter(to)) {
            throw invalid();
        }
        if (action != null) {
            GrantOperationAccess.requiredAction(action);
        }
    }

    /** 日期按部署地日历比较，不随浏览器时区移动。 */
    private static boolean outside(LocalDate date) {
        return date != null && (date.getYear() < 1000 || date.getYear() > 9999);
    }

    /** 无可见动作时不读取目标。 */
    List<PermissionAction> allowed(GrantHistoryAccess access) {
        if (action == null) {
            return access.actions();
        }
        return access.actions().contains(action) ? List.of(action) : List.of();
    }

    /** 续页定位必须仍在本次查阅范围。 */
    boolean matches(GrantOperationStore.Entry row) {
        LocalDate date = row.created().toLocalDate();
        return (action == null || row.target().action() == action)
                && (from == null || !date.isBefore(from)) && (to == null || !date.isAfter(to));
    }
}
