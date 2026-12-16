import { api } from "../../../core/api.js";
import { el } from "../../../core/dom.js";
import { dialog, type DialogHandle } from "../../dialog.js";
import { input, select, type SelectField } from "../../input.js";
import { primaryAction, secondaryAction } from "../platform-header.js";
import { errorMessage, isAbortError } from "../errors.js";
import type { CreatedKey, KeysScope, UserRow } from "./key-types.js";

export interface CreateKeyDialogOptions {
  scope: KeysScope;
  users?: readonly UserRow[];
  defaultUserId?: number | undefined;
  signal: AbortSignal;
  onCreated: (created: CreatedKey) => void | Promise<void>;
}

export function openCreateKeyDialog(options: CreateKeyDialogOptions): void {
  let handle: DialogHandle | null = null;
  let busy = false;

  const body = el("div", { className: "pf-form" });
  let userField: SelectField | null = null;
  if (options.scope === "admin") {
    const users = options.users ?? [];
    const defaultUser =
      users.find((user) => user.id === options.defaultUserId) ?? users[0];
    userField = select({
      label: "所属用户",
      name: "user",
      options: users.map((user) => ({
        value: String(user.id),
        label: user.status === "active" ? user.username : `${user.username}（已禁用）`,
      })),
      value: defaultUser ? String(defaultUser.id) : "",
    });
    body.appendChild(userField);
  }

  const nameField = input({
    label: "名称",
    name: "key-name",
    value: "pi-omp",
    required: true,
    autocomplete: "off",
    hint: "用于区分用途，例如 pi-omp、笔记本、测试",
  });
  body.appendChild(nameField);

  const error = el("p", { className: "pf-form-error", attrs: { role: "alert" } });
  error.hidden = true;
  body.appendChild(error);

  const submitButton = primaryAction({
    label: "创建",
    icon: "plus",
    onClick: () => {
      void submit();
    },
  });

  handle = dialog({
    title: "创建 API 密钥",
    description: "新密钥只显示一次，请立即复制并妥善保存。",
    size: "sm",
    body,
    actions: [
      secondaryAction({ label: "取消", onClick: () => handle?.close() }),
      submitButton,
    ],
  });
  handle.root.classList.add("pf-dialog");
  handle.open();

  async function submit(): Promise<void> {
    if (busy) return;
    error.hidden = true;
    const name = nameField.control.value.trim();
    let userId = 0;
    if (userField) {
      userId = Number(userField.control.value);
      if (!userId) {
        error.textContent = "请选择用户";
        error.hidden = false;
        return;
      }
    }
    if (!name) {
      error.textContent = "请输入名称";
      error.hidden = false;
      nameField.control.focus();
      return;
    }

    busy = true;
    submitButton.disabled = true;
    try {
      const path =
        options.scope === "admin" ? `/api/ui/users/${userId}/keys` : "/api/ui/keys";
      const created = await api<CreatedKey>(path, {
        method: "POST",
        body: { name },
        signal: options.signal,
      });
      handle?.close();
      await options.onCreated(created);
    } catch (caught) {
      if (isAbortError(caught)) return;
      error.textContent = errorMessage(caught);
      error.hidden = false;
    } finally {
      busy = false;
      submitButton.disabled = false;
    }
  }
}
