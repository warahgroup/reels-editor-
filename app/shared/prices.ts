/**
 * US dollars per million tokens, from ai.google.dev/gemini-api/docs/pricing (read 29 Dec 2026).
 * Gemini 3.8 and 3.6 Flash double on 1 Jan 2027, so the later price is used throughout.
 * An unknown model is billed at the `default` row, which is deliberately on the high side.
 */
export const PRICES: { llm: Record<string, { in: number; out: number; image?: number }>; modal: Record<string, number> } = {
  llm: {
    'gemini-4-argon': { in: 4, out: 20 },
    'gemini-3.1-pro-preview': { in: 2, out: 12 },
    'gemini-3.8-flash': { in: 1.5, out: 7.5 },
    'gemini-3.6-flash': { in: 1.5, out: 7.5 },
    'gemini-3.5-flash': { in: 1.5, out: 9 },
    'gemini-3.5-flash-lite': { in: 0.3, out: 2.5 },
    'gemini-3.1-flash-lite': { in: 0.5, out: 1.5 },
    'gemini-nano-banana-2.1': { in: 1.5, out: 7.5, image: 0.0336 },
    default: { in: 4, out: 20, image: 0.12 },
  },
  // US dollars per second, from modal.com/pricing (read 29 Dec 2026).
  modal: { core: 0.0000131, gib: 0.00000222, T4: 0.00015, L4: 0.000206, A10: 0.000275 },
};
