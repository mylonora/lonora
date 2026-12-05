// Builds the two files the server image ships in /app/page-kit (09 §9.4.1).
import { mkdir, writeFile } from "node:fs/promises";
import { build } from "esbuild";
import { buildPageRuntime } from "./runtime-build.js";

const dist = new URL("../dist/", import.meta.url);
await mkdir(dist, { recursive: true });
await writeFile(new URL("page-runtime.js", dist), await buildPageRuntime());
await build({
  entryPoints: [new URL("./check-serve.ts", import.meta.url).pathname],
  outfile: new URL("page-check.mjs", dist).pathname,
  bundle: true,
  format: "esm",
  platform: "node",
  // The server image runs the Debian nodejs package (Node 18).
  target: "node18",
  legalComments: "eof",
  logLevel: "warning",
});
