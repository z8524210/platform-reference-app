import { nextTick, reactive } from "vue";
import { AuthError } from "../api/feedback";

/** 用控件 ID 串起标签、校验提示和焦点，校验顺序与表单一致。 */
export function useFieldErrors() {
  const errors = reactive<Record<string, string>>({});
  function clearErrors() {
    for (const id of Object.keys(errors)) delete errors[id];
  }
  function clearField(event: Event) {
    if (event.target instanceof HTMLElement) delete errors[event.target.id];
  }
  function focus(id: string) {
    void nextTick(async () => {
      // 后端拒绝时，表单要等提交动作的 finally 才解除禁用。
      if (document.getElementById(id)?.matches(":disabled")) await nextTick();
      if (!errors[id]) return;
      const field = document.getElementById(id);
      field?.focus({ preventScroll: true });
      field?.closest(".el-form-item")?.scrollIntoView({ block: "nearest" });
    });
  }
  function setError(id: string, message: string) {
    errors[id] = message;
    focus(id);
  }
  function validate(rules: Record<string, () => unknown>) {
    clearErrors();
    for (const [id, check] of Object.entries(rules)) {
      try {
        check();
      } catch (cause) {
        if (!(cause instanceof AuthError)) throw cause;
        errors[id] = cause.message;
      }
    }
    const first = Object.keys(errors)[0];
    if (first) focus(first);
    return !first;
  }
  return { errors, validate, clearErrors, clearField, setError };
}
