import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { lnPalette } from "./tokens.js";

const DART = readFileSync(
  join(import.meta.dirname, "../../../apps/android/lib/design/tokens.dart"),
  "utf8",
);

/** `static const <name> = LnPalette(...)` in tokens.dart, as CSS colours. */
function dartPalette(name: string): Record<string, string> {
  const block = new RegExp(`static const ${name} = LnPalette\\(([\\s\\S]*?)\\n  \\);`).exec(DART);
  if (!block) throw new Error(`LnPalette.${name} is not in tokens.dart`);
  const colours: Record<string, string> = {};
  for (const [, role, argb] of block[1]!.matchAll(/^\s*(\w+): Color\(0x([0-9A-Fa-f]{8})\)/gm)) {
    const alpha = argb!.slice(0, 2).toUpperCase();
    colours[role!] = `#${argb!.slice(2).toUpperCase()}${alpha === "FF" ? "" : alpha}`;
  }
  return colours;
}

describe("tokens.ts", () => {
  it.each(["light", "dark"] as const)("matches LnPalette.%s in tokens.dart", (name) => {
    const dart = dartPalette(name);
    expect(Object.keys(dart).length).toBeGreaterThan(40);
    expect(lnPalette[name]).toEqual(dart);
  });
});
