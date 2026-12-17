import { malformed, validId } from "./administration.ts";
import { object } from "./feedback.ts";

export const unknownAccountImpact = "尚未核实账户读取、编辑和保护变化，请由有权人员核对。";
const accountCodes = new Set(["user:directory:read", "user:read", "user:update"]);

// 精确比对请求中的身份和变更方向。名称、角色标签和敏感标志均不能替代对象标识。
function matchesTarget(path: string, value: Record<string, unknown>) {
  const { subjectId: subject, roleId: role, permissionId: permission, direction } = value;
  if (![subject, role, permission].every(id => id === null || validId(id))) return false;
  if (subject && !role && !permission) {
    return direction === "RESTORE" && path === `/admin/users/${subject}/restore-impact`;
  }
  if (role && (subject || permission) && !(subject && permission)) {
    const relation = subject ? `/admin/users/${subject}/roles/${role}` : `/admin/roles/${role}/permissions/${permission}`;
    return direction === "GRANT" && path === relation || direction === "REMOVE" && path === relation + "/removal-impact";
  }
  if (subject || !!role === !!permission) return false;
  const target = role ? `/admin/roles/${role}` : `/admin/permissions/${permission}`;
  return direction === "RESTORE" && path === target + "/status" || direction === "SUSPEND" && path === target + "/disable-impact";
}

/** 仅说明本次配置。既不推算员工在其他角色的资格，也不改变敏感确认等级。 */
export function accountNotice(data: unknown, path: string): string {
  if (!object(data) || !object(data.accountImpact)) throw malformed();
  const value = data.accountImpact;
  const { verified, direction, codes, protectionMayDecrease } = value;
  if (!matchesTarget(path, value) || typeof verified !== "boolean" || typeof protectionMayDecrease !== "boolean" ||
    !Array.isArray(codes) || !codes.every(code => accountCodes.has(code)) || new Set(codes).size !== codes.length ||
    (protectionMayDecrease && direction !== "REMOVE") || (!verified && (codes.length || protectionMayDecrease))) throw malformed();
  if (!verified) return unknownAccountImpact;
  if (!codes.length && !protectionMayDecrease) return "";
  const removing = direction === "REMOVE" || direction === "SUSPEND";
  const tips = [];
  if (codes.includes("user:directory:read")) tips.push("全局账户目录含停用及系统账户。");
  if (codes.includes("user:read")) tips.push("全局完整资料含联系方式、旧列表和目录查询。");
  if (codes.includes("user:update")) tips.push("修改资料还需完整读取，仅有目录权不能编辑。");
  if (codes.includes("user:read") || codes.includes("user:update")) {
    tips.push(removing ? "可能失去编辑能力，请核对其他角色是否仍提供相应权限。"
      : "跨角色合并完整读取与修改后，可能立即获得对合格目标的编辑能力。");
  }
  if (protectionMayDecrease) tips.push("解除最后一项敏感配置可能降低账户保护。");
  if (direction === "SUSPEND") tips.push("停用保留绑定，已有的敏感配置仍受保护。");
  if (direction === "RESTORE") tips.push("原有关系可能恢复生效，请核实原凭据和有效会话。");
  if (direction === "GRANT") tips.push("符合条件时已有会话也可能获得新权限。");
  return (removing ? direction === "REMOVE" ? "本次移除涉及" : "本次停用涉及"
    : direction === "GRANT" ? "本次授予涉及" : "本次恢复涉及") + "以下账户权限变化。" + tips.join("");
}
