import { api } from "../../../core/api.js";
import { clear, el, frag } from "../../../core/dom.js";
import { button } from "../../button.js";
import { toast } from "../../toast.js";
import { fieldControl, group, sectionHead } from "../controls.js";
import { errorText, mergeSettings, validateCustomJson } from "../shared.js";
function downloadJson(filename, data) {
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = el("a", {
        attrs: { href: url, download: filename },
        style: { display: "none" },
    });
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function chooseJsonFile(onFile) {
    const picker = el("input", {
        attrs: { type: "file", accept: ".json,application/json" },
        style: { display: "none" },
    });
    picker.addEventListener("change", () => {
        const file = picker.files?.[0];
        picker.remove();
        if (file)
            onFile(file);
    });
    picker.addEventListener("cancel", () => picker.remove());
    document.body.appendChild(picker);
    picker.click();
}
export function buildImportExportSection(ctx) {
    const exportSettingsBtn = button({
        label: "导出设置",
        icon: "download",
        variant: "secondary",
    });
    exportSettingsBtn.addEventListener("click", () => {
        downloadJson("thor-llm-settings.json", ctx.draft);
        toast("已导出设置", "success");
    });
    const importSettingsBtn = button({
        label: "导入设置",
        icon: "upload",
        variant: "secondary",
    });
    async function importSettingsFile(file) {
        try {
            const text = await file.text();
            const parsed = JSON.parse(text);
            if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
                throw new Error("文件内容必须是 JSON 对象");
            }
            ctx.draft = mergeSettings(ctx.draft, parsed);
            ctx.customJsonError = validateCustomJson(ctx.draft.custom_json);
            ctx.paintCustomJsonError();
            ctx.syncAll();
            ctx.previewCustomCss();
            ctx.refreshDirty();
            toast("设置已导入，请检查后点击保存", "success");
        }
        catch (error) {
            toast(`导入设置失败：${errorText(error)}`, "danger");
        }
    }
    importSettingsBtn.addEventListener("click", () => {
        chooseJsonFile((file) => void importSettingsFile(file));
    });
    const convSelect = el("select", { className: "control" });
    const exportConvBtn = button({
        label: "导出对话",
        icon: "download",
        variant: "secondary",
    });
    const refreshConvBtn = button({
        label: "刷新列表",
        icon: "refresh",
        variant: "ghost",
        size: "sm",
    });
    const convErrorEl = el("p", { className: "sm-inline-error", attrs: { role: "alert" } });
    function paintConversationOptions(selectedId) {
        clear(convSelect);
        if (ctx.conversations.length === 0) {
            convSelect.appendChild(el("option", { text: "暂无对话", attrs: { value: "" } }));
            convSelect.disabled = true;
        }
        else {
            for (const conv of ctx.conversations) {
                convSelect.appendChild(el("option", {
                    text: conv.title || `对话 #${conv.id}`,
                    attrs: { value: String(conv.id) },
                }));
            }
            convSelect.disabled = false;
        }
        if (selectedId !== undefined)
            convSelect.value = String(selectedId);
        exportConvBtn.disabled = ctx.conversations.length === 0;
        convErrorEl.textContent = ctx.convError;
        convErrorEl.hidden = !ctx.convError;
    }
    async function refreshConversations(trigger, selectId) {
        if (trigger)
            trigger.disabled = true;
        try {
            const list = await api("/api/ui/conversations");
            ctx.conversations = list;
            ctx.convError = "";
            paintConversationOptions(selectId);
        }
        catch (error) {
            ctx.convError = errorText(error);
            paintConversationOptions(selectId);
            toast(`对话列表加载失败：${ctx.convError}`, "danger");
        }
        finally {
            if (trigger)
                trigger.disabled = false;
        }
    }
    async function exportConversation() {
        const rawId = convSelect.value;
        if (!rawId) {
            toast("请选择要导出的对话", "warning");
            return;
        }
        const id = Number(rawId);
        if (!Number.isFinite(id))
            return;
        exportConvBtn.disabled = true;
        try {
            const detail = await api(`/api/ui/conversations/${id}`);
            const payload = {
                title: detail.title,
                messages: (detail.messages ?? []).map((item) => ({ role: item.role, content: item.content })),
            };
            downloadJson(`thor-llm-conversation-${id}.json`, payload);
            toast("已导出对话", "success");
        }
        catch (error) {
            toast(`导出对话失败：${errorText(error)}`, "danger");
        }
        finally {
            exportConvBtn.disabled = ctx.conversations.length === 0;
        }
    }
    exportConvBtn.addEventListener("click", () => void exportConversation());
    refreshConvBtn.addEventListener("click", () => void refreshConversations(refreshConvBtn));
    paintConversationOptions();
    return frag(sectionHead("导入 / 导出", "导入导出设置，或将对话导出为 JSON 文件。"), group("设置", "导出当前设置草稿，或将已导出的设置合并到当前草稿（需点击保存才会持久生效）。", el("div", { className: "sm-io-actions" }, exportSettingsBtn, importSettingsBtn)), group("对话", "选择当前账号的对话并导出为 { title, messages } 格式的 JSON 文件。", el("div", { className: "sm-io-row" }, fieldControl("当前账号的对话", convSelect), exportConvBtn, refreshConvBtn), convErrorEl));
}
