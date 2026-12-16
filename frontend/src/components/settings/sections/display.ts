import { el, frag } from "../../../core/dom.js";
import { group, sectionHead, toggleRow } from "../controls.js";
import type { SettingsContext } from "../types.js";

export function buildDisplaySection(ctx: SettingsContext): Node {
  const toggles = el(
    "div",
    { className: "sm-toggle-list" },
    toggleRow(ctx, "显示生成统计", "show_message_stats", "在助手消息底部显示 token 数与生成速度。"),
    toggleRow(ctx, "思考中显示", "show_thought_in_progress", "在模型思考期间显示折叠的思考过程。"),
    toggleRow(ctx, "用户消息按 Markdown 渲染", "render_user_content_as_markdown", "关闭后用户输入按纯文本显示。"),
    toggleRow(ctx, "思考内容按 Markdown 渲染", "render_thinking_as_markdown", "将思考过程内容按 Markdown 渲染。"),
    toggleRow(ctx, "代码块全高", "full_height_code_blocks", "代码块不限制最大高度，完整展开显示。"),
    toggleRow(ctx, "禁用自动滚动", "disable_auto_scroll", "流式生成时不再自动滚动到底部。"),
    toggleRow(ctx, "桌面端常显侧边栏", "always_show_sidebar_on_desktop", "桌面宽屏下默认展开左侧会话栏。"),
    toggleRow(ctx, "显示原始模型名", "show_raw_model_names", "模型信息中显示未经映射的原始模型标识。"),
    toggleRow(ctx, "显示量化信息", "show_model_quantization", "模型信息中显示量化 / 精度信息。"),
    toggleRow(ctx, "显示模型标签", "show_model_tags", "模型信息中显示模型标签。"),
    toggleRow(ctx, "显示构建版本", "show_build_version", "模型信息中显示引擎构建版本。"),
  );

  return frag(
    sectionHead("显示", "控制对话流与模型信息的展示方式，保存后立即生效。"),
    group("消息与界面", "这些选项仅影响界面展示，不改变模型输出。", toggles),
  );
}
