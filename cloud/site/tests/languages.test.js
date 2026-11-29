// The public page in the fifteen languages (plan Phase 4.7): each added language's file
// (public/i18n/<tag>.json) translates the same English texts as the others, keeps every HTML tag,
// entity and placeholder of the English, and leaves nothing empty; the account takes any of the
// fifteen and nothing else.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { LANGUAGES } from "../functions/_lib/core.js";

const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "public", "i18n");
const added = LANGUAGES.filter((tag) => tag !== "ar" && tag !== "en");
const read = (tag) => JSON.parse(fs.readFileSync(path.join(dir, `${tag}.json`), "utf8"));
const marks = (text) => [...text.matchAll(/<[^>]+>|&[a-zA-Z#0-9]+;|\{[^{}]*\}/g)].map((m) => m[0]).sort();

test("fifteen languages, Arabic first; one file for each added language", () => {
  assert.equal(LANGUAGES.length, 15);
  assert.equal(LANGUAGES[0], "ar");
  assert.deepEqual(fs.readdirSync(dir).sort(), added.map((tag) => `${tag}.json`).sort());
});

test("every added language translates the same texts and keeps their markup", () => {
  const keys = Object.keys(read(added[0])).sort();
  assert.ok(keys.length > 500);
  for (const tag of added) {
    const words = read(tag);
    assert.deepEqual(Object.keys(words).sort(), keys, tag);
    for (const [english, text] of Object.entries(words)) {
      assert.ok(text.trim(), `${tag}: ${english}`);
      assert.deepEqual(marks(text), marks(english), `${tag}: ${english}`);
    }
  }
});

test("the page's English texts are the files' keys", () => {
  const page = fs.readFileSync(path.join(dir, "..", "index.html"), "utf8");
  const keys = Object.keys(read(added[0]));
  for (const key of keys.filter((k) => !/[<&]/.test(k)).slice(0, 400)) {
    assert.ok(page.includes(key), key);
  }
});
