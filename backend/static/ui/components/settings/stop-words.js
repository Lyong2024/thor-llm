import { clear, el, icon } from "../../core/dom.js";
import { button } from "../button.js";
import { toast } from "../toast.js";
export function buildStopWordsEditor(ctx) {
    const chipsHost = el("div", { className: "sm-chips" });
    const stopInput = el("input", {
        className: "control",
        attrs: {
            type: "text",
            placeholder: "输入停止词，按 Enter 或逗号添加",
            autocomplete: "off",
        },
    });
    function paintStops() {
        clear(chipsHost);
        const stops = ctx.draft.stop;
        if (stops.length === 0) {
            chipsHost.appendChild(el("span", { className: "field-hint", text: "暂无停止词" }));
            return;
        }
        stops.forEach((word, index) => {
            const remove = el("button", {
                className: "sm-chip-remove",
                attrs: { type: "button", "aria-label": `移除停止词 ${word}` },
            }, icon("x", { size: 12 }));
            remove.addEventListener("click", () => {
                ctx.draft.stop.splice(index, 1);
                paintStops();
                ctx.refreshDirty();
            });
            chipsHost.appendChild(el("span", { className: "sm-chip" }, el("span", { className: "sm-chip-text", text: word }), remove));
        });
    }
    function addStops(raw) {
        const parts = raw
            .split(/[,\n]/)
            .map((item) => item.trim())
            .filter(Boolean);
        if (parts.length === 0)
            return;
        let changed = false;
        for (const part of parts) {
            if (ctx.draft.stop.length >= 8) {
                toast("停止词最多 8 个", "warning");
                break;
            }
            if (!ctx.draft.stop.includes(part)) {
                ctx.draft.stop.push(part);
                changed = true;
            }
        }
        stopInput.value = "";
        if (changed) {
            paintStops();
            ctx.refreshDirty();
        }
    }
    stopInput.addEventListener("keydown", (event) => {
        if (event.isComposing)
            return;
        if (event.key === "Enter" || event.key === ",") {
            event.preventDefault();
            addStops(stopInput.value);
        }
    });
    const addStopBtn = button({
        label: "添加",
        icon: "plus",
        size: "sm",
        onClick: () => addStops(stopInput.value),
    });
    ctx.syncers.push(paintStops);
    paintStops();
    return el("div", { className: "sm-stop" }, el("span", { className: "field-label", text: "停止词" }), chipsHost, el("div", { className: "sm-stop-row" }, stopInput, addStopBtn), el("span", {
        className: "field-hint",
        text: "模型遇到这些字符串时停止生成，最多 8 个；按 Enter 或逗号添加。",
    }));
}
