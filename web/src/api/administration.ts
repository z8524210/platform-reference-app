import { object } from "./access.ts";
import { AuthError } from "./auth.ts";

export interface Profile {
  nickname: string;
  avatar: string | null;
  phone: string | null;
  email: string | null;
}
export interface User {
  id: string;
  username: string;
  status: "NORMAL" | "DISABLED";
  profile: Profile;
  protectedAccount: boolean | null;
  actions: string[];
}
interface Entry {
  id: string;
  code: string;
  name: string;
  description: string | null;
  enabled: boolean;
}
export interface Role extends Entry { protectedRole: boolean }
export interface Permission extends Entry {
  delegable: boolean;
  sensitive: boolean;
  statusMutable: boolean;
  delegationMutable: boolean;
  protectionMutable: boolean;
}
export interface Page<T> { items: T[]; totalItems: number }
const malformed = () => new AuthError("服务响应格式异常，请核对前后端版本并重新读取。");
const validId = (id: unknown) => typeof id === "string" && /^[1-9]\d*$/.test(id);
const optionalText = (value: unknown) => value === null || typeof value === "string";
export function user(value: unknown): User {
  if (!object(value) || !validId(value.id) || typeof value.username !== "string" ||
      (value.status !== "NORMAL" && value.status !== "DISABLED") ||
      !(typeof value.protectedAccount === "boolean" || value.protectedAccount === null) ||
      !Array.isArray(value.actions) || !value.actions.every(action => typeof action === "string") ||
      !object(value.profile) || typeof value.profile.nickname !== "string" ||
      !optionalText(value.profile.avatar) || !optionalText(value.profile.phone) || !optionalText(value.profile.email)) throw malformed();
  return value as unknown as User;
}
function entry(value: unknown) {
  if (!object(value) || !validId(value.id) || typeof value.code !== "string" ||
      typeof value.name !== "string" || typeof value.enabled !== "boolean" ||
      !optionalText(value.description)) throw malformed();
  return value;
}
export function role(value: unknown): Role {
  if (typeof entry(value).protectedRole !== "boolean") throw malformed();
  return value as Role;
}
export function permission(value: unknown): Permission {
  const item = entry(value);
  if (["delegable", "sensitive", "statusMutable", "delegationMutable", "protectionMutable"]
      .some(key => typeof item[key] !== "boolean")) throw malformed();
  return value as Permission;
}
export function items<T>(value: unknown, decode: (row: unknown) => T): T[] {
  if (!Array.isArray(value)) throw malformed();
  return value.map(decode);
}
export function page<T>(value: unknown, decode: (row: unknown) => T): Page<T> {
  if (!object(value) || typeof value.totalItems !== "number" ||
      !Number.isSafeInteger(value.totalItems) || value.totalItems < 0) throw malformed();
  return { totalItems: value.totalItems, items: items(value.items, decode) };
}
