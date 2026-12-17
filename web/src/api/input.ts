import { AuthError } from "./feedback.ts";
import type { Profile } from "./administration.ts";

/** 对齐 Java Character.isWhitespace，保留不间断空格、窄不间断空格和 BOM。 */
export const strip = (value: string) =>
  value.replace(/^[\t-\r\u001c-\u0020\u1680\u2000-\u2006\u2008-\u200a\u2028\u2029\u205f\u3000]+|[\t-\r\u001c-\u0020\u1680\u2000-\u2006\u2008-\u200a\u2028\u2029\u205f\u3000]+$/gu, "");

function limit(value: string, label: string, maximum: number) {
  if ([...value].length > maximum) throw new AuthError(label + "不能超过" + maximum + "个字符。");
}

export function checkUsername(value: string) {
  const name = strip(value);
  if (!name) throw new AuthError("请输入用户名。");
  if (name.length < 3 || name.length > 32) throw new AuthError("用户名长度须为3至32个字符。");
  if (!/^[A-Za-z0-9]/.test(name)) throw new AuthError("用户名须以英文字母或数字开头。");
  if (!/^[A-Za-z0-9_.-]+$/.test(name)) throw new AuthError("用户名只能包含英文字母、数字、下划线、点或短横线。");
}

export function checkProfile(profile: Profile) {
  for (const key of ["nickname", "avatar", "phone", "email"] as const) checkProfileField(profile, key);
}

export function checkProfileField(profile: Profile, key: keyof Profile) {
  const [label, maximum] = ({
    nickname: ["昵称", 64], avatar: ["头像", 512], phone: ["联系电话", 32], email: ["邮箱", 254]
  } as const)[key];
  const value = strip(profile[key] ?? "");
  if (key === "nickname" && !value) throw new AuthError("请输入昵称。");
  limit(value, label, maximum);
  if (/[\p{Cc}\p{Cs}]/u.test(value)) throw new AuthError(label + "包含控制字符或无效编码。");
}

export const newPasswordHint = "默认至少 15 个字符，最多 1024 个 UTF-8 字节。实际要求以当前密码策略为准。";

/** 只核对新密码的固定传输边界，原密码与可替换的强度策略由服务端处理。 */
export function checkNewPassword(value: string) {
  if (!value) throw new AuthError("请输入新密码。");
  if (value.length > 1024 || new TextEncoder().encode(value).length > 1024) {
    throw new AuthError("新密码不能超过1024个 UTF-8 字节。");
  }
  if (/[\0\p{Cs}]/u.test(value)) throw new AuthError("新密码包含不支持的字符或无效编码。");
}

export function checkRole(name: string, description: string, code?: string) {
  checkRoleName(name);
  if (code !== undefined) checkRoleCode(code);
  checkRoleDescription(description);
}

export function checkRoleCode(code: string) {
  if (!code) throw new AuthError("请输入角色编码。");
  if (code.length > 80) throw new AuthError("角色编码不能超过80个字符。");
  if (!/^[a-z][a-z0-9_-]*$/.test(code)) {
    throw new AuthError("角色编码须以小写英文字母开头，只能包含小写英文字母、数字、下划线或短横线。");
  }
}

export function checkRoleName(name: string) {
  if (!strip(name)) throw new AuthError("请输入角色名称。");
  limit(strip(name), "角色名称", 120);
}

export function checkRoleDescription(description: string) {
  limit(description, "角色说明", 500);
}

export function catalogCode(input: string) {
  const value = strip(input);
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$/.test(value)) {
    throw new AuthError("编码须以英文字母或数字开头，可含英文字母、数字、下划线、点或短横线，最多80位。");
  }
  return value;
}

export function catalogText(input: string, label: string, maximum: number, optional = false) {
  const value = strip(input);
  if (!optional && !value) throw new AuthError("请输入" + label + "。");
  if (/\p{Cs}/u.test(value)) throw new AuthError(label + "包含无效编码。");
  limit(value, label, maximum);
  return value;
}
