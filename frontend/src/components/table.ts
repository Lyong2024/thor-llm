import { el } from "../core/dom.js";

export interface TableColumn<T> {
  key?: string;
  label?: string;
  header?: string;
  align?: "left" | "center" | "right";
  width?: string;
  className?: string;
  render?: (row: T, index: number) => string | Node;
}

export interface TableOptions<T> {
  columns: ReadonlyArray<TableColumn<T>>;
  rows: ReadonlyArray<T>;
  empty?: string | Node;
  rowKey?: keyof T | ((row: T) => string | number);
}

function cellContent<T>(column: TableColumn<T>, row: T, index: number): string | Node {
  if (column.render) return column.render(row, index);
  if (column.key) {
    const value = (row as Record<string, unknown>)[column.key];
    if (value === null || value === undefined) return "—";
    return String(value);
  }
  return "";
}

function appendContent(node: HTMLElement, content: string | Node): void {
  if (content instanceof Node) node.appendChild(content);
  else node.textContent = content;
}

function resolveKey<T>(row: T, rowKey: TableOptions<T>["rowKey"], index: number): string {
  if (typeof rowKey === "function") return String(rowKey(row));
  if (rowKey !== undefined) {
    const value = (row as Record<string, unknown>)[String(rowKey)];
    if (value !== undefined && value !== null) return String(value);
  }
  return String(index);
}

export function table<T>(options: TableOptions<T>): HTMLElement {
  const wrap = el("div", { className: "table-wrap" });
  const node = el("table", { className: "table" });

  const thead = el("thead");
  const headRow = el("tr");
  for (const column of options.columns) {
    const th = el("th", {
      className: column.className,
      text: column.label ?? column.header ?? column.key ?? "",
    });
    if (column.align) th.style.textAlign = column.align;
    if (column.width) th.style.width = column.width;
    headRow.appendChild(th);
  }
  thead.appendChild(headRow);
  node.appendChild(thead);

  const tbody = el("tbody");
  if (options.rows.length === 0) {
    const row = el("tr", { className: "table-empty-row" });
    const cell = el("td", { attrs: { colspan: options.columns.length } });
    const content = options.empty ?? "暂无数据";
    if (content instanceof Node) cell.appendChild(content);
    else cell.textContent = content;
    row.appendChild(cell);
    tbody.appendChild(row);
  } else {
    options.rows.forEach((item, index) => {
      const row = el("tr", { dataset: { key: resolveKey(item, options.rowKey, index) } });
      for (const column of options.columns) {
        const td = el("td", { className: column.className });
        if (column.align) td.style.textAlign = column.align;
        appendContent(td, cellContent(column, item, index));
        row.appendChild(td);
      }
      tbody.appendChild(row);
    });
  }
  node.appendChild(tbody);

  wrap.appendChild(node);
  return wrap;
}
