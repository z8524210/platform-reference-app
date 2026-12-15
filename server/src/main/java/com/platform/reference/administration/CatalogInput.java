package com.platform.reference.administration;

import com.platform.core.exception.CoreErrorCode;
import com.platform.core.exception.CoreException;
import com.platform.reference.administration.AdministrationDtos.StrictInput;

/** 商品、仓库与组织共用的资料边界，浏览器只提交可编辑字段和读到的版本。 */
public final class CatalogInput {
    private CatalogInput() {}

    /** 启停必须显式给出新状态，不能将缺失值当作停用。 */
    public record Status(Long version, Boolean enabled) implements StrictInput {
        /** 拒绝缺失状态或版本，旧版本由各业务在实际写入时判断。 */
        public Status {
            positive(version);
            required(enabled);
        }
    }

    /** 写动作只回告标识与当前版本，完整资料需另外取得查询权限。 */
    public record Saved(String id, long version) {
        /** 标识以十进制字符串传输，防止前端丢失长整型精度。 */
        public Saved(long id, long version) {
            this(Long.toString(id), version);
        }
    }

    /** 必填标量不能隐式套用零值或默认状态。 */
    public static <T> T required(T value) {
        if (value == null) {
            throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT,
                    "请填写必填项");
        }
        return value;
    }

    /** 业务主键和版本从 1 起，不允许负数或零。 */
    public static long positive(Long value) {
        if (required(value) <= 0) {
            throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT,
                    "标识和版本必须为正整数");
        }
        return value;
    }

    /** 外部关联标识只接受正数的标准十进制表示。 */
    public static long id(String value) {
        if (!required(value).matches("[1-9][0-9]{0,18}")) {
            throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT,
                    "关联标识必须为有效的正十进制整数");
        }
        try {
            return Long.parseLong(value);
        } catch (NumberFormatException overflow) {
            throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT,
                    "关联标识必须为有效的正十进制整数");
        }
    }

    /** 大小写有别，创建之后固定，与公开组织编码规则一致。 */
    public static String code(String value) {
        if (!required(value).matches("[A-Za-z0-9][A-Za-z0-9_.-]{0,79}")) {
            throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT,
                    "编码须为1至80位，以字母或数字开头，仅允许英文字母、数字、下划线、点和短横线");
        }
        return value;
    }

    /** 以 Unicode 码点匹配 utf8mb4 长度，不静默截短、裁去空白或接受非法代理项。 */
    public static String text(String value, int limit, String field) {
        if (required(value).isBlank() || !value.equals(value.strip())
                || value.codePointCount(0, value.length()) > limit
                || value.codePoints().anyMatch(c -> c >= Character.MIN_SURROGATE && c <= Character.MAX_SURROGATE)) {
            throw CoreException.withPublicMessage(CoreErrorCode.INVALID_ARGUMENT,
                    field + "须为1至" + limit + "个有效字符，且首尾不能有空白");
        }
        return value;
    }

    /** 可选地址或说明以 null 清空，有内容时沿用必填文本规则。 */
    public static String optional(String value, int limit, String field) {
        return value == null ? null : text(value, limit, field);
    }

    /** 搜索允许不输入关键词，非空条件按普通文本查找。 */
    public static String keyword(String value) {
        return value == null || value.isBlank() ? null : text(value.strip(), 120, "关键词");
    }
}
