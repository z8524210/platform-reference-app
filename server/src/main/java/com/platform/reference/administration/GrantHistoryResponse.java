package com.platform.reference.administration;

import java.time.DateTimeException;
import java.time.LocalDate;
import java.util.List;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.reference.iam.authorization.GrantHistoryFilter;
import com.platform.reference.iam.authorization.GrantOperations;
import com.platform.reference.iam.authorization.GrantOperations.CurrentUser;
import com.platform.reference.iam.authorization.GrantOperations.HistoryItem;
import jakarta.servlet.http.HttpServletRequest;

import static com.platform.reference.administration.GrantProtocol.*;

/**
 * 查询回显仅含已验证的条件与请求位置。快速模式带首读或续读标记，精确模式带十进制页号、
 * 总量和总页数；无效页返回新总量，不暗中改查其他页。人员缺省与明确空数组沿用原协议。
 */
@JsonInclude(JsonInclude.Include.NON_NULL)
record GrantHistoryResponse(String mode, String from, String to, PermissionAction action,
                            String position, String page, List<HistoryItem> items, boolean hasNext,
                            List<CurrentUser> currentUsers, String total, String totalPages, Boolean outOfRange,
                            String view) {

    /** 先核对互斥参数与头，拒绝续页请求在代理丢头后悄悄变为首页。 */
    static GrantHistoryResponse search(HttpServletRequest request, GrantOperations operations) {
        String mode = request.getParameter("mode");
        String position = request.getParameter("position");
        String page = request.getParameter("page");
        String after = request.getHeader(AFTER);
        String from = request.getParameter("from");
        String to = request.getParameter("to");
        String view = request.getHeader(VIEW);
        var filter = new GrantHistoryFilter(date(from), date(to), actionOf(request.getParameter("action")));
        boolean directory = request.getHeader(DIRECTORY) != null;
        if ("fast".equals(mode) && page == null && (after == null ? "first" : "after").equals(position)) {
            var result = operations.history(filter, after, directory);
            return new GrantHistoryResponse(mode, from, to, filter.action(), position, null, result.items(),
                    result.hasNext(), result.currentUsers(), null, null, null, view);
        }
        if (!"exact".equals(mode) || after != null || position != null || page == null
                || !page.matches("[1-9][0-9]{0,17}")) {
            throw invalid();
        }
        long number = Long.parseLong(page);
        var counted = operations.countHistory(filter, number, directory);
        var result = counted.page();
        long pages = counted.pages();
        return new GrantHistoryResponse(mode, from, to, filter.action(), null, page, result.items(), result.hasNext(),
                result.currentUsers(), Long.toString(counted.total()), Long.toString(pages),
                counted.outOfRange(number), view);
    }

    /** 部署地日历日，不允许宽松转换、相对日或时区偏移。 */
    private static LocalDate date(String value) {
        if (value == null) {
            return null;
        }
        try {
            if (!value.matches("[0-9]{4}-[0-9]{2}-[0-9]{2}")) {
                throw invalid();
            }
            return LocalDate.parse(value);
        } catch (DateTimeException invalidDate) {
            throw invalid();
        }
    }

    /** 校验原八向动作白名单；Permission 中的其他管理动作不是流水方向。 */
    private static PermissionAction actionOf(String value) {
        if (value == null) {
            return null;
        }
        try {
            var action = PermissionAction.valueOf(value);
            expanding(action);
            return action;
        } catch (IllegalArgumentException invalidAction) {
            throw invalid();
        }
    }

    /** 不记录查询参数、回执或人员资料。 */
    @Override public String toString() {
        return "GrantHistoryResponse[redacted]";
    }
}
