"use client";

import { useRef, useState, type FormEvent } from "react";
import ResultsView from "../components/ResultsView";
import { analyzeCollection, type AnalysisResult } from "../lib/api";

type RequestState =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "success"; result: AnalysisResult }
  | { status: "error"; message: string };

export default function Home() {
  const [text, setText] = useState("");
  const [state, setState] = useState<RequestState>({ status: "idle" });
  const pending = useRef(false);
  const loading = state.status === "loading";

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    if (!text.trim()) {
      setState({ status: "error", message: "Paste your collection before analyzing." });
      return;
    }
    pending.current = true;
    setState({ status: "loading" });
    try {
      const result = await analyzeCollection(text);
      setState({ status: "success", result });
    } catch (error) {
      setState({ status: "error", message: error instanceof Error ? error.message : "Unable to analyze your collection. Please try again." });
    } finally {
      pending.current = false;
    }
  }

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-8 text-zinc-950 sm:px-6 dark:text-zinc-50">
      <h1 className="text-3xl font-bold">DeckComplete</h1>
      <p className="mt-3 text-zinc-700 dark:text-zinc-300">Paste the cards you own to compare your collection with loaded decklists.</p>
      <form onSubmit={submit} aria-busy={loading} className="my-8 space-y-5">
        <div>
          <label htmlFor="collection" className="block font-semibold">Your collection</label>
          <p id="collection-help" className="mb-2 mt-1 text-sm text-zinc-700 dark:text-zinc-300">One card per line, for example: 4 Pikachu or 4 Pikachu SVI 1.</p>
          <textarea id="collection" aria-describedby="collection-help" value={text} onChange={(event) => setText(event.target.value)} disabled={loading} rows={9} className="w-full resize-y rounded-lg border border-zinc-500 bg-white p-3 font-mono text-base focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:opacity-70 dark:bg-zinc-900" />
        </div>
        <div>
          <label htmlFor="format" className="block font-semibold">Format</label>
          <select id="format" disabled aria-describedby="format-help" className="mt-2 min-h-11 w-full rounded-lg border border-zinc-500 bg-zinc-100 px-3 text-zinc-700 dark:bg-zinc-900 dark:text-zinc-300">
            <option>Not applied yet</option>
          </select>
          <p id="format-help" className="mt-1 text-sm text-zinc-700 dark:text-zinc-300">Format filtering coming later.</p>
        </div>
        <button type="submit" disabled={loading} className="min-h-11 w-full rounded-lg bg-blue-700 px-5 py-3 font-semibold text-white hover:bg-blue-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600 disabled:cursor-wait disabled:opacity-70 sm:w-auto">{loading ? "Analyzing…" : "Analyze collection"}</button>
      </form>
      <div role="status" aria-live="polite" className="mb-6">
        {loading && "Analyzing collection… The first request may take longer while the server wakes up."}
        {state.status === "success" && "Analysis complete."}
      </div>
      {state.status === "error" && <p role="alert" className="mb-6 rounded-lg border border-red-400 bg-red-50 p-4 text-red-900 dark:bg-red-950 dark:text-red-100">{state.message}</p>}
      {state.status === "success" && <ResultsView result={state.result} />}
      <p className="mt-8 text-sm text-zinc-700 dark:text-zinc-300">Collection matching does not check deck legality. Unofficial fan project; not affiliated with Nintendo, Game Freak, or The Pokémon Company.</p>
    </main>
  );
}
