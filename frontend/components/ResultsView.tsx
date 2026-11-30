import { useId } from "react";
import type { AnalysisResult } from "../lib/api";

export default function ResultsView({ result }: { result: AnalysisResult }) {
  const id = useId();

  return (
    <div className="space-y-8 text-zinc-950 dark:text-zinc-50">
      {result.unrecognized_lines.length > 0 && (
        <section aria-labelledby={`${id}-review`} className="rounded-xl border border-amber-400 bg-amber-50 p-4 sm:p-6 dark:border-amber-700 dark:bg-amber-950">
          <h2 id={`${id}-review`} className="text-xl font-semibold">Lines to review</h2>
          <p className="mt-2">These lines could not be read. Review them before relying on the results.</p>
          <ul className="mt-4 space-y-4">
            {result.unrecognized_lines.map((line, index) => (
              <li key={index} className="min-w-0 border-t border-amber-300 pt-4 dark:border-amber-800">
                <h3 className="font-semibold">Line {line.line_number}</h3>
                <pre className="mt-2 whitespace-pre-wrap break-words font-mono text-sm">{line.text}</pre>
                <p className="mt-2 break-words">{line.reason}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section aria-labelledby={`${id}-matches`}>
        <h2 id={`${id}-matches`} className="text-2xl font-semibold">Deck matches</h2>
        {result.matches.length === 0 ? (
          <p className="mt-4">No decks loaded yet.</p>
        ) : (
          <div className="mt-4 space-y-6">
            {result.matches.map((match, index) => (
              <article key={index} className="min-w-0 rounded-xl border border-zinc-300 bg-white p-4 sm:p-6 dark:border-zinc-700 dark:bg-zinc-900">
                <h3 className="break-words text-xl font-semibold">{match.deck_name}</h3>
                <p className="mt-3 text-2xl font-bold">{match.percent_owned}% owned</p>
                <p className="mt-1 text-zinc-700 dark:text-zinc-300">{match.owned_cards} of {match.total_cards} cards owned</p>
                <h4 className="mt-6 font-semibold">Missing cards</h4>
                {match.missing.length === 0 ? (
                  <p className="mt-2">No missing cards for this deck.</p>
                ) : (
                  <ul className="mt-2 divide-y divide-zinc-200 dark:divide-zinc-700">
                    {match.missing.map((card, cardIndex) => (
                      <li key={cardIndex} className="min-w-0 py-3">
                        <h5 className="break-words font-medium">{card.name}</h5>
                        <div className="mt-1 flex flex-wrap gap-x-6 gap-y-1 text-sm text-zinc-700 dark:text-zinc-300">
                          <span>Required: {card.needed}</span>
                          <span>Owned: {card.owned}</span>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
