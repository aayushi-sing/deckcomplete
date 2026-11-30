// @vitest-environment jsdom

import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { analyzeCollection, type AnalysisResult } from "../lib/api";
import { sampleAnalysis } from "../test/fixtures/analysis";
import Home from "./page";

vi.mock("../lib/api", () => ({ analyzeCollection: vi.fn() }));
const analyze = vi.mocked(analyzeCollection);
beforeEach(() => { analyze.mockReset(); });
afterEach(cleanup);

it("labels the form and rejects empty or whitespace-only input locally", async () => {
  const user = userEvent.setup();
  render(<Home />);
  expect((screen.getByRole("combobox", { name: "Format" }) as HTMLSelectElement).disabled).toBe(true);
  expect(screen.getByText("Format filtering coming later.")).toBeDefined();
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect(screen.getByRole("alert").textContent).toBe("Paste your collection before analyzing.");
  await user.type(screen.getByRole("textbox", { name: "Your collection" }), "   ");
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect(analyze).not.toHaveBeenCalled();
});

it("sends original text once, announces loading, and renders the response", async () => {
  const user = userEvent.setup();
  let resolve!: (result: AnalysisResult) => void;
  analyze.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  render(<Home />);
  const input = screen.getByRole("textbox", { name: "Your collection" });
  const text = "  3 Pikachu\n???  ";
  await user.click(input);
  await user.paste(text);
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect(analyze).toHaveBeenCalledExactlyOnceWith(text);
  expect(screen.getByRole("status").textContent).toContain("The first request may take longer while the server wakes up.");
  expect((input as HTMLTextAreaElement).disabled).toBe(true);
  const button = screen.getByRole("button", { name: "Analyzing…" });
  expect((button as HTMLButtonElement).disabled).toBe(true);
  await user.click(button);
  expect(analyze).toHaveBeenCalledTimes(1);
  await act(async () => { resolve(sampleAnalysis); });
  expect(await screen.findByRole("heading", { name: "Demo — partial collection" })).toBeDefined();
  expect(screen.getByRole("region", { name: "Lines to review" })).toBeDefined();
  expect((input as HTMLTextAreaElement).disabled).toBe(false);
});

it("preserves input on failure and permits a successful retry", async () => {
  const user = userEvent.setup();
  analyze.mockRejectedValueOnce(new Error("Network unavailable"));
  analyze.mockResolvedValueOnce({ matches: [], unrecognized_lines: [] });
  render(<Home />);
  const input = screen.getByRole("textbox", { name: "Your collection" });
  await user.type(input, "2 Pikachu");
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect((await screen.findByRole("alert")).textContent).toContain("Network unavailable");
  expect((input as HTMLTextAreaElement).value).toBe("2 Pikachu");
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect(await screen.findByText("No decks loaded yet.")).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(analyze).toHaveBeenCalledTimes(2);
});

it("clears old results when starting a new request", async () => {
  const user = userEvent.setup();
  analyze.mockResolvedValueOnce(sampleAnalysis);
  let resolve!: (result: AnalysisResult) => void;
  analyze.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  render(<Home />);
  await user.type(screen.getByRole("textbox", { name: "Your collection" }), "3 Pikachu");
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect(await screen.findByRole("heading", { name: "Demo — partial collection" })).toBeDefined();
  await user.click(screen.getByRole("button", { name: "Analyze collection" }));
  expect(screen.queryByRole("region", { name: "Deck matches" })).toBeNull();
  await act(async () => { resolve({ matches: [], unrecognized_lines: [] }); });
  expect(await screen.findByText("No decks loaded yet.")).toBeDefined();
});
