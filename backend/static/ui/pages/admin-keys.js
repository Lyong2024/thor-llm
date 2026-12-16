import { renderKeys } from "../components/platform/api-keys/keys-controller.js";
export async function render(ctx) {
    return renderKeys(ctx, "admin");
}
