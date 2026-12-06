import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { PAGE_KIT_GUIDE } from "./guide.js";

const PROMPT = readFileSync(
  join(import.meta.dirname, "../../agent-runtime/src/lonora_agent/prompts/tools_prompt.py"),
  "utf8",
);

describe("the page kit guide", () => {
  it("is the text save_page returns for help", () => {
    const copy = /PAGE_KIT_GUIDE = """([\s\S]*?)"""/.exec(PROMPT);
    expect(copy?.[1]).toBe(PAGE_KIT_GUIDE);
  });
});
