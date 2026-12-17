/** 标签间仅共享操作世代、阶段及已核实的账户 ID。标记不能作为后端身份证明。 */
export const markerKey = "reference.auth.coordination.v1";
const lockName = "reference.auth.cookie.v1";
const states = ["active", "signed-out", "logging-in", "refreshing", "logging-out", "logout-uncertain", "uncertain"] as const;
export type MarkerState = typeof states[number];
export interface Marker {
  epoch: string;
  state: MarkerState;
  userId: string | null;
}

export const unsupported = "当前环境无法安全协调登录。请使用支持 Web Locks 的浏览器，开启站点存储，并通过 HTTPS 或本机回环地址访问。";
export const uncertain = "上次登录状态无法确认，请重新登录。已提交的操作请先核对结果，勿重复提交。";
export const logoutUncertain = "本地登录状态已清除，服务端会话是否已撤销尚未确认。请在可信设备上重新登录，必要时联系部署人员。";

export function readMarker(): Marker {
  const raw = localStorage.getItem(markerKey);
  if (raw === null) return { epoch: "", state: "signed-out", userId: null };
  try {
    const value = JSON.parse(raw);
    if (value && typeof value.epoch === "string" && value.epoch && states.includes(value.state)
      && (value.userId === null || typeof value.userId === "string")
      && (value.state !== "active" || value.userId)) return value;
  } catch { /* 不完整标记也可能来自中断的写操作。 */ }
  return { epoch: "", state: "uncertain", userId: null };
}

/** 所有持久化更新均由同一把 Web Lock 的持有者执行。 */
export function writeMarker(marker: Marker) {
  localStorage.setItem(markerKey, JSON.stringify(marker));
}

export function canCoordinate(): boolean {
  try {
    if (!window.isSecureContext || !navigator.locks?.request || !crypto.randomUUID) return false;
    const key = `${markerKey}.probe.${crypto.randomUUID()}`;
    localStorage.setItem(key, "1");
    localStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

export async function withCookieLock(action: () => Promise<void>): Promise<void> {
  await navigator.locks.request(lockName, action);
}
