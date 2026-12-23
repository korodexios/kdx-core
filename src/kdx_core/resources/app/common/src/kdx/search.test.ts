import { expect, test } from "vitest";

import { askedIn, marked } from "./search";

const hits = (text: string, question: string) => marked(text, question).filter((piece) => piece.hit).map((piece) => piece.text);

test("the question goes into the route", () => {
  expect(askedIn("/api/v1/shop/find", "a & b")).toBe("/api/v1/shop/find?q=a%20%26%20b");
  expect(askedIn("/api/v1/shop/find?in=wiki", "x")).toBe("/api/v1/shop/find?in=wiki&q=x");
});

test("words are marked whatever their case and accents", () => {
  expect(hits("Voda pre Skleník a skleníky", "SKLENIK voda")).toEqual(["Voda", "Skleník", "skleník"]);
  expect(marked("Voda", "")).toEqual([{ text: "Voda", hit: false }]);
  expect(marked("Kľúč tu", "kluc").map((piece) => piece.text).join("")).toBe("Kľúč tu");
});
