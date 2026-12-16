import { el, type Child } from "../../core/dom.js";
import { createNumberStepper } from "./number-stepper.js";
import type { BoolKey, NumKey, SettingsContext } from "./types.js";

export function getNum(ctx: SettingsContext, key: NumKey): number {
  return (ctx.draft as unknown as Record<NumKey, number>)[key];
}

export function setNum(ctx: SettingsContext, key: NumKey, value: number): void {
  (ctx.draft as unknown as Record<NumKey, number>)[key] = value;
}

function getBool(ctx: SettingsContext, key: BoolKey): boolean {
  return (ctx.draft as unknown as Record<BoolKey, boolean>)[key];
}

function setBool(ctx: SettingsContext, key: BoolKey, value: boolean): void {
  (ctx.draft as unknown as Record<BoolKey, boolean>)[key] = value;
}

export function fieldControl(
  label: string,
  control: HTMLElement,
  hint?: string,
  useDiv = false,
): HTMLElement {
  const wrapper = el(useDiv ? "div" : "label", { className: "field" });
  wrapper.appendChild(el("span", { className: "field-label", text: label }));
  wrapper.appendChild(control);
  if (hint) wrapper.appendChild(el("span", { className: "field-hint", text: hint }));
  return wrapper;
}

export function sectionHead(title: string, desc: string): HTMLElement {
  return el(
    "div",
    { className: "sm-section-head" },
    el("h3", { className: "sm-section-title", text: title }),
    el("p", { className: "sm-section-desc", text: desc }),
  );
}

export function group(title: string, desc: string | null, ...children: Child[]): HTMLElement {
  const wrapper = el("div", { className: "sm-group" });
  wrapper.appendChild(el("h4", { className: "sm-group-title", text: title }));
  if (desc) wrapper.appendChild(el("p", { className: "sm-group-desc", text: desc }));
  for (const child of children) {
    if (child === null || child === undefined || child === false) continue;
    if (child instanceof Node) wrapper.appendChild(child);
    else wrapper.appendChild(document.createTextNode(String(child)));
  }
  return wrapper;
}

export interface NumberFieldOptions {
  step?: number;
  min?: number;
  max?: number;
  hint?: string;
  integer?: boolean;
}

export function numberField(
  ctx: SettingsContext,
  label: string,
  key: NumKey,
  opts: NumberFieldOptions = {},
): HTMLElement {
  const stepper = createNumberStepper({
    name: key,
    value: getNum(ctx, key),
    step: opts.step ?? 1,
    min: opts.min,
    max: opts.max,
    integer: opts.integer,
    ariaLabel: label,
    onInput: (value) => {
      setNum(ctx, key, value);
      ctx.refreshDirty();
    },
  });
  ctx.syncers.push(() => stepper.setValue(getNum(ctx, key)));
  return fieldControl(label, stepper.element, opts.hint, true);
}

export function selectField(
  ctx: SettingsContext,
  label: string,
  optionsList: Array<{ value: string; label: string }>,
  get: () => string,
  set: (value: string) => void,
  hint?: string,
): { wrapper: HTMLElement; control: HTMLSelectElement } {
  const control = el("select", { className: "control" });
  for (const option of optionsList) {
    control.appendChild(el("option", { text: option.label, attrs: { value: option.value } }));
  }
  control.value = get();
  control.addEventListener("change", () => {
    set(control.value);
    ctx.refreshDirty();
  });
  ctx.syncers.push(() => {
    control.value = get();
  });
  return { wrapper: fieldControl(label, control, hint), control };
}

export interface SwitchHandle {
  control: HTMLButtonElement;
  paint(): void;
}

export function makeSwitch(
  label: string,
  get: () => boolean,
  set: (value: boolean) => void,
  onChange?: () => void,
): SwitchHandle {
  const control = el("button", {
    className: "switch",
    attrs: {
      type: "button",
      role: "switch",
      "aria-label": label,
      "aria-checked": get() ? "true" : "false",
    },
  });
  control.appendChild(el("span", { className: "switch-knob" }));
  const paint = (): void => {
    const on = get();
    control.classList.toggle("is-on", on);
    control.setAttribute("aria-checked", on ? "true" : "false");
  };
  paint();
  control.addEventListener("click", () => {
    set(!get());
    paint();
    onChange?.();
  });
  return { control, paint };
}

export function toggleRow(
  ctx: SettingsContext,
  label: string,
  key: BoolKey,
  hint?: string,
): HTMLElement {
  const text = el(
    "div",
    { className: "sm-toggle-text" },
    el("span", { className: "sm-toggle-label", text: label }),
  );
  if (hint) text.appendChild(el("span", { className: "field-hint", text: hint }));
  const sw = makeSwitch(
    label,
    () => getBool(ctx, key),
    (value) => setBool(ctx, key, value),
    ctx.refreshDirty,
  );
  ctx.syncers.push(sw.paint);
  return el("div", { className: "sm-toggle" }, text, sw.control);
}
