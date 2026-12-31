package com.platform.reference.administration;

import java.util.List;
import java.util.Map;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.ObjectReader;
import com.platform.reference.iam.auth.CatalogRequest;
import com.platform.reference.iam.authorization.GrantOperations.CurrentUser;
import com.platform.reference.iam.authorization.GrantOperations.HistoryItem;
import com.platform.reference.iam.authorization.GrantOperations.Receipt;
import com.platform.reference.iam.authorization.GrantOperations.Review;
import com.platform.reference.iam.authorization.GrantOperations;
import com.platform.reference.iam.authorization.GrantService.Target;
import com.platform.reference.iam.authorization.GrantService;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.web.bind.annotation.*;

import static com.platform.reference.administration.GrantProtocol.*;

/** 八个授权方向的版本化入口。读取、登记、执行、查证与明确停止彼此独立，不代客户端重放。 */
@RestController
@RequestMapping(name = CatalogRequest.MANAGEMENT, path = GrantProtocol.ROOT)
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
final class GrantOperationController {
    private static final String ROLE = "/roles/{roleId}/status";
    private static final String PERMISSION = "/permissions/{permissionId}/status";
    private static final String BINDING = "/roles/{roleId}/permissions/{permissionId}";
    private static final String ASSIGNMENT = "/users/{subjectId}/roles/{roleId}";
    private final GrantOperations operations;
    private final ObjectReader reader;

    /** 沿用管理请求锁内的可信在线身份与原确认事务。 */
    GrantOperationController(GrantOperations operations, ObjectMapper mapper) {
        this.operations = operations;
        this.reader = mapper.reader();
    }

    /** 正向读取必须成功算出原预览，包括无需额外风险输入的普通授权。 */
    @GetMapping({ROLE + "/impact", PERMISSION + "/impact", BINDING + "/impact", ASSIGNMENT + "/impact"})
    Review impact(@PathVariable Map<String, String> variables) {
        return operations.review(route(variables, true));
    }

    /** 收权独立办理，不能从可选影响缺证推导允许或拒绝。 */
    @GetMapping({ROLE + "/withdrawal", PERMISSION + "/withdrawal", BINDING + "/withdrawal", ASSIGNMENT + "/withdrawal"})
    Review withdrawal(@PathVariable Map<String, String> variables) {
        return operations.review(route(variables, false));
    }

    /** 登记不收答案、不执行业务。方向必须匹配期望的状态或关系。 */
    @PostMapping("/operations")
    GrantOperations.Registration register(HttpServletRequest request) {
        var node = body(reader, request);
        fields(node, "registrationKey", "action", "target", "expected", "kind", "fingerprint", "predecessor");
        var target = target(node);
        boolean expected = flag(node, "expected");
        if (expected != expanding(target.action())) {
            throw invalid();
        }
        var kind = kind(node);
        String fingerprint = text(node, "fingerprint", true);
        if (!expected && (kind != GrantService.Kind.NONE || fingerprint != null)) {
            throw invalid();
        }
        return operations.register(target, kind, fingerprint, text(node, "predecessor", false),
                text(node, "registrationKey", false));
    }

    /** 正向关系不收状态，状态入口由目标布尔区分恢复和停用。 */
    @PutMapping({ROLE, PERMISSION, BINDING, ASSIGNMENT})
    Receipt save(@PathVariable Map<String, String> variables, HttpServletRequest request) {
        var node = body(reader, request);
        if (variables.size() == 2) {
            return execute(request, route(variables, true), node);
        }
        fields(node, "enabled", "confirmation");
        boolean enabled = flag(node, "enabled");
        if (!enabled && node.has("confirmation")) {
            throw invalid();
        }
        return execute(request, route(variables, enabled), node.get("confirmation"));
    }

    /** DELETE 必须无体。撤销不暗中恢复失效的账户或角色。 */
    @DeleteMapping({BINDING, ASSIGNMENT})
    Receipt remove(@PathVariable Map<String, String> variables, HttpServletRequest request) {
        empty(request);
        return execute(request, route(variables, false), null);
    }

    /** 即时核对本次答案后才能受理，真正写入前由原服务重新生成所需确认。 */
    private Receipt execute(HttpServletRequest request, Target target, JsonNode confirmation) {
        String fingerprint = null;
        String answer = null;
        if (confirmation != null && !confirmation.isNull()) {
            fields(confirmation, "fingerprint", "answer");
            fingerprint = text(confirmation, "fingerprint", false);
            answer = text(confirmation, "answer", false);
        }
        return operations.execute(target, request.getHeader(OPERATION), request.getHeader(PROOF), fingerprint, answer);
    }

    /** 仅由本人凭本号或原登记键之一核对，不把当前关系当作本次回执。 */
    @GetMapping("/operations/result")
    Receipt result(HttpServletRequest request) {
        return operations.result(request.getHeader(OPERATION), request.getHeader(REGISTRATION));
    }

    /** 无号找回不提供总数，不开放跨用户检索。 */
    @GetMapping("/operations/recent")
    List<Receipt> recent(HttpServletRequest request) {
        String page = request.getParameter("pageNumber");
        if (page != null && !page.matches("[1-9][0-9]{0,7}")) {
            throw invalid();
        }
        return operations.recent(filter(request, true), page == null ? 1 : Integer.parseInt(page));
    }

    /**
     * 原快速列表。当前人员仅在协商目录时提供。旧请求省略视图和位置两个字段。
     * 后面仍有可见项不表示可以越过第 50 页。
     */
    @JsonInclude(JsonInclude.Include.NON_NULL)
    record HistoryReply(List<HistoryItem> items, boolean hasNext, List<CurrentUser> currentUsers,
                        String view, String position) {
        /** 禁止在对象诊断中输出办理号、目标快照或员工资料。 */
        @Override public String toString() { return "HistoryReply[redacted]"; }
    }

    /** 原恢复首读不附加筛选。待核视图只返回仍在办理中的申请。 */
    @GetMapping(name = CatalogRequest.HISTORY, path = "/operations/history")
    HistoryReply history(HttpServletRequest request) {
        String view = request.getHeader(VIEW);
        String after = request.getHeader(AFTER);
        boolean directory = request.getHeader(DIRECTORY) != null;
        var page = "pending".equals(view) ? operations.pending(after, directory) : operations.history(after, directory);
        // 代理遗漏续页头且出现新登记时，首页不一定包含原尾项。协商后显式回显实际位置。
        String position = after == null ? "first" : "after";
        return new HistoryReply(page.items(), page.hasNext(), page.currentUsers(), view, view == null ? null : position);
    }

    /** 按登记日和动作查阅；与无条件恢复首读保持独立，定位值只走专用头。 */
    @GetMapping(name = CatalogRequest.HISTORY, path = "/operations/search")
    GrantHistoryResponse search(HttpServletRequest request) {
        empty(request);
        return GrantHistoryResponse.search(request, operations);
    }

    /** 停办前必须重新定位活动项。标准单管理员模式只处理本人。 */
    @GetMapping("/operations/active")
    GrantOperations.Active active(HttpServletRequest request) {
        return operations.active(filter(request, false));
    }

    /** 停止只针对本人查验过的原号与状态，不允许按资源批量清除。 */
    @PostMapping("/operations/seal")
    Receipt seal(HttpServletRequest request) {
        var node = body(reader, request);
        fields(node, "action", "target", "operationId", "state", "credential", "reason");
        return operations.seal(target(node), text(node, "operationId", false), text(node, "state", false),
                text(node, "credential", false), text(node, "reason", false));
    }
}
