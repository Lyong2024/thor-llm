import type { Ctx } from "../core/types.js";
import { renderUsage } from "../components/platform/usage/usage-controller.js";

export async function render(ctx: Ctx): Promise<Node> {
  return renderUsage(ctx);
}
