import { el } from "../../../core/dom.js";
import { button } from "../../button.js";
import { input, select, type SelectField } from "../../input.js";
import type { KeysScope, UserRow } from "./key-types.js";

export interface KeyToolbarOptions {
  scope: KeysScope;
  onChange: () => void;
  onRefresh: () => void;
}

export interface KeyToolbar {
  node: HTMLElement;
  query(): string;
  userId(): string;
  status(): string;
  setUsers(users: readonly UserRow[]): void;
  setCount(text: string): void;
  setLoading(loading: boolean): void;
}

export function keyToolbar(options: KeyToolbarOptions): KeyToolbar {
  const searchField = input({
    type: "search",
    placeholder: options.scope === "admin" ? "搜索名称、前缀或用户" : "搜索名称或前缀",
    onInput: () => options.onChange(),
  });
  searchField.classList.add("pf-field", "pf-search-field");
  searchField.control.setAttribute("aria-label", "搜索密钥");

  const statusFilter = select({
    options: [
      { value: "all", label: "全部状态" },
      { value: "active", label: "有效" },
      { value: "revoked", label: "已撤销" },
    ],
    onChange: () => options.onChange(),
  });
  statusFilter.classList.add("pf-field", "pf-select-field");
  statusFilter.control.setAttribute("aria-label", "按状态筛选");

  let userFilter: SelectField | null = null;
  if (options.scope === "admin") {
    userFilter = select({
      options: [{ value: "", label: "全部用户" }],
      onChange: () => options.onChange(),
    });
    userFilter.classList.add("pf-field", "pf-user-filter");
    userFilter.control.setAttribute("aria-label", "按用户筛选");
  }

  const countLabel = el("span", { className: "pf-count", text: "" });
  const refreshButton = button({
    icon: "refresh",
    ariaLabel: "刷新",
    title: "刷新",
    variant: "secondary",
    size: "sm",
    onClick: () => options.onRefresh(),
  });
  refreshButton.classList.add("pf-refresh-btn");

  const node = el(
    "div",
    { className: "pf-toolbar" },
    searchField,
    userFilter,
    statusFilter,
    countLabel,
    refreshButton,
  );

  return {
    node,
    query: () => searchField.control.value,
    userId: () => userFilter?.control.value ?? "",
    status: () => statusFilter.control.value,
    setUsers(users: readonly UserRow[]): void {
      if (!userFilter) return;
      const previous = userFilter.control.value;
      userFilter.control.replaceChildren(
        el("option", { text: "全部用户", attrs: { value: "" } }),
      );
      const ordered = [...users].sort((a, b) => a.username.localeCompare(b.username, "zh-CN"));
      for (const user of ordered) {
        userFilter.control.appendChild(
          el("option", { text: user.username, attrs: { value: String(user.id) } }),
        );
      }
      userFilter.control.value = users.some((user) => String(user.id) === previous)
        ? previous
        : "";
    },
    setCount(text: string): void {
      countLabel.textContent = text;
    },
    setLoading(loading: boolean): void {
      refreshButton.disabled = loading;
      refreshButton.classList.toggle("is-loading", loading);
    },
  };
}
