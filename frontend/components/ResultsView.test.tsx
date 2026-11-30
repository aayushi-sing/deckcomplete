// @vitest-environment jsdom

import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { AnalysisResult } from "../lib/api";
import { sampleAnalysis } from "../test/fixtures/analysis";
import ResultsView from "./ResultsView";

afterEach(cleanup);

it("shows match counts and missing cards in API order", () => {
  render(<ResultsView result={sampleAnalysis} />);
  const matches = screen.getByRole("region", { name: "Deck matches" });
  expect(within(matches).getByRole("heading", { name: "Demo — partial collection" })).toBeDefined();
  expect(within(matches).getByText("50% owned")).toBeDefined();
  expect(within(matches).getByText("3 of 6 cards owned")).toBeDefined();
  const rows = within(matches).getAllByRole("listitem");
  expect(rows.map((row) => within(row).getByRole("heading", { level: 5 }).textContent)).toEqual(["Pikachu", "Raichu"]);
  expect(within(rows[0]).getByText("Required: 4")).toBeDefined();
  expect(within(rows[0]).getByText("Owned: 3")).toBeDefined();
  expect(within(rows[1]).getByText("Required: 2")).toBeDefined();
  expect(within(rows[1]).getByText("Owned: 0")).toBeDefined();
});

it("keeps original flagged text and reasons separate from matches", () => {
  render(<ResultsView result={sampleAnalysis} />);
  const flagged = screen.getByRole("region", { name: "Lines to review" });
  expect(within(flagged).getByText("Line 3")).toBeDefined();
  expect(flagged.querySelector("pre")?.textContent).toBe("  ???  ");
  expect(within(flagged).getByText("Unsupported card line.")).toBeDefined();
  expect(within(screen.getByRole("region", { name: "Deck matches" })).queryByText("Unsupported card line.")).toBeNull();
});

it("shows an honest empty state without hiding flagged lines", () => {
  render(<ResultsView result={{ ...sampleAnalysis, matches: [] }} />);
  expect(screen.getByText("No decks loaded yet.")).toBeDefined();
  expect(screen.queryByText(/you own nothing/i)).toBeNull();
  expect(screen.getByRole("region", { name: "Lines to review" })).toBeDefined();
});

it("omits the flagged-lines section when there are no flagged lines", () => {
  render(<ResultsView result={{ ...sampleAnalysis, unrecognized_lines: [] }} />);
  expect(screen.queryByRole("region", { name: "Lines to review" })).toBeNull();
});

it("preserves deck order and shows zero and complete ownership", () => {
  const result: AnalysisResult = {
    unrecognized_lines: [],
    matches: [
      { deck_name: "Z complete", owned_cards: 60, total_cards: 60, percent_owned: 100, missing: [] },
      { deck_name: "A empty", owned_cards: 0, total_cards: 0, percent_owned: 0, missing: [] },
    ],
  };
  render(<ResultsView result={result} />);
  expect(screen.getAllByRole("heading", { level: 3 }).map((heading) => heading.textContent)).toEqual(["Z complete", "A empty"]);
  expect(screen.getByText("100% owned")).toBeDefined();
  expect(screen.getByText("0% owned")).toBeDefined();
  expect(screen.getByText("0 of 0 cards owned")).toBeDefined();
  expect(screen.getAllByText("No missing cards for this deck.")).toHaveLength(2);
});

it("renders long names and all missing cards without truncating the data", () => {
  const longName = "Very long Pokémon card name ".repeat(8);
  const missing = Array.from({ length: 40 }, (_, i) => ({ name: `${longName}${i}`, needed: 1, owned: 0 }));
  render(<ResultsView result={{ unrecognized_lines: [], matches: [{ deck_name: longName, owned_cards: 0, total_cards: 40, percent_owned: 0, missing }] }} />);
  expect(screen.getByRole("heading", { level: 3 }).textContent).toBe(longName);
  expect(screen.getAllByRole("listitem")).toHaveLength(40);
  expect(screen.getAllByRole("heading", { level: 5 })[39].textContent).toBe(`${longName}39`);
});
