// Derived from Rakazo (Apache-2.0): packages/contracts/src/artifacts/{pages,page-abilities,page-collaboration}.ts,
// packages/contracts/src/account/preferences.ts
// The page contracts the kit reads. The server's copy is lonora_contracts/pages.py.

/** The most UTF-8 a page's source may be, wherever it comes from: a save or an import. */
export const PAGE_SOURCE_MAX_BYTES = 256 * 1024;

export function pageSourceBytes(source: string): number {
  return new TextEncoder().encode(source).byteLength;
}

/** Colors a page's app icon can take; each names a gradient in the tokens. */
export const PAGE_ICON_COLORS = [
  "blue",
  "indigo",
  "purple",
  "pink",
  "red",
  "orange",
  "yellow",
  "green",
  "teal",
  "gray",
] as const;
export type PageIconColor = (typeof PAGE_ICON_COLORS)[number];

/** What a page version may ask its host for beyond showing itself and saving reader state. */
export const PAGE_ABILITIES = ["ask", "notify"] as const;
export type PageAbility = (typeof PAGE_ABILITIES)[number];

/** The most a page may ask its agent in one question. */
export const PAGE_ASK_MAX_LENGTH = 2_000;
export const PAGE_NOTIFY_TITLE_MAX_LENGTH = 120;
export const PAGE_NOTIFY_BODY_MAX_LENGTH = 400;

export type PageSectionAnchor = { section: string; sectionOccurrence?: number };

/** The kit's languages, in the shape of Rakazo's `AppLocaleSchema` that `kit/labels.ts` reads. */
export const AppLocaleSchema = {
  options: [
    "en",
    "ar",
    "de",
    "ko",
    "tr",
    "hi",
    "pt-BR",
    "zh-CN",
    "zh-TW",
    "es",
    "ru",
    "fr",
    "he",
    "nl",
    "ja",
    "pl",
    "th",
    "vi",
  ],
} as const;
