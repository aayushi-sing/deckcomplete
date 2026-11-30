import type { AnalysisResult } from "../../lib/api";

export const sampleAnalysis: AnalysisResult = {
  unrecognized_lines: [
    { line_number: 3, text: "  ???  ", reason: "Unsupported card line." },
  ],
  matches: [
    {
      deck_name: "Demo — partial collection",
      owned_cards: 3,
      total_cards: 6,
      percent_owned: 50,
      missing: [
        { name: "Pikachu", needed: 4, owned: 3 },
        { name: "Raichu", needed: 2, owned: 0 },
      ],
    },
  ],
};
