package com.platform.reference.administration;

import java.util.List;

import com.fasterxml.jackson.annotation.JsonUnwrapped;
import com.fasterxml.jackson.databind.JsonNode;
import com.platform.capability.permission.api.error.PermissionErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.framework.log.RequestTrace;
import com.platform.framework.web.ApiResult;
import com.platform.reference.administration.AdministrationDtos.StrictInput;
import com.platform.reference.iam.auth.CatalogRequest;
import com.platform.reference.iam.authorization.WarehouseScopeService.Mode;
import com.platform.reference.iam.authorization.WarehouseScopeService.Preview;
import com.platform.reference.iam.authorization.WarehouseScopeService.Range;
import com.platform.reference.iam.authorization.WarehouseScopeService.View;
import com.platform.reference.iam.authorization.WarehouseScopeService;
import org.springframework.boot.autoconfigure.condition.ConditionalOnWebApplication;
import org.springframework.http.CacheControl;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.*;

/** 用户管理页的仓库范围配置。路径只指定被授权人，操作者必须来自当前可信上下文。 */
@RestController
@RequestMapping(name = CatalogRequest.MANAGEMENT, path = "/api/admin/users/{id}/warehouse-scope")
@ConditionalOnWebApplication(type = ConditionalOnWebApplication.Type.SERVLET)
class WarehouseScopeController {
    private final WarehouseScopeService scopes;

    /** 所有分支由同一个服务核对当前委派资格。 */
    WarehouseScopeController(WarehouseScopeService scopes) {
        this.scopes = scopes;
    }

    /** 仓库标识须为十进制字符串，防止经过浏览器浮点转换的编号误配给其他仓库。 */
    record Selection(Mode mode, List<JsonNode> warehouseIds) implements StrictInput {}

    /** 转换前拒绝隐式数字转字符串。集合包含关系由同一服务统一核对。 */
    private static Range range(Selection selection) {
        if (selection == null || selection.warehouseIds() == null
                || selection.warehouseIds().stream().anyMatch(id -> id == null || !id.isTextual())) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        return new Range(selection.mode(), selection.warehouseIds().stream().map(JsonNode::textValue).toList());
    }

    /** 预览只接受目标模式、明确的仓库集合及页面原版本。 */
    record Proposal(Selection read, Selection write, JsonNode version) implements StrictInput {}

    /** 兼容保留原范围字段，增加已经核对的账户标识。 */
    record CurrentScope(String subjectId, @JsonUnwrapped View view) {}

    /** 回显本次通过校验的双范围及原版本，保留请求中的仓库顺序。 */
    record ReviewedScope(Range read, Range write, String version) {}

    /** 原风险字段仍放在顶层，附带可与当前窗口逐项比对的目标和提案。 */
    record ScopeImpact(String subjectId, ReviewedScope proposal, @JsonUnwrapped Preview preview) {}

    /** 保存携带本次预览摘要。普通确认传 false，须勾选时传 true。 */
    record Save(Selection read, Selection write, JsonNode version, String fingerprint, JsonNode confirmed)
            implements StrictInput {}

    /** 明确拒绝旧的单范围报文。版本不允许经 JavaScript 数字舍入后传入。 */
    private static long version(JsonNode value) {
        if (value == null || !value.isTextual()) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        return "0".equals(value.textValue()) ? 0 : CatalogInput.id(value.textValue());
    }

    /** 单范围旧客户端和不完整报文均需刷新，不能从缺失项推断维护意图。 */
    @ExceptionHandler(HttpMessageNotReadableException.class)
    ResponseEntity<ApiResult<Void>> invalidRequest() {
        return ResponseEntity.badRequest().cacheControl(CacheControl.noStore())
                .body(new ApiResult<>("REFERENCE_SCOPE_INVALID",
                        "请刷新或升级页面后，同时提交查看范围和维护范围。", null,
                        RequestTrace.currentId()));
    }

    /** 返回目标范围及明确指定的仓库，ALL 不枚举仓库。 */
    @GetMapping
    CurrentScope current(@PathVariable long id) {
        return new CurrentScope(Long.toString(id), scopes.get(id));
    }

    /** 预览本身无副作用，使用请求体传递有界集合。 */
    @PostMapping(name = CatalogRequest.SHARED, path = "/impact")
    ScopeImpact impact(@PathVariable long id, @RequestBody Proposal input) {
        var read = range(input.read());
        var write = range(input.write());
        long version = version(input.version());
        var preview = scopes.preview(id, read, write, version);
        return new ScopeImpact(Long.toString(id), new ReviewedScope(read, write, Long.toString(version)), preview);
    }

    /** 仅已提交的真实变化返回 true，重复保存返回 false。 */
    @PutMapping
    boolean save(@PathVariable long id, @RequestBody Save input) {
        if (input.confirmed() == null || !input.confirmed().isBoolean()) {
            throw new CoreException(PermissionErrorCode.INVALID_INPUT);
        }
        return scopes.save(id, range(input.read()), range(input.write()), version(input.version()),
                input.fingerprint(), input.confirmed().booleanValue());
    }
}
