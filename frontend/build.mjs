import { execFileSync } from "node:child_process";
import { cpSync, mkdirSync, rmSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const backend = join(here, "..", "backend");
const out = join(backend, "static", "ui");
const templates = join(backend, "templates");
const tsc = join(here, "node_modules", "typescript", "bin", "tsc");

rmSync(out, { recursive: true, force: true });
rmSync(templates, { recursive: true, force: true });
mkdirSync(join(out, "styles"), { recursive: true });
mkdirSync(templates, { recursive: true });
execFileSync(process.execPath, [tsc, "-p", here], {
  cwd: here,
  stdio: "inherit",
});
for (const name of ["manifest.webmanifest", "sw.js", "icon.svg"]) {
  cpSync(join(here, "src", name), join(out, name));
}
cpSync(join(here, "src", "styles"), join(out, "styles"), { recursive: true });
// Static HTML templates consumed by backend/app.py (render_template).
cpSync(join(here, "src", "index.html"), join(templates, "dashboard.html"));
cpSync(join(here, "src", "chat.html"), join(templates, "chat.html"));

const katex = join(here, "node_modules", "katex", "dist");
mkdirSync(join(out, "vendor", "katex"), { recursive: true });
for (const name of ["katex.min.css", "katex.min.js"]) {
  cpSync(join(katex, name), join(out, "vendor", "katex", name));
}
cpSync(join(katex, "fonts"), join(out, "vendor", "katex", "fonts"), { recursive: true });

const pdf = join(here, "node_modules", "pdfjs-dist", "legacy", "build");
mkdirSync(join(out, "vendor", "pdfjs"), { recursive: true });
for (const name of ["pdf.min.mjs", "pdf.worker.min.mjs"]) {
  cpSync(join(pdf, name), join(out, "vendor", "pdfjs", name));
}

console.log("built", out);
