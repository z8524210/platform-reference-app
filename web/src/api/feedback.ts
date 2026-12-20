import { SEARCH, validGrantSearch } from "./grantQuery.ts";

/** 只保留允许交给页面的事实。HTTP 状态与写入结果分别判断，绝不携带原始响应或请求配置。 */
export type Stage = "read" | "preflight" | "rejected" | "unknown" | "confirmed";
export class AuthError extends Error {
  readonly status: number;
  readonly stage: Stage;
  readonly code: string;
  readonly reference: string;

  constructor(message: string, status = 0, stage: Stage = "read", code = "", reference = "") {
    super(message);
    this.status = status;
    this.stage = stage;
    this.code = code;
    this.reference = reference;
  }
}

export function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

const identifier = (value: unknown) => typeof value === "string" && /^[A-Za-z0-9._-]{1,128}$/.test(value) ? value : "";

export function requestReference(body: unknown, header: unknown): string {
  const fromBody = object(body) ? identifier(body.traceId) : "";
  const fromHeader = identifier(header);
  if (fromBody && fromHeader && fromBody !== fromHeader) {
    return "编号不一致，响应头 " + fromHeader + "，响应体 " + fromBody;
  }
  return fromHeader || fromBody;
}

/** 支持人员需要区分不同服务故障。普通字段提示不附加 HTTP 状态或内部技术信息。 */
export function support(reference: string, code = "") {
  const detail = reference ? (reference.startsWith("编号不一致，") ? reference : "请求编号 " + reference)
    : "请记录操作和发生时间，联系技术人员核对";
  return " " + detail + (code ? " · " + code : "");
}

// 本应用实际出口。只在对应接口、状态和公开码均匹配时解释拒绝，不使用任意错误码前后缀猜测。
const grantErrors: Record<string, string> = {
  REFERENCE_GRANT_UNAVAILABLE: "当前无法核对此次办理，请保留待查状态。",
  REFERENCE_GRANT_MISMATCH: "办理参数或确认信息不一致，请核对原办理记录。",
  REFERENCE_GRANT_EXPIRED: "已超过受理期限，请核对待办并明确停止。",
  REFERENCE_GRANT_CHANGED: "办理状态已变化，请重新核对。",
  REFERENCE_GRANT_STALE: "办理前序已失效，请先查证，再重新核对。",
  REFERENCE_GRANT_ACTIVE: "该目标有未决办理，请先核对或联系值守人员。",
  REFERENCE_GRANT_LIMIT: "待核对的授权已达十项，请先处理未决办理。",
  REFERENCE_GRANT_PROTOCOL_REQUIRED: "授权办理方式已更新，请使用配套版本重新核对。"
};

export const grantResource = /^\/admin\/grants\/v1\/(?:users\/[1-9]\d*\/roles\/[1-9]\d*|roles\/[1-9]\d*\/permissions\/[1-9]\d*|(?:roles|permissions)\/[1-9]\d*\/status)$/;
const historyPath = "/admin/grants/v1/operations/history";
const grantApi = (path: string) => path === historyPath || path === SEARCH || grantResource.test(path.replace(/\/(?:impact|withdrawal)$/, "")) ||
  /^\/admin\/grants\/v1\/operations(?:\/(?:recent|result|active|seal))?$/.test(path);

function allowed(path: string, status: number, code: string) {
  if (grantApi(path)) {
    if ((path === historyPath || path === SEARCH) && status === 409) return code === "REFERENCE_GRANT_CHANGED";
    if (status === 409 && Object.hasOwn(grantErrors, code)) return true;
    if (path.includes("/operations")) return status === 403 && ["PERMISSION_ACCESS_DENIED", "CORE_FORBIDDEN"].includes(code);
    path = path.replace("/grants/v1", "");
  }
  const admin = /^\/admin\/(?:users|roles|permissions|products|warehouses|organizations)(?:\/|$)/.test(path);
  const permissions = /^\/admin\/(?:permissions|roles|users\/\d+\/roles)(?:\/|$)/.test(path);
  const profile = /^\/admin\/users(?:\/\d+\/(?:profile|status|reset-password))?$/.test(path);
  const password = path === "/account/password" || path === "/admin/users" || (profile && path.endsWith("/reset-password"));
  const organization = path.startsWith("/admin/organizations");
  const scope = /^\/admin\/users\/\d+\/warehouse-scope(?:\/impact)?$/.test(path);
  const auth = path.startsWith("/auth/");
  if (!admin && !auth && path !== "/system/status" && path !== "/account/password") return false;
  switch (status) {
    case 400:
      return code === "CORE_INVALID_ARGUMENT" || (auth && code === "AUTH_INVALID_INPUT")
        || (scope && code === "REFERENCE_SCOPE_INVALID")
        || ((permissions || scope) && code === "PERMISSION_INVALID_INPUT")
        || (organization && code === "ORGANIZATION_INVALID_INPUT")
        || ((profile || password) && /^USER_INVALID_(REQUEST|SUBJECT)$/.test(code))
        || (path === "/admin/users" && code === "USER_INVALID_USERNAME")
        || (profile && (path === "/admin/users" || path.endsWith("/profile")) && code === "USER_INVALID_PROFILE")
        || (password && /^USER_PASSWORD_(REQUIRED|TOO_SHORT|TOO_LONG|INVALID_FORMAT|UNCHANGED|REJECTED)$/.test(code));
    case 401:
      return code === "CORE_UNAUTHENTICATED" || (path === "/auth/login" && code === "AUTH_LOGIN_REJECTED")
        || (auth && code === "AUTH_SESSION_REJECTED");
    case 403:
      return code === "CORE_FORBIDDEN" || (admin && code === "PERMISSION_ACCESS_DENIED")
        || (organization && code === "ORGANIZATION_ACCESS_DENIED")
        || ((auth || profile || password) && code === "USER_ACCESS_DENIED")
        || (path === "/account/password" && code === "USER_CREDENTIAL_REJECTED");
    case 404:
      return (admin && code === "PERMISSION_NOT_FOUND") || (organization && code === "ORGANIZATION_NOT_FOUND")
        || (path.startsWith("/admin/products/") && code === "CORE_NOT_FOUND")
        || ((profile || password) && code === "USER_ACCOUNT_UNAVAILABLE");
    case 409:
      return (admin && code === "REFERENCE_POLICY_CONFLICT")
        || (path === "/admin/users" && code === "USER_USERNAME_TAKEN")
        || ((profile || password) && code === "USER_CONCURRENT_CHANGE")
        || (permissions && (code === "PERMISSION_CONFLICT" || code === "PERMISSION_INELIGIBLE"))
        || (organization && /^ORGANIZATION_(?:INELIGIBLE|CODE_CONFLICT|TREE_CONFLICT|INTERVAL_CONFLICT|STATE_CONFLICT|VERSION_CONFLICT|LIMIT_EXCEEDED)$/.test(code));
    case 500:
      return code === "CORE_INTERNAL_ERROR";
    case 503:
      return code === "AUTH_UNAVAILABLE" || (admin && code === "REFERENCE_STORAGE_FAILURE")
        || /^USER_(CREDENTIAL|STORAGE|PASSWORD_POLICY)_FAILURE$/.test(code)
        || (admin && /^(?:(?:ORGANIZATION|PERMISSION)_(?:AUTHORITY|STORAGE)|AUDIT_STORAGE)_FAILURE$/.test(code));
    default:
      return false;
  }
}

// 未知代理即使套用公开码，也不能把任意文案作为业务回执。仅放行现行字段规则及受权冲突说明。
const stableMessages: Record<string, string> = {
  CORE_FORBIDDEN: "Access denied", CORE_UNAUTHENTICATED: "Authentication required", CORE_NOT_FOUND: "Resource not found",
  AUTH_INVALID_INPUT: "认证请求参数无效", AUTH_LOGIN_REJECTED: "登录失败", AUTH_SESSION_REJECTED: "认证会话无效",
  USER_INVALID_REQUEST: "用户请求参数非法", USER_INVALID_SUBJECT: "用户标识无效", USER_USERNAME_TAKEN: "用户名已被使用",
  USER_PASSWORD_REQUIRED: "请输入新密码", USER_PASSWORD_TOO_LONG: "新密码不能超过1024字节",
  USER_PASSWORD_REJECTED: "新密码不符合要求", USER_PASSWORD_UNCHANGED: "新密码不能与原密码相同",
  USER_PASSWORD_INVALID_FORMAT: "新密码包含不支持的字符或无效编码",
  USER_CREDENTIAL_REJECTED: "当前凭据不可用", USER_ACCESS_DENIED: "无权执行用户操作",
  USER_ACCOUNT_UNAVAILABLE: "用户不可用", USER_CONCURRENT_CHANGE: "用户数据暂时无法更新",
  PERMISSION_ACCESS_DENIED: "权限操作未获授权", PERMISSION_NOT_FOUND: "未找到权限管理数据",
  PERMISSION_CONFLICT: "权限管理数据已存在", PERMISSION_INELIGIBLE: "当前主体或租户不具备资格",
  ORGANIZATION_ACCESS_DENIED: "组织操作未获授权", ORGANIZATION_NOT_FOUND: "目标在本作用域内不存在",
  ORGANIZATION_INELIGIBLE: "主体或租户资格无效", ORGANIZATION_CODE_CONFLICT: "同作用域编码已存在",
  ORGANIZATION_TREE_CONFLICT: "组织树约束冲突", ORGANIZATION_STATE_CONFLICT: "当前状态不支持该操作",
  ORGANIZATION_VERSION_CONFLICT: "数据版本已变化", ORGANIZATION_LIMIT_EXCEEDED: "查询范围超过组织规模限制",
  REFERENCE_SCOPE_INVALID: "请刷新或升级页面后，同时提交查看范围和维护范围。"
};

type WriteMethod = "post" | "put" | "delete";

/** 目录与完整详情分别核对真实 GET 的错误出口。不能套用开户、改密或其他管理接口的提示。 */
function accountReadReason(directory: boolean, status: number, code: string, message: string) {
  switch (status) {
    case 400:
      if (!directory) return code === "USER_INVALID_SUBJECT" && message === stableMessages[code];
      if (code === "USER_INVALID_REQUEST") return ["用户请求参数非法", "查询关键词不能超过64个字符",
        "查询关键词包含控制字符或无效编码"].includes(message);
      if (code !== "CORE_INVALID_ARGUMENT") return false;
      return ["请求包含不支持的查询参数", "用户检索参数只能指定一次", "账户状态只能是 NORMAL 或 DISABLED",
        "关联标识必须为有效的正十进制整数"].includes(message) || pageReason(message);
    case 401:
      return code === "CORE_UNAUTHENTICATED" && message === stableMessages[code];
    case 403:
      return ["CORE_FORBIDDEN", "PERMISSION_ACCESS_DENIED", "USER_ACCESS_DENIED"].includes(code)
        && message === stableMessages[code];
    case 404:
      return !directory && code === "USER_ACCOUNT_UNAVAILABLE" && message === stableMessages[code];
    case 500:
      return code === "CORE_INTERNAL_ERROR" && message === "Internal error";
    case 503:
      return code === "AUTH_UNAVAILABLE" && message === "认证服务暂不可用"
        || code === "USER_STORAGE_FAILURE" && message === "用户服务暂时不可用"
        || code === "PERMISSION_STORAGE_FAILURE" && message === "权限存储不可用"
        || code === "PERMISSION_AUTHORITY_FAILURE" && message === "权限资格或管理策略不可用";
    default:
      return false;
  }
}

function pageReason(message: string) {
  if (/^(页码|每页条数)(只能指定一次|必须是正整数且不能超过2147483647)$/.test(message)) return true;
  const limit = /^每页条数不能超过([1-9]\d{0,9})$/.exec(message);
  return !!limit && Number(limit[1]) <= 2147483647;
}

// 相同公开码会在不同业务动作上复用。即使文案本身合法，也必须与发起操作一致。
function policyConflict(path: string, method: WriteMethod | undefined, message: string): boolean {
  const create = method === "post";
  const update = method === "put";
  const scope = /^\/admin\/users\/\d+\/warehouse-scope$/.test(path);
  const assignment = /^\/admin\/users\/\d+\/roles\/\d+$/.test(path);
  const warehouse = /^\/admin\/warehouses\/\d+(?:\/status)?$/.test(path);
  switch (message) {
    case "商品编码已使用，请检查已有商品或更换编码。":
      return create && path === "/admin/products";
    case "商品已变化或不存在，请刷新后重试。":
      return update && /^\/admin\/products\/\d+(?:\/status)?$/.test(path);
    case "仓库编码已使用，请检查已有仓库或更换编码。":
      return create && path === "/admin/warehouses";
    case "仓库资料已变化，请刷新后重新操作。":
    case "仓库资料或可用范围已变化，请刷新后重新操作。":
      return update && warehouse;
    case "所属组织或上级组织已停用，请选择有效组织。":
      return (create && path === "/admin/warehouses") || (update && warehouse);
    case "该组织仍有启用的仓库，请先调整仓库归属或停用相关仓库。":
      return update && /^\/admin\/organizations\/\d+\/status$/.test(path);
    case "资料已由其他人更新，请关闭窗口并重新打开后编辑。":
      return update && /^\/admin\/users\/\d+\/profile$/.test(path);
    case "授权影响已变化或风险确认不匹配，请核对后重新确认。":
      return update && scope;
    case "仓库范围已被修改，请刷新后重新核对。":
    case "账户已停用，只能缩小或撤销仓库范围。":
      return (update && scope) || (create && /^\/admin\/users\/\d+\/warehouse-scope\/impact$/.test(path));
    case "账户已停用，无法授予角色。":
      return (update && assignment) || (!method && /^\/admin\/users\/\d+\/roles\/\d+\/impact$/.test(path));
    case "授权范围已变化或风险确认不匹配，请核对最新影响后重新确认。":
      return update && (assignment || /^\/admin\/(?:roles\/\d+\/permissions\/\d+|(?:roles|permissions)\/\d+\/status)$/.test(path));
    default:
      return update && /^\/admin\/permissions\/\d+\/policy$/.test(path) &&
        (message === "策略已变化，请刷新后重新核对。" || message === "该配置已变化，请刷新后再试。" ||
          (message.startsWith("请先在角色管理中解除以下角色的权限绑定：")
            && /（[a-z][a-z0-9_-]{0,79}，(?:启用|停用)）$/.test(message)));
  }
}

// 组织节点新增、编辑共用名称和说明规则。移动、启停不提交资料，编码只在创建时提交。
function organizationInput(path: string, method: WriteMethod | undefined, message: string) {
  if (message === "输入不符合组织契约") return true;
  const create = method === "post" && path === "/admin/organizations";
  const edit = method === "put" && /^\/admin\/organizations\/[1-9]\d{0,18}$/.test(path);
  const update = edit || (method === "put" && /^\/admin\/organizations\/[1-9]\d{0,18}\/(move|status)$/.test(path));
  if (message === "业务对象编号必须为正整数") return create || update;
  if (message === "预期版本不能为负数") return update;
  if (message === "编码须为 1–80 位，以英文字母或数字开头，其余可含英文字母、数字、点、下划线和连字符") return create;
  return (create || edit) &&
    ["名称不能为空白", "名称首尾不能包含空白", "名称不能超过 120 个字符",
      "说明不能为空白", "说明首尾不能包含空白", "说明不能超过 500 个字符"].includes(message);
}

function matchesReason(path: string, method: WriteMethod | undefined, code: string, message: string) {
  if (code === "PERMISSION_CONFLICT") {
    return method === "post" && path === "/admin/roles" &&
      (message === stableMessages[code] || message === "创建角色时发生数据冲突，请核对当前范围内的角色编码");
  }
  if (stableMessages[code] === message) return true;
  switch (code) {
    case "AUTH_INVALID_INPUT":
      return ["登录请求体不能超过16 KiB", "请以 JSON 提交用户名和密码，不要附加其他字段",
        "用户名须为1至256位且不能全为空白，密码须为1至1024位"].includes(message);
    case "USER_INVALID_SUBJECT":
      return message === "用户编号必须为正整数";
    case "USER_INVALID_REQUEST":
      return /^(用户资料|开户请求|分页参数|修改密码请求|重置密码请求)不能为空$/.test(message);
    case "USER_PASSWORD_TOO_SHORT":
      return /^新密码长度不能少于\d{1,4}个字符$/.test(message);
    case "USER_INVALID_USERNAME":
      return /^用户名(?:格式无效|不能为空|长度须为3至32个字符|首位须为英文字母或数字|只能包含英文字母、数字、下划线、点或短横线)$/.test(message);
    case "USER_INVALID_PROFILE":
      return message === "用户资料格式无效" || /^(?:昵称|头像|手机号|邮箱)(?:不能为空|包含控制字符或无效编码|不能超过\d{1,3}个字符)$/.test(message);
    case "PERMISSION_INVALID_INPUT":
      return message === "输入不符合权限契约" || message === "请指定权限作用域" ||
        /^(?:角色|权限|用户|主体)编号必须为正整数$/.test(message) || /^(?:角色|权限)(?:名称|说明|编码)(?:不能为空|不能超过\d{1,3}个字符)$/.test(message)
        || message === "权限编码须用英文冒号分隔至少两段，每段以小写英文字母开头，只能包含小写英文字母、数字、下划线或短横线"
        || message === "角色编码须以小写英文字母开头，只能包含小写英文字母、数字、下划线或短横线";
    case "ORGANIZATION_INVALID_INPUT":
      return organizationInput(path, method, message);
    case "CORE_INVALID_ARGUMENT":
      if (message === "角色检索关键词只能指定一次") return !method && path === "/admin/roles";
      if (!method && /^\/admin\/(users|roles|products|warehouses|permissions)$/.test(path) && pageReason(message)) return true;
      return ["Invalid argument", "请检查请求内容是否完整、格式是否正确", "请补充必填请求参数", "请求参数类型不正确，请检查输入格式",
        "请核对请求参数", "请核对提交内容", "字段类型或格式不正确", "请补充必填内容", "请检查输入长度或项目数量",
        "请检查输入数值范围", "请检查字段格式", "请填写必填项", "标识和版本必须为正整数", "关联标识必须为有效的正十进制整数",
        "编码须为1至80位，以字母或数字开头，仅允许英文字母、数字、下划线、点和短横线", "请求包含不支持的查询参数"].includes(message)
        || /^(?:名称须为1至120|单位须为1至32|地址须为1至255|说明须为1至500|关键词须为1至120)个有效字符，且首尾不能有空白$/.test(message);
    case "REFERENCE_POLICY_CONFLICT":
      return policyConflict(path, method, message);
    default:
      return false;
  }
}

function rejection(status: number, code: string, message: string, reference: string): string {
  switch (status) {
    case 400:
      if (code === "AUTH_INVALID_INPUT" && message === stableMessages[code]) return "登录信息格式有误，请检查后再试。";
      return message === "Invalid argument" ? "请核对输入的格式、长度和必填项。" : message;
    case 401:
      if (code === "AUTH_LOGIN_REJECTED") {
        return "登录未成功，请核对登录信息。多次失败请稍后再试，仍无法登录请联系管理员。";
      }
      return code === "AUTH_SESSION_REJECTED" ? "登录已失效，请重新登录。如无法登录，请联系管理员。"
        : "未能核实当前身份，请重新登录。";
    case 403:
      if (code === "USER_CREDENTIAL_REJECTED") return "当前凭据不可用，请核对原密码或重新登录。";
      // 来源校验和访问资格均可能拒绝请求，不能仅凭此码断定需要加权或改密。
      if (code === "CORE_FORBIDDEN") return "请求未获授权，请从正式入口重新打开页面并核对。" +
        (reference ? "仍有问题请联系管理员。" + support(reference) : support(""));
      return "当前操作未获授权，请刷新后核对。仍需办理请联系管理员。";
    case 404:
      return code === "CORE_NOT_FOUND" ? "未找到该商品，请刷新列表后核对。" : "记录不存在或不可访问，请刷新后核对。";
    case 409:
      if (code === "PERMISSION_CONFLICT" && message === stableMessages[code]) return "权限管理数据已存在，请核对编码或已有关系。";
      if (code === "ORGANIZATION_VERSION_CONFLICT" || code === "USER_CONCURRENT_CHANGE") {
        return "资料已变化，请重新读取最新内容后核对。";
      }
      return message;
    default:
      return "服务处理异常，请联系技术人员核对。";
  }
}

export function responseError(path: string, status: number, body: unknown, header: unknown, method?: WriteMethod) {
  const reference = requestReference(body, header);
  const target = path.split("?", 1)[0];
  const directory = target === "/admin/user-directory";
  const detailId = /^\/admin\/users\/([1-9]\d{0,18})$/.exec(target)?.[1];
  const detail = !!detailId && BigInt(detailId) <= 9223372036854775807n;
  const policy = method === "put" && object(body) && body.code === "REFERENCE_POLICY_CONFLICT" && /^\/admin\/permissions\/\d+\/policy$/.test(target);
  const grant = grantApi(target);
  const original = grant ? target.replace("/grants/v1", "") : target;
  const listAllowed = target === SEARCH ? !method && validGrantSearch(path) :
    target !== historyPath || (!method && path === target);
  const trusted = listAllowed && object(body) && body.data === null && typeof body.code === "string"
    && (body.traceId == null || !!identifier(body.traceId))
    && typeof body.message === "string" && !!body.message.trim() && !/[\p{Cc}\p{Cs}<>]/u.test(body.message)
    && (policy || body.message.length <= 1024 && Array.from(body.message).length <= 512)
    && (directory || detail
      ? !method && accountReadReason(directory, status, body.code, body.message)
      : allowed(target, status, body.code) && (grant && Object.hasOwn(grantErrors, body.code)
        ? grantErrors[body.code] === body.message : status >= 500 || matchesReason(original, method, body.code, body.message)));
  const code = trusted ? body.code as string : "";
  if (trusted && status < 500) {
    if (detail && status === 404) {
      return new AuthError("当前无法读取该账户，请刷新后重新核对。", status, "rejected", code, reference);
    }
    return new AuthError(rejection(status, code, body.message as string, reference), status, "rejected", code, reference);
  }
  if (!method && directory && (status === 404 || status === 500)) {
    return new AuthError("用户目录服务不可用，请核对前后端版本和服务配置。" + support(reference, code),
      status, "read", code, reference);
  }
  const preview = method === "post" && /^\/admin\/users\/\d+\/warehouse-scope\/impact$/.test(target);
  if (method && !preview) return unknownWrite(path, status, reference, code);
  const reason = status >= 500 ? "服务暂不可用，请稍后重新读取。" : "未取得可信响应，请核对服务配置。";
  return new AuthError(reason + support(reference, code), status, "read", code, reference);
}

export function stoppedAssignment(error: unknown): error is AuthError {
  return error instanceof AuthError && error.stage === "rejected" && error.status === 409 &&
    error.code === "REFERENCE_POLICY_CONFLICT" && error.message === "账户已停用，无法授予角色。";
}

export function unknownWrite(path: string, status = 0, reference = "", code = "") {
  const guidance = path.includes("password") ? "请核实登录情况，勿重复修改密码。" : "请先核对记录，勿重复提交。";
  return new AuthError("操作结果尚未确认，" + guidance + support(reference, code), status, "unknown", code, reference);
}
