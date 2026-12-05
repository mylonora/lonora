// The page check as a long-lived process for the Python server (lonora_agent/pages/checker.py).
// `node page-check.mjs --serve` reads one JSON request per line, {"id", "source"}, and writes one
// JSON response per line, {"id", "problems", "code", "abilities"}, in the order they came.
import { createInterface } from "node:readline";
import { checkPageSource } from "./validate.js";

type Problem = { line: number; column: number; message: string; severity: "error" | "warning" };

// The check writes "line 3, column 5: ...", "line 3: ..." or a bare message; 0 means unknown.
const LOCATED = /^line (\d+)(?:, column (\d+))?: ([\s\S]*)$/;

function problem(text: string, severity: Problem["severity"]): Problem {
  const match = LOCATED.exec(text);
  return match
    ? { line: Number(match[1]), column: Number(match[2] ?? 0), message: match[3]!, severity }
    : { line: 0, column: 0, message: text, severity };
}

export function checkRequest(source: string) {
  const check = checkPageSource(source);
  return check.ok
    ? {
        problems: (check.warnings ?? []).map((text) => problem(text, "warning")),
        code: check.code,
        abilities: check.abilities,
      }
    : { problems: check.errors.map((text) => problem(text, "error")), code: null, abilities: [] };
}

if (process.argv.includes("--serve")) {
  createInterface({ input: process.stdin, crlfDelay: Number.POSITIVE_INFINITY }).on(
    "line",
    (line) => {
      const { id, source } = JSON.parse(line) as { id: number; source: string };
      process.stdout.write(`${JSON.stringify({ id, ...checkRequest(source) })}\n`);
    },
  );
}
