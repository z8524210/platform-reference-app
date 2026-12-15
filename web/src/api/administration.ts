import { AuthError, object } from "./feedback.ts";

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
export const malformed = () => new AuthError("服务响应格式异常，请核对前后端版本并重新读取。");
export const validId = (id: unknown): id is string => typeof id === "string" && /^[1-9]\d{0,18}$/.test(id) && BigInt(id) <= 9223372036854775807n;
export const optionalText = (value: unknown): value is string | null => value === null || typeof value === "string";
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

export interface GrantImpact {
  warehouseImpact: string | null;
  label: string;
  sensitive: string[];
  descriptions: string[];
  accounts: number;
  effective: number;
  kind: "NONE" | "NOTICE" | "CHECK" | "TEXT";
  fingerprint: string | null;
}

export function grantImpact(value: unknown): GrantImpact {
  if (!object(value) || typeof value.label !== "string" || !value.label || !optionalText(value.warehouseImpact) ||
      !Array.isArray(value.sensitive) || !value.sensitive.every(code => typeof code === "string") ||
      !Array.isArray(value.descriptions) || value.descriptions.length !== value.sensitive.length ||
      !value.descriptions.every(name => typeof name === "string" && name.length > 0) ||
      typeof value.accounts !== "number" || !Number.isSafeInteger(value.accounts) ||
      typeof value.effective !== "number" || !Number.isSafeInteger(value.effective) ||
      value.effective < 0 || value.effective > value.accounts ||
      (value.kind === "NONE" ? value.fingerprint !== null :
        (value.kind !== "NOTICE" && value.kind !== "CHECK" && value.kind !== "TEXT") ||
        !value.sensitive.length || typeof value.fingerprint !== "string" || !/^[a-f0-9]{64}$/.test(value.fingerprint))) {
    throw malformed();
  }
  return value as unknown as GrantImpact;
}
