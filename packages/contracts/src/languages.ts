/** Lonora's fifteen interface languages (plan Phase 4), Arabic first (VISION 17). */
export const appLanguages = [
  "ar",
  "en",
  "de",
  "es",
  "fr",
  "he",
  "it",
  "ja",
  "ko",
  "nl",
  "pl",
  "pt-BR",
  "ru",
  "tr",
  "zh-Hans",
] as const;
export type AppLanguage = (typeof appLanguages)[number];
