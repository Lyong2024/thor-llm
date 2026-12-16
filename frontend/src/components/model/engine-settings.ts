import { el } from "../../core/dom.js";
import { createNumberStepper } from "../settings/number-stepper.js";
import { toast } from "../toast.js";

export type EngineValue = number | string;

export interface EngineFieldSpec {
  key: string;
  env: string;
  group?: string;
  label: string;
  type: "integer" | "number" | "choice" | "text";
  default: EngineValue;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  options?: string[];
  pattern?: string;
  hint?: string;
}

export interface EngineConfigPayload {
  values: Record<string, EngineValue>;
  defaults: Record<string, EngineValue>;
  fields: EngineFieldSpec[];
  env_file: string;
  ok?: boolean;
}

export interface EngineSettingsOptions {
  payload: EngineConfigPayload;
  modelContext?: number | null;
  modelSlots?: number | null;
  onSave: (values: Record<string, EngineValue>) => Promise<EngineConfigPayload | void>;
}

interface ControlHandle {
  get(): EngineValue;
  set(value: EngineValue): void;
}

const CONTEXT_PRESETS: ReadonlyArray<[number, string]> = [
  [32768, "32K"],
  [65536, "64K"],
  [131072, "128K"],
  [262144, "256K"],
];

const ALIAS_RE = /^[A-Za-z0-9._:-]{1,64}$/;

function formatTokens(value: number | null | undefined): string {
  if (!value) return "—";
  if (value % 1024 === 0) return `${Math.round(value / 1024)}K tokens`;
  return `${value} tokens`;
}

function choiceLabel(field: EngineFieldSpec, option: string): string {
  if (field.key === "flash_attention") {
    if (option === "on") return "开启 (on)";
    if (option === "off") return "关闭 (off)";
  }
  return option;
}

function buildField(
  field: EngineFieldSpec,
  values: Record<string, EngineValue>,
): { element: HTMLElement; handle: ControlHandle } {
  const wrap = el("div", { className: "engine-field" });
  const labelRow = el("div", { className: "engine-field-label" });
  labelRow.appendChild(el("span", { className: "field-label", text: field.label }));
  if (field.unit) {
    labelRow.appendChild(el("span", { className: "engine-unit", text: field.unit }));
  }
  wrap.appendChild(labelRow);

  if (field.type === "integer" || field.type === "number") {
    const stepper = createNumberStepper({
      value: Number(values[field.key] ?? field.default),
      step: field.step ?? (field.type === "integer" ? 1 : 0.01),
      min: field.min,
      max: field.max,
      integer: field.type === "integer",
      name: field.key,
      ariaLabel: field.label,
      onInput: (value) => {
        values[field.key] = value;
      },
    });
    wrap.appendChild(stepper.element);
    if (field.key === "context_size") {
      const presets = el("div", { className: "engine-presets" });
      const buttons: HTMLButtonElement[] = [];
      const markActive = (): void => {
        const current = Number(values.context_size);
        buttons.forEach((button, index) => {
          button.classList.toggle("is-active", Number(CONTEXT_PRESETS[index]?.[0]) === current);
        });
      };
      for (const [size, text] of CONTEXT_PRESETS) {
        const preset = el("button", {
          className: "engine-preset",
          text,
          attrs: { type: "button", title: `设置为 ${size.toLocaleString()} tokens` },
        });
        preset.addEventListener("click", () => {
          stepper.setValue(size);
          values.context_size = size;
          markActive();
        });
        buttons.push(preset);
        presets.appendChild(preset);
      }
      markActive();
      wrap.appendChild(presets);
    }
    if (field.hint) wrap.appendChild(el("span", { className: "field-hint", text: field.hint }));
    return {
      element: wrap,
      handle: {
        get: () => stepper.getValue(),
        set: (value) => stepper.setValue(Number(value)),
      },
    };
  }

  if (field.type === "choice") {
    const control = el("select", {
      className: "control",
      attrs: { name: field.key, "aria-label": field.label },
    }) as HTMLSelectElement;
    const current = String(values[field.key] ?? field.default);
    for (const option of field.options ?? []) {
      const node = el("option", {
        text: choiceLabel(field, option),
        attrs: { value: option },
      });
      if (option === current) node.selected = true;
      control.appendChild(node);
    }
    control.addEventListener("change", () => {
      values[field.key] = control.value;
    });
    wrap.appendChild(control);
    if (field.hint) wrap.appendChild(el("span", { className: "field-hint", text: field.hint }));
    return {
      element: wrap,
      handle: {
        get: () => control.value,
        set: (value) => {
          control.value = String(value);
        },
      },
    };
  }

  const control = el("input", {
    className: "control",
    attrs: {
      type: "text",
      name: field.key,
      autocomplete: "off",
      spellcheck: "false",
      "aria-label": field.label,
    },
  }) as HTMLInputElement;
  control.value = String(values[field.key] ?? field.default);
  control.addEventListener("input", () => {
    values[field.key] = control.value;
  });
  wrap.appendChild(control);
  if (field.hint) wrap.appendChild(el("span", { className: "field-hint", text: field.hint }));
  return {
    element: wrap,
    handle: {
      get: () => control.value.trim(),
      set: (value) => {
        control.value = String(value);
      },
    },
  };
}

export function createEngineSettings(options: EngineSettingsOptions): HTMLElement {
  const { payload } = options;
  const values: Record<string, EngineValue> = { ...payload.values };
  const controls = new Map<string, ControlHandle>();

  const root = el("div", { className: "engine-settings" });
  const current = el("div", { className: "engine-current" });
  current.append(
    el("span", {
      text: `当前运行:上下文 ${formatTokens(options.modelContext)} · 槽位 ${
        options.modelSlots && options.modelSlots > 0 ? options.modelSlots : "—"
      }`,
    }),
    el("code", { className: "engine-env-path", text: payload.env_file }),
  );
  root.appendChild(current);

  const groups = new Map<string, EngineFieldSpec[]>();
  for (const field of payload.fields) {
    const group = field.group || "其他参数";
    const list = groups.get(group) ?? [];
    list.push(field);
    groups.set(group, list);
  }

  for (const [groupName, fields] of groups) {
    const section = el("section", { className: "engine-group" });
    section.appendChild(el("h4", { className: "engine-group-title", text: groupName }));
    const grid = el("div", { className: "engine-grid" });
    for (const field of fields) {
      const built = buildField(field, values);
      controls.set(field.key, built.handle);
      grid.appendChild(built.element);
    }
    section.appendChild(grid);
    root.appendChild(section);
  }

  const warning = el("p", {
    className: "engine-warning",
    text: "修改引擎参数会写入引擎配置文件并重启 thor-engine,进行中的推理请求会中断;较大的上下文或较低的缓存精度可能影响显存占用与稳定性。",
  });
  root.appendChild(warning);

  const actions = el("div", { className: "engine-actions" });
  const status = el("span", { className: "engine-status" });
  const resetBtn = el("button", {
    className: "btn btn-secondary",
    text: "恢复默认值",
    attrs: { type: "button" },
  });
  const saveBtn = el("button", {
    className: "btn btn-primary",
    text: "保存并重启引擎",
    attrs: { type: "button" },
  });
  actions.append(status, resetBtn, saveBtn);
  root.appendChild(actions);

  resetBtn.addEventListener("click", () => {
    for (const [key, handle] of controls) {
      const fallback = payload.defaults[key];
      if (fallback === undefined) continue;
      handle.set(fallback);
      values[key] = fallback;
    }
    status.textContent = "已恢复默认值,点击「保存并重启引擎」生效。";
    status.className = "engine-status is-ok";
  });

  saveBtn.addEventListener("click", () => {
    if (Number(values.ubatch_size) > Number(values.batch_size)) {
      toast("UBatch Size 不能大于 Batch Size", "warning");
      return;
    }
    const alias = String(values.alias ?? "").trim();
    if (!ALIAS_RE.test(alias)) {
      toast("模型别名只能包含 1-64 位字母、数字或 . _ : -", "warning");
      return;
    }
    saveBtn.disabled = true;
    resetBtn.disabled = true;
    status.textContent = "正在保存并重启引擎…";
    status.className = "engine-status";
    void (async () => {
      try {
        const updated = await options.onSave({ ...values });
        if (updated && updated.values) {
          for (const [key, value] of Object.entries(updated.values)) {
            values[key] = value;
            controls.get(key)?.set(value);
          }
        }
        status.textContent = "已保存,引擎正在重启并加载配置…";
        status.className = "engine-status is-ok";
        toast("引擎配置已保存,正在重启引擎", "success");
      } catch (error) {
        const message = error instanceof Error ? error.message : "保存失败";
        status.textContent = `保存失败:${message}`;
        status.className = "engine-status is-error";
        toast(message, "danger");
      } finally {
        saveBtn.disabled = false;
        resetBtn.disabled = false;
      }
    })();
  });

  return root;
}
