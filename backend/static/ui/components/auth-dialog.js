import { ApiError, api } from "../core/api.js";
import { brandLogo } from "../core/brand.js";
import { el, icon } from "../core/dom.js";
import { FORGOT_PASSWORD_DOC, LEGAL_DOCS } from "../core/legal.js";
let activeClose = null;
let activeInfoClose = null;
function linkButton(text, onClick) {
    const button = el("button", {
        className: "auth-link-button",
        text,
        attrs: { type: "button" },
    });
    button.addEventListener("click", onClick);
    return button;
}
function openInfoModal(doc) {
    if (activeInfoClose) {
        const previous = activeInfoClose;
        activeInfoClose = null;
        previous();
    }
    const overlay = el("div", {
        className: "auth-info-overlay",
        attrs: { role: "dialog", "aria-modal": "true", "aria-labelledby": "auth-info-title" },
    });
    const modal = el("div", { className: "auth-info-modal", attrs: { tabindex: "-1" } });
    const closeBtn = el("button", {
        className: "auth-close",
        attrs: { type: "button", "aria-label": "关闭", title: "关闭" },
    });
    closeBtn.appendChild(icon("x", { size: 18 }));
    const head = el("div", { className: "auth-info-head" }, el("h2", { className: "auth-info-title", text: doc.title, attrs: { id: "auth-info-title" } }), el("p", { className: "auth-info-subtitle", text: doc.subtitle }));
    const body = el("div", { className: "auth-info-body" });
    for (const section of doc.sections) {
        body.appendChild(el("h3", { text: section.title }));
        for (const paragraph of section.paragraphs ?? []) {
            body.appendChild(el("p", { text: paragraph }));
        }
        if (section.bullets && section.bullets.length > 0) {
            const list = el("ul");
            for (const item of section.bullets)
                list.appendChild(el("li", { text: item }));
            body.appendChild(list);
        }
        if (section.code && section.code.length > 0) {
            const pre = el("pre", { className: "auth-info-code" });
            pre.textContent = section.code.join("\n");
            body.appendChild(pre);
        }
    }
    const okButton = el("button", {
        className: "auth-info-ok",
        text: "我知道了",
        attrs: { type: "button" },
    });
    const foot = el("div", { className: "auth-info-foot" }, okButton);
    modal.append(closeBtn, head, body, foot);
    overlay.appendChild(modal);
    function onKey(event) {
        if (event.key === "Escape") {
            event.preventDefault();
            close();
        }
    }
    function close() {
        if (!overlay.isConnected)
            return;
        document.removeEventListener("keydown", onKey);
        overlay.remove();
        if (activeInfoClose === close)
            activeInfoClose = null;
    }
    closeBtn.addEventListener("click", close);
    okButton.addEventListener("click", close);
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay)
            close();
    });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(overlay);
    activeInfoClose = close;
    okButton.focus();
}
function passwordField(label, name, autocomplete) {
    const field = el("label", { className: "auth-field" });
    field.appendChild(el("span", { className: "auth-label", text: label }));
    const wrapper = el("div", { className: "auth-password" });
    const control = el("input", {
        className: "auth-input",
        attrs: { type: "password", name, autocomplete, placeholder: "输入密码", required: true },
    });
    const toggle = el("button", {
        className: "auth-eye",
        attrs: { type: "button", "aria-label": "显示密码", title: "显示密码" },
    });
    let visible = false;
    const paint = () => {
        toggle.replaceChildren(icon(visible ? "eyeOff" : "eye", { size: 17 }));
        const text = visible ? "隐藏密码" : "显示密码";
        toggle.setAttribute("aria-label", text);
        toggle.setAttribute("title", text);
        control.type = visible ? "text" : "password";
    };
    toggle.addEventListener("click", () => {
        visible = !visible;
        paint();
    });
    paint();
    wrapper.append(control, toggle);
    field.appendChild(wrapper);
    return { field, control };
}
function switchRow(prompt, actionLabel, onClick) {
    const row = el("div", { className: "auth-switch" });
    row.appendChild(el("span", { text: prompt }));
    const link = el("button", {
        className: "auth-switch-link",
        text: actionLabel,
        attrs: { type: "button" },
    });
    link.addEventListener("click", onClick);
    row.appendChild(link);
    return row;
}
function describeError(error) {
    if (error instanceof ApiError) {
        if (error.status === 0)
            return "网络连接失败，请稍后重试";
        return error.message || "请求失败，请稍后重试";
    }
    if (error instanceof Error && error.message)
        return error.message;
    return "请求失败，请稍后重试";
}
export function openAuthDialog(options) {
    if (activeClose) {
        const previous = activeClose;
        activeClose = null;
        previous();
    }
    const mode = options.mode;
    const siteName = options.siteName?.trim() || "Thor LLM";
    const isSetup = mode === "setup";
    const isLogin = mode === "login";
    const dismissible = !isSetup;
    const title = mode === "setup" ? "系统初始化" : mode === "login" ? `登录 ${siteName}` : "注册";
    const subtitle = mode === "setup"
        ? "创建管理员账号，开始使用本地模型对话。"
        : mode === "login"
            ? "欢迎回来，请登录您的账号继续对话。"
            : "创建一个新账号，开始使用本地模型对话。";
    const submitLabel = mode === "setup" ? "初始化" : mode === "login" ? "登录" : "注册";
    const overlay = el("div", {
        className: `auth-overlay auth-mode-${mode}`,
        attrs: { role: "dialog", "aria-modal": "true", "aria-labelledby": "auth-title" },
    });
    const modal = el("div", { className: "auth-modal" });
    if (dismissible) {
        const closeBtn = el("button", {
            className: "auth-close",
            attrs: { type: "button", "aria-label": "关闭", title: "关闭" },
        });
        closeBtn.appendChild(icon("x", { size: 18 }));
        closeBtn.addEventListener("click", () => close());
        modal.appendChild(closeBtn);
    }
    const head = el("div", { className: "auth-head" });
    const logo = el("div", { className: "auth-logo" });
    logo.appendChild(brandLogo({ size: 46 }));
    head.append(logo, el("h1", { className: "auth-title", text: title, attrs: { id: "auth-title" } }), el("p", { className: "auth-subtitle", text: subtitle }));
    modal.appendChild(head);
    const form = el("form", { className: "auth-form", attrs: { novalidate: true } });
    const usernameField = el("label", { className: "auth-field" });
    usernameField.appendChild(el("span", { className: "auth-label", text: "用户名" }));
    const username = el("input", {
        className: "auth-input",
        attrs: {
            type: "text",
            name: "username",
            autocomplete: "username",
            placeholder: "输入用户名",
            required: true,
        },
    });
    if (isSetup)
        username.value = options.setupUsername ?? "Lyong";
    usernameField.appendChild(username);
    form.appendChild(usernameField);
    const password = passwordField("密码", "password", isLogin ? "current-password" : "new-password");
    form.appendChild(password.field);
    const confirmField = isSetup || mode === "register" ? passwordField("确认密码", "confirm", "new-password") : null;
    if (confirmField)
        form.appendChild(confirmField.field);
    if (isLogin) {
        const forgotRow = el("div", { className: "auth-forgot-row" }, linkButton("忘记密码？", () => openInfoModal(FORGOT_PASSWORD_DOC)));
        form.appendChild(forgotRow);
    }
    let consent = null;
    if (mode === "register") {
        const consentRow = el("div", { className: "auth-consent" });
        const consentLabel = el("label", { className: "auth-consent-check" });
        consent = el("input", {
            attrs: { type: "checkbox", name: "consent" },
        });
        consentLabel.append(consent, el("span", { text: "我已阅读并同意" }));
        consentRow.append(consentLabel, linkButton("服务条款", () => openInfoModal(LEGAL_DOCS.terms)), el("span", { className: "auth-consent-text", text: "与" }), linkButton("隐私政策", () => openInfoModal(LEGAL_DOCS.privacy)));
        form.appendChild(consentRow);
    }
    const formError = el("p", { className: "auth-error", attrs: { role: "alert" } });
    form.appendChild(formError);
    const submit = el("button", {
        className: "auth-submit",
        text: submitLabel,
        attrs: { type: "submit" },
    });
    form.appendChild(submit);
    if (mode === "login" && options.registrationOpen) {
        form.appendChild(switchRow("还没有账号？", "立即注册", () => {
            openAuthDialog({ ...options, mode: "register" });
        }));
    }
    else if (mode === "register") {
        form.appendChild(switchRow("已有账号？", "去登录", () => {
            openAuthDialog({ ...options, mode: "login" });
        }));
    }
    modal.appendChild(form);
    if (mode !== "register") {
        const legalNote = el("p", { className: "auth-legal-note" });
        legalNote.append(document.createTextNode(mode === "setup" ? "初始化即表示你同意 " : "登录即表示你同意 "));
        legalNote.append(linkButton("服务条款", () => openInfoModal(LEGAL_DOCS.terms)), document.createTextNode(" 与 "), linkButton("隐私政策", () => openInfoModal(LEGAL_DOCS.privacy)));
        modal.appendChild(legalNote);
    }
    overlay.appendChild(modal);
    let closed = false;
    let previousFocus = null;
    function onKeydown(event) {
        if (event.key === "Escape" && dismissible && !activeInfoClose) {
            event.preventDefault();
            close();
        }
    }
    function close() {
        if (closed)
            return;
        closed = true;
        if (activeInfoClose) {
            const closeInfo = activeInfoClose;
            activeInfoClose = null;
            closeInfo();
        }
        document.removeEventListener("keydown", onKeydown);
        overlay.remove();
        const restore = previousFocus;
        previousFocus = null;
        if (restore && document.contains(restore) && !overlay.contains(restore)) {
            restore.focus();
        }
        if (activeClose === close)
            activeClose = null;
        options.onClose?.();
    }
    let pending = false;
    function setPending(value) {
        pending = value;
        submit.disabled = value;
        submit.textContent = value ? "请稍候…" : submitLabel;
        form.setAttribute("aria-busy", value ? "true" : "false");
        username.disabled = value;
        password.control.disabled = value;
        if (confirmField)
            confirmField.control.disabled = value;
        if (consent)
            consent.disabled = value;
    }
    async function send() {
        if (pending)
            return;
        formError.textContent = "";
        const name = username.value.trim();
        const secret = password.control.value;
        if (!name) {
            formError.textContent = "请输入用户名";
            username.focus();
            return;
        }
        if (!secret) {
            formError.textContent = "请输入密码";
            password.control.focus();
            return;
        }
        if (!isLogin && secret.length < 8) {
            formError.textContent = "密码至少需要 8 个字符";
            password.control.focus();
            return;
        }
        if (confirmField) {
            const again = confirmField.control.value;
            if (!again) {
                formError.textContent = "请再次输入密码";
                confirmField.control.focus();
                return;
            }
            if (again !== secret) {
                formError.textContent = "两次输入的密码不一致";
                confirmField.control.focus();
                return;
            }
        }
        if (mode === "register" && consent && !consent.checked) {
            formError.textContent = "请先阅读并同意《服务条款》与《隐私政策》";
            consent.focus();
            return;
        }
        setPending(true);
        try {
            if (mode === "setup") {
                await api("/api/ui/setup", { method: "POST", body: { username: name, password: secret } });
            }
            else if (mode === "register") {
                await api("/api/ui/register", { method: "POST", body: { username: name, password: secret } });
            }
            else {
                await api("/api/ui/login", { method: "POST", body: { username: name, password: secret } });
            }
            const done = options.onSuccess;
            close();
            done?.();
        }
        catch (error) {
            formError.textContent = describeError(error);
            if (!closed)
                setPending(false);
        }
    }
    form.addEventListener("submit", (event) => {
        event.preventDefault();
        void send();
    });
    overlay.addEventListener("click", (event) => {
        if (event.target === overlay && dismissible)
            close();
    });
    document.addEventListener("keydown", onKeydown);
    const host = options.container ?? document.body;
    host.appendChild(overlay);
    previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    activeClose = close;
    username.focus();
    if (isSetup)
        username.select();
}
