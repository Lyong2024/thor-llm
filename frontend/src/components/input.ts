import { el, icon } from "../core/dom.js";

export interface InputOptions {
  label?: string;
  name?: string;
  type?: string;
  value?: string | number;
  placeholder?: string;
  required?: boolean;
  minLength?: number;
  hint?: string;
  autocomplete?: string;
  disabled?: boolean;
  inputMode?: "text" | "numeric" | "decimal" | "email" | "search" | "tel" | "url";
  onInput?: (value: string) => void;
}

export type InputField = HTMLElement & { control: HTMLInputElement };

export function withSecretToggle(control: HTMLInputElement, label = "密码"): HTMLElement {
  const wrapper = el("div", { className: "secret-input" });
  const toggle = el("button", {
    className: "secret-toggle",
    attrs: {
      type: "button",
      "aria-label": `显示${label}`,
      title: `显示${label}`,
      "aria-pressed": "false",
    },
  });
  let visible = false;
  const paint = (): void => {
    toggle.replaceChildren(icon(visible ? "eyeOff" : "eye", { size: 17 }));
    const text = visible ? `隐藏${label}` : `显示${label}`;
    toggle.setAttribute("aria-label", text);
    toggle.setAttribute("title", text);
    toggle.setAttribute("aria-pressed", visible ? "true" : "false");
    control.type = visible ? "text" : "password";
  };
  toggle.addEventListener("click", () => {
    visible = !visible;
    paint();
  });
  paint();
  wrapper.append(control, toggle);
  return wrapper;
}

function fieldLabel(text: string): HTMLElement {
  return el("span", { className: "field-label", text });
}

function exposeControl<T extends object, C extends HTMLElement>(host: T, control: C): void {
  Object.defineProperty(host, "control", { value: control, enumerable: false, configurable: true });
}

export function input(options: InputOptions): InputField {
  const field = el("label", { className: "field" }) as unknown as InputField;
  if (options.label) field.appendChild(fieldLabel(options.label));
  const control = el("input", {
    className: "control",
    attrs: {
      type: options.type ?? "text",
      name: options.name,
      placeholder: options.placeholder,
      required: options.required,
      minlength: options.minLength,
      autocomplete: options.autocomplete,
      inputmode: options.inputMode,
    },
  });
  if (options.value !== undefined) control.value = String(options.value);
  if (options.disabled) control.disabled = true;
  if (options.onInput) control.addEventListener("input", () => options.onInput?.(control.value));
  if ((options.type ?? "text") === "password") {
    field.appendChild(withSecretToggle(control, options.label ?? "密码"));
  } else {
    field.appendChild(control);
  }
  if (options.hint) field.appendChild(el("span", { className: "field-hint", text: options.hint }));
  exposeControl(field, control);
  return field;
}

export interface SelectOption {
  value: string;
  label: string;
}

export interface SelectOptions {
  label?: string;
  name?: string;
  options: ReadonlyArray<SelectOption | string>;
  value?: string;
  onChange?: (value: string) => void;
  hint?: string;
  disabled?: boolean;
}

export type SelectField = HTMLElement & { control: HTMLSelectElement };

export function select(options: SelectOptions): SelectField {
  const field = el("label", { className: "field" }) as unknown as SelectField;
  if (options.label) field.appendChild(fieldLabel(options.label));
  const control = el("select", {
    className: "control",
    attrs: { name: options.name },
  });
  for (const option of options.options) {
    const item = typeof option === "string" ? { value: option, label: option } : option;
    const node = el("option", { text: item.label, attrs: { value: item.value } });
    if (item.value === options.value) node.selected = true;
    control.appendChild(node);
  }
  if (options.disabled) control.disabled = true;
  if (options.onChange) control.addEventListener("change", () => options.onChange?.(control.value));
  field.appendChild(control);
  if (options.hint) field.appendChild(el("span", { className: "field-hint", text: options.hint }));
  exposeControl(field, control);
  return field;
}

export interface CheckboxOptions {
  label: string;
  checked?: boolean;
  onChange?: (checked: boolean) => void;
  disabled?: boolean;
}

export interface CheckboxField extends HTMLElement {
  control: HTMLInputElement;
}

export function checkbox(options: CheckboxOptions): CheckboxField {
  const wrapper = el("label", { className: "checkbox" }) as unknown as CheckboxField;
  const control = el("input", { attrs: { type: "checkbox" } });
  control.checked = options.checked ?? false;
  if (options.disabled) control.disabled = true;
  if (options.onChange) control.addEventListener("change", () => options.onChange?.(control.checked));
  wrapper.append(control, el("span", { text: options.label }));
  exposeControl(wrapper, control);
  return wrapper;
}

export interface SwitchOptions {
  label?: string;
  ariaLabel?: string;
  checked?: boolean;
  onChange?: (checked: boolean) => void;
  disabled?: boolean;
}

export interface SwitchField extends HTMLElement {
  control: HTMLButtonElement;
}

export function switchControl(options: SwitchOptions): SwitchField {
  let checked = options.checked ?? false;
  const wrapper = el("div", { className: "switch-field" }) as unknown as SwitchField;
  const control = el("button", {
    className: "switch",
    attrs: {
      type: "button",
      role: "switch",
      "aria-checked": checked ? "true" : "false",
    },
  });
  control.setAttribute("aria-label", options.ariaLabel ?? options.label ?? "toggle");
  control.appendChild(el("span", { className: "switch-knob" }));
  if (checked) control.classList.add("is-on");
  if (options.disabled) control.disabled = true;
  control.addEventListener("click", () => {
    if (control.disabled) return;
    checked = !checked;
    control.classList.toggle("is-on", checked);
    control.setAttribute("aria-checked", checked ? "true" : "false");
    options.onChange?.(checked);
  });
  wrapper.appendChild(control);
  if (options.label) wrapper.appendChild(el("span", { className: "switch-label", text: options.label }));
  exposeControl(wrapper, control);
  return wrapper;
}
