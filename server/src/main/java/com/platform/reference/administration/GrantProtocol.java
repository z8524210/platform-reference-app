package com.platform.reference.administration;

import java.io.IOException;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.Set;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectReader;
import com.platform.capability.permission.api.enums.PermissionAction;
import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.iam.authorization.GrantOperationConflict;
import com.platform.reference.iam.authorization.GrantService;
import com.platform.reference.iam.authorization.GrantService.Target;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.MediaType;

import static com.platform.capability.permission.api.enums.PermissionAction.*;

/** 八个方向的封闭输入协议。路径和布尔值决定执行动作，调用方不能提供身份、范围或受影响成员。 */
final class GrantProtocol {
    static final String ROOT = "/api/admin/grants/v1";
    static final String OPERATION = "X-Grant-Operation";
    static final String REGISTRATION = "X-Grant-Registration";
    static final String AFTER = "X-Grant-After";
    static final String VIEW = "X-Grant-View";
    /** 仅表示希望辨认当前人员。旧服务会忽略此头，原有 X-Grant-* 仍严格封闭。 */
    static final String DIRECTORY = "X-Reference-Grant-Directory";
    static final String PROOF = "X-Grant-Proof";
    private static final Set<String> FILTER = Set.of("action", "subjectId", "roleId", "permissionId");
    private static final Set<String> SEARCH = Set.of("mode", "position", "page", "action", "from", "to");
    private static final int MAX_BODY = 8192;

    private GrantProtocol() {}

    /** 历史页可单独请求当前人员摘要。重复的头或同名参数不得被容器折叠成一个合法值。 */
    static void checkParameters(String path, HttpServletRequest request) {
        boolean search = path.equals(ROOT + "/operations/search") && "GET".equals(request.getMethod());
        boolean recent = path.equals(ROOT + "/operations/recent");
        boolean filter = recent || path.equals(ROOT + "/operations/active");
        for (var entry : request.getParameterMap().entrySet()) {
            String key = entry.getKey();
            if (entry.getValue().length != 1 || !(filter && FILTER.contains(key)
                    || recent && key.equals("pageNumber") || search && SEARCH.contains(key))) {
                throw invalid();
            }
        }
        boolean query = path.equals(ROOT + "/operations/result");
        boolean history = search || path.equals(ROOT + "/operations/history") && "GET".equals(request.getMethod());
        var views = Collections.list(request.getHeaders(VIEW));
        if (!views.isEmpty() && (!history || !(views.equals(List.of("retained"))
                || !search && views.equals(List.of("pending"))))) {
            throw invalid();
        }
        var preference = Collections.list(request.getHeaders(DIRECTORY));
        if (!preference.isEmpty() && (!history || !preference.equals(List.of("current")))) {
            throw invalid();
        }
        boolean execute = "PUT".equals(request.getMethod()) || "DELETE".equals(request.getMethod());
        for (String name : Collections.list(request.getHeaderNames())) {
            if (!name.regionMatches(true, 0, "X-Grant-", 0, 8)) {
                continue;
            }
            boolean accepted = (query || execute) && OPERATION.equalsIgnoreCase(name)
                    || execute && PROOF.equalsIgnoreCase(name) || query && REGISTRATION.equalsIgnoreCase(name)
                    || history && (AFTER.equalsIgnoreCase(name) || VIEW.equalsIgnoreCase(name));
            if (!accepted || Collections.list(request.getHeaders(name)).size() != 1) {
                throw invalid();
            }
        }
    }

    /** 读取有界 JSON，拒绝重复键、多段正文及类型强转。解析异常不回显原始报文。 */
    static JsonNode body(ObjectReader reader, HttpServletRequest request) {
        try {
            byte[] bytes = request.getInputStream().readNBytes(MAX_BODY + 1);
            if (bytes.length == 0) {
                return null;
            }
            if (bytes.length > MAX_BODY || request.getContentType() == null
                    || !MediaType.APPLICATION_JSON.includes(MediaType.parseMediaType(request.getContentType()))) {
                throw invalid();
            }
            JsonNode node = reader.with(DeserializationFeature.FAIL_ON_READING_DUP_TREE_KEY)
                    .with(DeserializationFeature.FAIL_ON_TRAILING_TOKENS).readTree(bytes);
            if (node == null || !node.isObject()) {
                throw invalid();
            }
            return node;
        } catch (IOException | IllegalArgumentException failure) {
            throw invalid();
        }
    }

    /** 反向关系写拒绝所有正文，含无长度的分块上传。 */
    static void empty(HttpServletRequest request) {
        try {
            if (request.getContentLengthLong() > 0 || request.getInputStream().read() != -1) {
                throw invalid();
            }
        } catch (IOException failure) {
            throw invalid();
        }
    }

    /** 按具体步骤限制字段。是否必填由类型读取处检查。 */
    static void fields(JsonNode node, String... fields) {
        if (node == null || !node.isObject()) {
            throw invalid();
        }
        var allowed = Set.of(fields);
        node.fieldNames().forEachRemaining(name -> {
            if (!allowed.contains(name)) {
                throw invalid();
            }
        });
    }

    /** 不把数字、布尔或空字符串当作有效凭据。 */
    static String text(JsonNode node, String key, boolean optional) {
        var value = node.get(key);
        if (optional && (value == null || value.isNull())) {
            return null;
        }
        if (value == null || !value.isTextual() || value.textValue().isEmpty()) {
            throw invalid();
        }
        return value.textValue();
    }

    /** 状态字段只接受真正的 JSON 布尔。 */
    static boolean flag(JsonNode node, String key) {
        if (!node.path(key).isBoolean()) {
            throw invalid();
        }
        return node.get(key).booleanValue();
    }

    /** 传输层业务标识必须是正 Long 的规范形式，不接受符号、前导零或浮点数。 */
    private static Long id(String value) {
        if (value == null) {
            return null;
        }
        if (!value.matches("[1-9][0-9]{0,18}")) {
            throw invalid();
        }
        try {
            return Long.parseLong(value);
        } catch (NumberFormatException overflow) {
            throw invalid();
        }
    }

    /** 只有本人最近记录允许省略目标。动作、目标和方向三者必须一致。 */
    static Target filter(HttpServletRequest request, boolean optional) {
        if (optional && FILTER.stream().noneMatch(key -> request.getParameter(key) != null)) {
            return null;
        }
        return target(request.getParameter("action"), request.getParameter("subjectId"),
                request.getParameter("roleId"), request.getParameter("permissionId"));
    }

    /** 把登记和封存参数收敛成相同的资源键。 */
    static Target target(JsonNode body) {
        var target = body.get("target");
        fields(target, "subjectId", "roleId", "permissionId");
        return target(text(body, "action", false), text(target, "subjectId", true),
                text(target, "roleId", true), text(target, "permissionId", true));
    }

    /** 原始路径匹配由 Spring 完成，不能以字符串后缀猜测方向。 */
    static Target route(Map<String, String> variables, boolean forward) {
        Long subject = id(variables.get("subjectId"));
        Long role = id(variables.get("roleId"));
        Long permission = id(variables.get("permissionId"));
        if (role != null && permission != null && subject == null) {
            return new Target(forward ? BIND_PERMISSION : UNBIND_PERMISSION, null, role, permission);
        }
        if (subject != null && role != null && permission == null) {
            return new Target(forward ? ASSIGN_ROLE : REVOKE_ROLE, subject, role, null);
        }
        if (subject == null && role != null) {
            return new Target(forward ? ENABLE_ROLE : DISABLE_ROLE, null, role, null);
        }
        if (subject == null && permission != null) {
            return new Target(forward ? ENABLE_PERMISSION : DISABLE_PERMISSION, null, null, permission);
        }
        throw invalid();
    }

    /** 防止方向正确而动作和路径不符，或多报、漏报某一目标。 */
    private static Target target(String action, String subject, String role, String permission) {
        var variables = new java.util.HashMap<String, String>();
        variables.put("subjectId", subject);
        variables.put("roleId", role);
        variables.put("permissionId", permission);
        var forward = route(variables, true);
        if (forward.action().name().equals(action)) {
            return forward;
        }
        var reverse = route(variables, false);
        if (!reverse.action().name().equals(action)) {
            throw invalid();
        }
        return reverse;
    }

    /** 预期状态也适用于关系是否应存在。 */
    static boolean expanding(PermissionAction action) {
        return switch (action) {
            case ASSIGN_ROLE, BIND_PERMISSION, ENABLE_ROLE, ENABLE_PERMISSION -> true;
            case REVOKE_ROLE, UNBIND_PERMISSION, DISABLE_ROLE, DISABLE_PERMISSION -> false;
            default -> throw invalid();
        };
    }

    /** 只接受原四类确认。 */
    static GrantService.Kind kind(JsonNode input) {
        try {
            return GrantService.Kind.valueOf(text(input, "kind", false));
        } catch (IllegalArgumentException failure) {
            throw invalid();
        }
    }

    /** 不披露操作记录的存在性。 */
    static CoreException invalid() {
        return new CoreException(CoreErrorCode.INVALID_ARGUMENT);
    }

    /** 未升级的客户端必须停止重试并切换到匹配的协议。 */
    static GrantOperationConflict required() {
        return new GrantOperationConflict("REFERENCE_GRANT_PROTOCOL_REQUIRED", "授权办理方式已更新，请使用配套版本重新核对。");
    }
}
