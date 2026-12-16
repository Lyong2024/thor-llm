import type { Ctx } from "../core/types.js";
import { renderKeys } from "../components/platform/api-keys/keys-controller.js";

export async function render(ctx: Ctx): Promise<Node> {
  return renderKeys(ctx, "admin");
}
