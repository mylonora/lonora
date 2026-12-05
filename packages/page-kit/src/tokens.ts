// Derived from Rakazo (Apache-2.0): packages/ui-tokens/src/index.ts
// The kit's colours and type, in the shapes the kit read from Rakazo's ui-tokens, taken from
// Lonora's Android palette so a page looks like Lonora. Roles the palette lacks are marked
// "Lonora extension" and keep Rakazo's values.

/**
 * `LnPalette.light` and `LnPalette.dark` in apps/android/lib/design/tokens.dart, as CSS colours
 * (`#RRGGBB`, or `#RRGGBBAA` when not opaque). tokens.test.ts fails when the two differ.
 */
export const lnPalette = {
  light: {
    bg: "#FFFFFF",
    fg: "#1F1F1F",
    fgWarm: "#34322D",
    fgStrong: "#141414",
    fgMuted: "#1F1F1F9E",
    fgSubtle: "#1F1F1F4D",
    chevron: "#1F1F1F99",
    fill1: "#0000000A",
    fill2: "#0000000D",
    fill3: "#0000000F",
    fill4: "#00000012",
    tabHighlight: "#EDEDED",
    border: "#0000000F",
    surface: "#FFFFFF",
    sheet: "#FFFFFF99",
    popover: "#FFFFFF",
    barSurface: "#FFFFFF",
    userBubble: "#2276EC",
    onUserBubble: "#FFFFFF",
    agentBubble: "#F5F5F5",
    onAgentBubble: "#34322D",
    sendDisc: "#111111",
    sendArrow: "#FFFFFF",
    sendDisabledDisc: "#37352F1F",
    sendDisabledArrow: "#C7C7C6",
    brand: "#7776EE",
    selection: "#2276EC",
    selectionFill: "#2171E3",
    warning: "#E59900",
    success: "#25BA3B",
    error: "#FA3D43",
    attention: "#FF6438",
    pending: "#FFBF36",
    positive: "#1FA971",
    negative: "#E5484D",
    scrim: "#00000033",
    onAccent: "#FFFFFF",
    link: "#2276EC",
    inverseSurface: "#141414F2",
    onInverse: "#FFFFFF",
    onInverseMuted: "#FFFFFFB3",
    inverseFill: "#FFFFFF26",
    toastAction: "#B4B3FF",
    segmentedSelected: "#FFFFFF",
    successText: "#197E28",
    positiveText: "#177C53",
    chromeCircle: "#FFFFFF",
    drawerSurface: "#F7F7F7",
    menuSurface: "#FFFFFF",
    menuBorder: "#00000014",
    profileTop: "#F2F2F2",
    profileBottom: "#FFFFFF",
    sheetPage: "#FFFFFF",
    editorCard: "#F2F2F2",
    borderStrong: "#0000001F",
  },
  dark: {
    bg: "#141414",
    fg: "#FFFFFF",
    fgWarm: "#DADADA",
    fgStrong: "#FFFFFF",
    fgMuted: "#FFFFFF99",
    fgSubtle: "#FFFFFF4D",
    chevron: "#FFFFFF99",
    fill1: "#FFFFFF0A",
    fill2: "#FFFFFF0D",
    fill3: "#FFFFFF0F",
    fill4: "#FFFFFF12",
    tabHighlight: "#FFFFFF0A",
    border: "#FFFFFF0F",
    surface: "#1F1F1F",
    sheet: "#1F1F1F99",
    popover: "#1F1F1F",
    barSurface: "#1F1F1F",
    userBubble: "#347ADB",
    onUserBubble: "#FFFFFF",
    agentBubble: "#292929",
    onAgentBubble: "#FFFFFF",
    sendDisc: "#FFFFFFE6",
    sendArrow: "#000000",
    sendDisabledDisc: "#FFFFFF1F",
    sendDisabledArrow: "#C7C7C6",
    brand: "#8D8CF5",
    selection: "#347ADB",
    selectionFill: "#3274D1",
    warning: "#F5B734",
    success: "#5EB92D",
    error: "#EA454A",
    attention: "#FF7A52",
    pending: "#FFC24D",
    positive: "#2FD39A",
    negative: "#FF6369",
    scrim: "#0000007A",
    onAccent: "#FFFFFF",
    link: "#69A4F8",
    inverseSurface: "#3A3A3C",
    onInverse: "#FFFFFF",
    onInverseMuted: "#FFFFFFB3",
    inverseFill: "#FFFFFF26",
    toastAction: "#B4B3FF",
    segmentedSelected: "#FFFFFF3D",
    successText: "#5EB92D",
    positiveText: "#2FD39A",
    chromeCircle: "#353535",
    drawerSurface: "#1A1A1A",
    menuSurface: "#262626",
    menuBorder: "#383838",
    profileTop: "#333333",
    profileBottom: "#3D3D3D",
    sheetPage: "#171717",
    editorCard: "#252525",
    borderStrong: "#FFFFFF1F",
  },
} as const;

type LnColors = (typeof lnPalette)["light" | "dark"];

/** The page document's base colours; each becomes a CSS variable (`cardForeground` -> `--card-foreground`). */
export type WebColorTokens = {
  background: string;
  dialog: string;
  foreground: string;
  card: string;
  cardForeground: string;
  popover: string;
  popoverForeground: string;
  glassFill: string;
  glassStroke: string;
  primary: string;
  primaryHover: string;
  primaryDisabled: string;
  primaryForeground: string;
  secondary: string;
  secondaryForeground: string;
  chatUser: string;
  chatUserForeground: string;
  muted: string;
  mutedForeground: string;
  faintForeground: string;
  accent: string;
  accentForeground: string;
  destructive: string;
  destructiveFill: string;
  destructiveForeground: string;
  border: string;
  input: string;
  ring: string;
  sidebar: string;
  sidebarForeground: string;
  sidebarBorder: string;
  sidebarAccent: string;
  sidebarAccentForeground: string;
  link: string;
  faviconPlate: string;
  success: string;
  warning: string;
  statusWorking: string;
  unread: string;
  workingDot: string;
  overlay: string;
  scrollbar: string;
  scrollbarHover: string;
  pageIconSheet: string;
  pageIconEdge: string;
  pageIconFold: string;
  pageIconLine: string;
  pageIconLineSoft: string;
  pageTile: string;
  pageTileEdge: string;
  pageTileLine: string;
};

// A phone has no hover, so the primary fill keeps its colour under the pointer.
const web = (p: LnColors): WebColorTokens => ({
  background: p.bg,
  dialog: p.popover,
  foreground: p.fg,
  card: p.editorCard,
  cardForeground: p.fg,
  popover: p.popover,
  popoverForeground: p.fg,
  glassFill: p.barSurface,
  glassStroke: p.border,
  primary: p.sendDisc,
  primaryHover: p.sendDisc,
  primaryDisabled: p.sendDisabledDisc,
  primaryForeground: p.sendArrow,
  secondary: p.fill3,
  secondaryForeground: p.fg,
  chatUser: p.userBubble,
  chatUserForeground: p.onUserBubble,
  muted: p.agentBubble,
  mutedForeground: p.fgMuted,
  faintForeground: p.fgSubtle,
  accent: p.fill2,
  accentForeground: p.fg,
  destructive: p.error,
  destructiveFill: p.error,
  destructiveForeground: p.onAccent,
  border: p.border,
  input: p.borderStrong,
  ring: p.selection,
  sidebar: p.drawerSurface,
  sidebarForeground: p.fg,
  sidebarBorder: p.border,
  sidebarAccent: p.fill2,
  sidebarAccentForeground: p.fg,
  link: p.link,
  faviconPlate: p.onAccent,
  success: p.success,
  warning: p.warning,
  statusWorking: p.selection,
  unread: p.selection,
  workingDot: p.success,
  overlay: p.scrim,
  scrollbar: p.fill4,
  scrollbarHover: p.borderStrong,
  pageIconSheet: p.editorCard,
  pageIconEdge: p.borderStrong,
  pageIconFold: p.fill4,
  pageIconLine: p.fgMuted,
  pageIconLineSoft: p.fgSubtle,
  pageTile: p.editorCard,
  pageTileEdge: p.borderStrong,
  pageTileLine: p.fgSubtle,
});

export const webDarkTokens: WebColorTokens = web(lnPalette.dark);
export const webLightTokens: WebColorTokens = web(lnPalette.light);

/**
 * Data series and status tones for pages. Series 4 and 5 are the market's positive and negative
 * colours, so a gain and a loss read as they do in the rest of the app.
 */
export const pageKitPalette = {
  dark: {
    // Lonora extension: the chart series ramp.
    c1: "#1084FE",
    c2: "#FF9800",
    c3: "#00BCA6",
    c4: lnPalette.dark.positive,
    c5: lnPalette.dark.negative,
    rest: "#084382",
    area: ".24",
    other: "#777777",
    negative: lnPalette.dark.negative,
    seq1: "#084382",
    seq2: "#0C64C1",
    seq3: "#1084FE",
    seq4: "#459FFE",
    seq5: "#80BEFE",
    success: lnPalette.dark.success,
    warning: lnPalette.dark.warning,
    danger: lnPalette.dark.error,
    accent: lnPalette.dark.brand,
    // Lonora extension: deep tone inks.
    accentDeep: "#80befe",
    successDeep: lnPalette.dark.successText,
    warningDeep: "#ffc878",
    dangerDeep: "#ff8c98",
    div1: "#FF5667",
    div2: "#82131F",
    div3: "#262626",
    div4: "#084382",
    div5: "#459FFE",
    fillStrong: lnPalette.dark.fill4,
    cardSurface: lnPalette.dark.surface,
    // Lonora extension: card shadows.
    cardShadowNear: "#0006",
    cardShadowFar: "#0000004d",
    controlFill: lnPalette.dark.fill3,
    controlHoverFill: lnPalette.dark.fill4,
    buttonFill: lnPalette.dark.sendDisc,
    buttonHoverFill: lnPalette.dark.sendDisc,
    buttonInk: lnPalette.dark.sendArrow,
    optionFill: lnPalette.dark.popover,
    checkedFill: lnPalette.dark.selectionFill,
  },
  light: {
    // Lonora extension: the chart series ramp.
    c1: "#1084FE",
    c2: "#FF9800",
    c3: "#00BCA6",
    c4: lnPalette.light.positive,
    c5: lnPalette.light.negative,
    rest: "#80BEFE",
    area: ".16",
    other: "#777777",
    negative: lnPalette.light.negative,
    seq1: "#80BEFE",
    seq2: "#459FFE",
    seq3: "#1084FE",
    seq4: "#0C64C1",
    seq5: "#084382",
    success: lnPalette.light.success,
    warning: lnPalette.light.warning,
    danger: lnPalette.light.error,
    accent: lnPalette.light.brand,
    // Lonora extension: deep tone inks.
    accentDeep: "#084382",
    successDeep: lnPalette.light.successText,
    warningDeep: "#824e00",
    dangerDeep: "#82131f",
    div1: "#C21D2E",
    div2: "#FF8C98",
    div3: "#E8E8E8",
    div4: "#80BEFE",
    div5: "#0C64C1",
    fillStrong: lnPalette.light.fill4,
    cardSurface: lnPalette.light.surface,
    // Lonora extension: card shadows.
    cardShadowNear: "#0000000f",
    cardShadowFar: "#00000012",
    controlFill: lnPalette.light.fill3,
    controlHoverFill: lnPalette.light.fill4,
    buttonFill: lnPalette.light.sendDisc,
    buttonHoverFill: lnPalette.light.sendDisc,
    buttonInk: lnPalette.light.sendArrow,
    optionFill: lnPalette.light.popover,
    checkedFill: lnPalette.light.selectionFill,
  },
  // The same in both themes: ink on colour, the print paper and shadows.
  shared: {
    onColor: lnPalette.light.onAccent,
    // Lonora extension: ink on a tone, paper and shadows.
    onTone: "#121212",
    onDeepTone: "#fff",
    paper: "#fff",
    mask: "#000",
    tipShadow: "rgba(0,0,0,.18)",
    dotShadow: "#00000059",
  },
} as const;

/** Lonora extension: the gradient behind a page app's icon, top to bottom, by `PAGE_ICON_COLORS`. */
export const pageAppIconGradients = {
  blue: ["#60A5FA", "#2563EB"],
  indigo: ["#818CF8", "#4F46E5"],
  purple: ["#C084FC", "#7C3AED"],
  pink: ["#F472B6", "#DB2777"],
  red: ["#F87171", "#DC2626"],
  orange: ["#FB923C", "#EA580C"],
  yellow: ["#FCD34D", "#D97706"],
  green: ["#34D399", "#059669"],
  teal: ["#2DD4BF", "#0D9488"],
  gray: ["#9CA3AF", "#4B5563"],
} as const satisfies Record<string, readonly [string, string]>;

/** The page glyph on every app icon plate. */
export const pageAppIconGlyph = lnPalette.light.onAccent;

const FONT = "system-ui,Roboto,sans-serif";
const MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace";
const type = (fontSize: number, lineHeight: number, letterSpacing: string) => ({
  fontSize: `${fontSize}px`,
  lineHeight: `${lineHeight}px`,
  letterSpacing,
});
/** The Android system font, at the kit's type scale. */
export const FONT_TOKENS = {
  family: FONT,
  mono: MONO,
  heading1: type(30, 36, "-0.4px"),
  heading2: type(24, 30, "-0.25px"),
  heading3: type(20, 26, "-0.1px"),
  body1: type(16, 24, "0.1px"),
  subtext: type(14, 20, "0.1px"),
  table: type(15, 22, "0.1px"),
  metric: type(24, 30, "-0.25px"),
  body2: type(13, 18, "0.015em"),
  label: type(12, 16, "0.01em"),
  caption: type(11, 16, "0.01em"),
  code: type(13, 20, "0"),
};

const RADIUS = "0.75rem";

/** `cardForeground` -> `--card-foreground` */
export function cssVariableName(token: keyof WebColorTokens): string {
  return `--${token.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}`;
}

function renderBlock(selector: string, colorScheme: "light" | "dark", palette: WebColorTokens) {
  const lines = (Object.keys(palette) as (keyof WebColorTokens)[]).map(
    (token) => `  ${cssVariableName(token)}: ${palette[token].toLowerCase()};`,
  );
  return `${selector} {\n  color-scheme: ${colorScheme};\n${lines.join("\n")}\n  --radius: ${RADIUS};\n}`;
}

/** The page document's colour variables for both themes. */
export function renderTokensCss(): string {
  return `${[
    renderBlock(':root,\n[data-theme="dark"]', "dark", webDarkTokens),
    renderBlock('[data-theme="light"]', "light", webLightTokens),
  ].join("\n\n")}\n`;
}
