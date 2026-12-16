import { el, icon } from "../core/dom.js";
export function withSecretToggle(control, label = "密码") {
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
    const paint = () => {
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
function fieldLabel(text) {
    return el("span", { className: "field-label", text });
}
function exposeControl(host, control) {
    Object.defineProperty(host, "control", { value: control, enumerable: false, configurable: true });
}
export function input(options) {
    const field = el("label", { className: "field" });
    if (options.label)
        field.appendChild(fieldLabel(options.label));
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
    if (options.value !== undefined)
        control.value = String(options.value);
    if (options.disabled)
        control.disabled = true;
    if (options.onInput)
        control.addEventListener("input", () => options.onInput?.(control.value));
    if ((options.type ?? "text") === "password") {
        field.appendChild(withSecretToggle(control, options.label ?? "密码"));
    }
    else {
        field.appendChild(control);
    }
    if (options.hint)
        field.appendChild(el("span", { className: "field-hint", text: options.hint }));
    exposeControl(field, control);
    return field;
}
export function select(options) {
    const field = el("label", { className: "field" });
    if (options.label)
        field.appendChild(fieldLabel(options.label));
    const control = el("select", {
        className: "control",
        attrs: { name: options.name },
    });
    for (const option of options.options) {
        const item = typeof option === "string" ? { value: option, label: option } : option;
        const node = el("option", { text: item.label, attrs: { value: item.value } });
        if (item.value === options.value)
            node.selected = true;
        control.appendChild(node);
    }
    if (options.disabled)
        control.disabled = true;
    if (options.onChange)
        control.addEventListener("change", () => options.onChange?.(control.value));
    field.appendChild(control);
    if (options.hint)
        field.appendChild(el("span", { className: "field-hint", text: options.hint }));
    exposeControl(field, control);
    return field;
}
export function checkbox(options) {
    const wrapper = el("label", { className: "checkbox" });
    const control = el("input", { attrs: { type: "checkbox" } });
    control.checked = options.checked ?? false;
    if (options.disabled)
        control.disabled = true;
    if (options.onChange)
        control.addEventListener("change", () => options.onChange?.(control.checked));
    wrapper.append(control, el("span", { text: options.label }));
    exposeControl(wrapper, control);
    return wrapper;
}
export function switchControl(options) {
    let checked = options.checked ?? false;
    const wrapper = el("div", { className: "switch-field" });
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
    if (checked)
        control.classList.add("is-on");
    if (options.disabled)
        control.disabled = true;
    control.addEventListener("click", () => {
        if (control.disabled)
            return;
        checked = !checked;
        control.classList.toggle("is-on", checked);
        control.setAttribute("aria-checked", checked ? "true" : "false");
        options.onChange?.(checked);
    });
    wrapper.appendChild(control);
    if (options.label)
        wrapper.appendChild(el("span", { className: "switch-label", text: options.label }));
    exposeControl(wrapper, control);
    return wrapper;
}
