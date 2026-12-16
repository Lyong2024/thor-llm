import { el } from "../../core/dom.js";

export interface NumberStepperOptions {
  value: number;
  step?: number;
  min?: number;
  max?: number;
  integer?: boolean;
  name?: string;
  ariaLabel?: string;
  disabled?: boolean;
  onInput?: (value: number) => void;
}

export interface NumberStepperHandle {
  element: HTMLElement;
  input: HTMLInputElement;
  getValue(): number;
  setValue(value: number): void;
  setDisabled(disabled: boolean): void;
}

function countDecimals(step: number): number {
  const text = String(step);
  const expIndex = text.indexOf("e-");
  if (expIndex >= 0) {
    const base = text.slice(0, expIndex);
    const exp = Number(text.slice(expIndex + 2));
    const dot = base.indexOf(".");
    const baseDecimals = dot >= 0 ? base.length - dot - 1 : 0;
    return baseDecimals + (Number.isFinite(exp) ? exp : 0);
  }
  const dot = text.indexOf(".");
  return dot >= 0 ? text.length - dot - 1 : 0;
}

function roundTo(value: number, decimals: number): number {
  if (decimals <= 0) return Math.round(value);
  const factor = 10 ** decimals;
  return Math.round((value + Number.EPSILON) * factor) / factor;
}

export function createNumberStepper(options: NumberStepperOptions): NumberStepperHandle {
  const step = options.step ?? 1;
  const integer = options.integer ?? Number.isInteger(step);
  const decimals = integer ? 0 : countDecimals(step);
  const fallback = Number.isFinite(options.value) ? options.value : 0;

  const clamp = (raw: number): number => {
    let next = Number.isFinite(raw) ? raw : fallback;
    if (integer) next = Math.round(next);
    if (options.min !== undefined) next = Math.max(options.min, next);
    if (options.max !== undefined) next = Math.min(options.max, next);
    return roundTo(next, decimals);
  };

  const format = (raw: number): string => {
    const next = roundTo(raw, decimals);
    return integer ? String(Math.round(next)) : String(next);
  };

  let value = clamp(options.value);
  let disabled = options.disabled ?? false;

  const suffix = options.ariaLabel ? ` ${options.ariaLabel}` : "";
  const minus = el("button", {
    className: "sm-stepper-btn",
    text: "−",
    attrs: { type: "button", "aria-label": `减少${suffix}` },
  });
  const plus = el("button", {
    className: "sm-stepper-btn",
    text: "+",
    attrs: { type: "button", "aria-label": `增加${suffix}` },
  });
  const input = el("input", {
    className: "sm-stepper-input",
    attrs: {
      type: "number",
      name: options.name,
      step: String(step),
      min: options.min,
      max: options.max,
      inputmode: integer ? "numeric" : "decimal",
      "aria-label": options.ariaLabel ?? options.name ?? "数值",
      autocomplete: "off",
    },
  });
  input.value = format(value);

  const paint = (): void => {
    input.disabled = disabled;
    const atMin = options.min !== undefined && value <= options.min;
    const atMax = options.max !== undefined && value >= options.max;
    minus.disabled = disabled || atMin;
    plus.disabled = disabled || atMax;
    element.classList.toggle("is-disabled", disabled);
  };

  const emit = (): void => {
    paint();
    options.onInput?.(value);
  };

  const apply = (raw: number, writeInput: boolean): void => {
    value = clamp(raw);
    if (writeInput) input.value = format(value);
    emit();
  };

  const nudge = (direction: number): void => {
    if (disabled) return;
    const next = clamp(value + direction * step);
    if (next === value) {
      paint();
      return;
    }
    apply(next, true);
  };

  minus.addEventListener("click", () => nudge(-1));
  plus.addEventListener("click", () => nudge(1));

  input.addEventListener("input", () => {
    const raw = input.value.trim();
    if (raw === "" || raw === "-" || raw === "." || raw === "-.") return;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) return;
    apply(parsed, false);
  });
  input.addEventListener("blur", () => {
    input.value = format(value);
    paint();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowUp") {
      event.preventDefault();
      nudge(1);
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      nudge(-1);
    } else if (event.key === "Enter") {
      event.preventDefault();
      input.blur();
    }
  });

  const element = el("div", { className: "sm-stepper" }, minus, input, plus);
  paint();

  return {
    element,
    input,
    getValue: () => value,
    setValue(next: number): void {
      value = clamp(next);
      input.value = format(value);
      paint();
    },
    setDisabled(next: boolean): void {
      disabled = next;
      paint();
    },
  };
}
