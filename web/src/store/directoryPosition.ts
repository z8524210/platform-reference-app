import { inject, provide, shallowRef, watch, type InjectionKey, type ShallowRef } from "vue";
import { useAuthStore } from "./modules/auth";
import type { Criteria } from "../api/userDirectory";

export interface RowPosition {
  id: string;
  top: number;
  action?: string;
}
export interface DirectoryPosition {
  applied: Criteria;
  draft: Criteria;
  page: number;
  row?: RowPosition;
}
interface Visit extends DirectoryPosition {
  original?: DirectoryPosition;
}

const key: InjectionKey<ShallowRef<Visit | undefined>> = Symbol("目录返回位置");

// 仅在同一登录布局内保留查询条件和位置。切换账户、停访或丢失目录资格后不得恢复。
export function provideDirectoryPosition() {
  const auth = useAuthStore();
  const position = shallowRef<Visit>();
  watch([() => auth.account?.userId, () => auth.canAccess, () => auth.has("user:read"),
    () => auth.has("user:directory:read")], () => { position.value = undefined; }, { flush: "sync" });
  provide(key, position);
}

export function useDirectoryPosition() {
  const position = inject(key);
  if (!position) throw new Error("缺少目录返回上下文");
  return position;
}
