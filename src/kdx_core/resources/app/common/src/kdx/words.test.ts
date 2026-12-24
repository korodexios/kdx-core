import { expect, test } from "vitest";

import { moduleWords, ownWords } from "./words";
import type { Words } from "./words";

const FILES = {
  "../locales/sk/app.json": { "Welcome to the shelf": "Vitajte pri poličke" },
  "../locales/de/app.json": { "Welcome to the shelf": "Willkommen am Regal" },
};

test("the app's own words come in the first language that has them", () => {
  expect(ownWords(["fr", "sk-SK", "de"], FILES)).toEqual(FILES["../locales/sk/app.json"]);
  expect(ownWords(["de"], FILES)).toEqual(FILES["../locales/de/app.json"]);
});

test("a reader of English gets the text as written, not the next language", () => {
  expect(ownWords(["en-GB", "sk"], FILES)).toEqual({});
  expect(ownWords(["fr"], FILES)).toEqual({});
});

test("the words of every module are read from the manifest", () => {
  const modules: { messages?: Words }[] = [{ messages: { waiting: "čaká" } }, {}, { messages: { held: "drží" } }];
  expect(moduleWords({ modules })).toEqual({ waiting: "čaká", held: "drží" });
  expect(moduleWords(null)).toEqual({});
});
