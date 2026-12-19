import { malformed, role, validId } from "./administration.ts";
import { object } from "./feedback.ts";
import { permissionList } from "./permissionDirectory.ts";
import { directoryConflict, queryRemoval, type RolePermissionBinding } from "./rolePermissions.ts";

export const unknownAccountImpact = "尚未核实账户读取、编辑和保护变化，请由有权人员核对。";
export const unknownRemovalImpact = "尚未核实本次解除的影响，请由有权人员核对成员的其他角色。解除最后一项敏感配置可能降低账户保护。";
export const roleSuspensionNotice = "所有成员将失去此角色提供的权限，其他角色仍可能提供相同权限。原有分配、权限绑定和账户保护保留。";
const accountCodes = new Set(["user:directory:read", "user:read", "user:update"]);

/** 目录启停是全局变更，即使无法披露个别成员的影响，也必须说清绑定和保护规则。 */
export function permissionStatusNotice(enabling: boolean) {
  return enabling ? "使用该权限的角色中，符合条件的原有绑定将恢复生效。账户保护不变。"
    : "使用该权限的所有角色（包括系统管理员）都将暂停使用这项功能。原有绑定保留，账户保护不变。重新启用后，符合条件的原有授权将恢复生效。";
}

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

function validatedImpact(data: unknown, path: string) {
  if (!object(data) || !object(data.accountImpact)) throw malformed();
  const value = data.accountImpact;
  const { verified, direction, codes, protectionMayDecrease } = value;
  if (!matchesTarget(path, value) || typeof verified !== "boolean" || typeof protectionMayDecrease !== "boolean" ||
    !Array.isArray(codes) || !codes.every(code => accountCodes.has(code)) || new Set(codes).size !== codes.length ||
    (protectionMayDecrease && direction !== "REMOVE") || (!verified && (codes.length || protectionMayDecrease))) throw malformed();
  return { value, verified, direction, codes, protectionMayDecrease };
}

/** 影响接口只核实待解除项。角色和全部绑定另行重读，任何分歧都不能沿用抽屉中的旧提示。 */
export async function removalNotice(data: unknown, path: string, binding: RolePermissionBinding,
  read: (path: string) => Promise<unknown>) {
  const { value, verified, direction, codes, protectionMayDecrease } = validatedImpact(data, path);
  if (!verified) return unknownAccountImpact;
  const { role: selected, permission } = binding;
  if (direction !== "REMOVE" || selected.id !== value.roleId || permission.id !== value.permissionId ||
    (accountCodes.has(permission.code) ? codes.length !== 1 || codes[0] !== permission.code : codes.length !== 0) ||
    protectionMayDecrease !== permission.sensitive) throw malformed();
  const resource = "/admin/roles/" + selected.id;
  const [detail, rows] = await Promise.all([read(resource), read(resource + "/permissions")]);
  const current = role(detail);
  const bound = permissionList(rows);
  if (current.id !== selected.id || current.code !== selected.code || current.name !== selected.name ||
    current.enabled !== selected.enabled || current.protectedRole || selected.protectedRole ||
    !permission.delegable || bound.length !== binding.bound.length ||
    directoryConflict([...binding.bound, permission], { rows: bound, complete: true })) throw malformed();

  const notes = ["以下按本次读取的配置说明，办理后请复核实际权限。"];
  if (!permission.enabled) {
    notes.push("该权限已全局停用。解除绑定后，即使重新启用该权限，本角色也不再提供它。");
  } else {
    if (!current.enabled) notes.push("本角色已停用，以下说明按重新启用后的配置核对。");
    notes.push(permission.code === "user:update"
      ? "本角色不再提供修改资料权限。成员可能失去编辑能力，请核对其他角色是否仍提供修改和完整读取。"
      : queryRemoval(permission, bound) || "其他角色仍可能提供该权限。");
  }
  if (protectionMayDecrease) {
    const retained = bound.some(item => item.id !== permission.id && item.sensitive);
    notes.push(retained ? "本角色仍有敏感配置。只有解除最后一项敏感配置才可能降低账户保护。"
      : "解除最后一项敏感配置可能降低账户保护，请按成员核实。");
  }
  return notes.join("\n");
}

/** 仅说明本次配置。既不推算员工在其他角色的资格，也不改变敏感确认等级。 */
export function accountNotice(data: unknown, path: string): string {
  const { value, verified, direction, codes, protectionMayDecrease } = validatedImpact(data, path);
  if (!verified) return unknownAccountImpact;
  if (!codes.length && !protectionMayDecrease) return "";
  if (direction === "SUSPEND" && value.permissionId !== null) {
    return codes.includes("user:update") ? "停用期间，所有角色都无法通过用户管理编辑账户资料。" : "";
  }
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
  if (direction === "RESTORE") tips.push("原有关系可能恢复生效，请核实原凭据和有效会话。");
  if (direction === "GRANT") tips.push("符合条件时已有会话也可能获得新权限。");
  return (removing ? direction === "REMOVE" ? "本次移除涉及" : "本次停用涉及"
    : direction === "GRANT" ? "本次授予涉及" : "本次恢复涉及") + "以下账户权限变化。" + tips.join("");
}
