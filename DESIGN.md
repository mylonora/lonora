# DESIGN.md — Lonora Android

The design of the Lonora Android app (`apps/android`) as it is built today. It binds all UI work: a
change that does not follow it is a design change, and the design does not change without the owner.
The values are the code's: `apps/android/lib/design/tokens.dart` (colours, spacing, radii, sizes,
shadows, motion), `theme.dart` (type scale, forui and Material themes) and `components/`. Where this
file and the code disagree, the code is right and this file is fixed in the same change. The goldens
under `apps/android/test/design/goldens` show every component in light and dark, left to right and
right to left.

---

## 1. Visual Theme & Atmosphere

- **A quiet chat app for a trading agent.** The conversation is the product: white or
  near-black canvas, one blue for the owner's own voice, neutral grey for the agent, and colour
  saved for meaning (status, market direction, errors).
- **Floating chrome.** Header buttons, the name pill, the composer and the tab bar float over the
  content as circles and stadiums; content scrolls underneath and fades into the canvas under the
  bottom chrome.
- **Round and soft.** Stadiums and large radii (24 dp cards and bubbles), hairline borders at a few
  percent of the ink, soft shadows in light; dark relies on fills one step above the canvas.
- **Calm density.** 16 dp page gutter, 48 dp touch targets, 16/24 body text, no dividers in lists.
- **Arabic first.** Every screen is designed and checked in Arabic, right to left, first;
  English is the mirror.
- **Platform font, platform feel.** Roboto (the Android system font) with the system fallback for
  Arabic; Lucide icons through forui (`FIcons`); press feedback is a fade, never a ripple.

## 2. Color Palette & Roles

Two palettes, `LnPalette.light` and `LnPalette.dark`. Code reads them as `context.ln.palette`; no
raw colour appears outside `tokens.dart`. Neutral fills are the ink at an alpha, so one token works
on any surface. Hex is `#AARRGGBB` where an alpha is given.

### Canvas and ink

| Role | Light | Dark | Use |
|---|---|---|---|
| `bg` | `#FFFFFF` | `#141414` | Page canvas |
| `fg` | `#1F1F1F` | `#FFFFFF` | Primary ink |
| `fgWarm` | `#34322D` | `#DADADA` | Warm ink: agent text in light, sheet titles, typing dots |
| `fgStrong` | `#141414` | `#FFFFFF` | Strongest ink, forui `primary` |
| `fgMuted` | `#9E1F1F1F` (62 %) | `#99FFFFFF` (60 %) | Secondary text and icons (4.7:1 on white) |
| `fgSubtle` | `#4D1F1F1F` (30 %) | `#4DFFFFFF` | Tertiary text, disabled labels |
| `chevron` | `#991F1F1F` | `#99FFFFFF` | Row chevrons |
| `fill1`…`fill4` | black 4 / 5 / 6 / 7 % | white 4 / 5 / 6 / 7 % | Quiet fills: tiles, grouped cards, skeletons |
| `border` | `#0F000000` (6 %) | `#0FFFFFFF` | Hairlines |
| `borderStrong` | `#1F000000` (12 %) | `#1FFFFFFF` | Row dividers inside grouped cards, one physical pixel |
| `scrim` | `#33000000` | `#7A000000` | Modal barrier |

### Surfaces

| Role | Light | Dark | Use |
|---|---|---|---|
| `surface` | `#FFFFFF` | `#1F1F1F` | Chips, cards, composer |
| `sheet` | `#99FFFFFF` | `#991F1F1F` | Bottom-sheet fill over a backdrop blur |
| `popover` | `#FFFFFF` | `#1F1F1F` | forui popovers |
| `barSurface` | `#FFFFFF` | `#1F1F1F` | Floating tab bar and action circle (opaque) |
| `chromeCircle` | `#FFFFFF` | `#353535` | Ø44 header circles, name pill (no rim in dark) |
| `tabHighlight` | `#EDEDED` | `#0AFFFFFF` | Selected tab's sliding pill |
| `drawerSurface` | `#F7F7F7` | `#1A1A1A` | Chat drawer panel |
| `menuSurface` / `menuBorder` | `#FFFFFF` / `#14000000` | `#262626` / `#383838` | Anchored menus and popovers |
| `sheetPage` | `#FFFFFF` | `#171717` | Stacked full-height sheet page, agent sub-pages |
| `editorCard` | `#F2F2F2` | `#252525` | Editor and content cards on `sheetPage` |
| `profileTop` → `profileBottom` | `#F2F2F2` → `#FFFFFF` | `#333333` → `#3D3D3D` | Agent profile gradient |
| `inverseSurface` | `#F2141414` | `#3A3A3C` | Toast stadium, heads-up banner, incoming call, offline strip |
| `onInverse` / `onInverseMuted` | white / white 70 % | same | Ink on the inverse surface |
| `inverseFill` | `#26FFFFFF` | same | A quiet pill or button on a dark tinted surface |
| `toastAction` | `#B4B3FF` | same | Toast action label (5.9:1 on the dark toast) |
| `segmentedSelected` | `#FFFFFF` | `#3DFFFFFF` | Selected segment |

### Conversation

| Role | Light | Dark | Use |
|---|---|---|---|
| `userBubble` / `onUserBubble` | `#2276EC` / white | `#347ADB` / white | The owner's bubbles |
| `agentBubble` / `onAgentBubble` | `#F5F5F5` / `#34322D` | `#292929` / white | Agent bubbles |
| `sendDisc` / `sendArrow` | `#111111` / white | `#E6FFFFFF` / black | Send button |
| `sendDisabledDisc` / `sendDisabledArrow` | `#1F37352F` / `#C7C7C6` | `#1FFFFFFF` / `#C7C7C6` | Send button, nothing to send |
| `reactionSelected` | `selection` at 14 % | `selection` at 28 % | The owner's own reaction chip (border: `selection` at 50 %) |
| `jumpFlash` | `selection` at 12 % | same | Flash on a message the conversation jumped to |

### Accent and meaning

| Role | Light | Dark | Use |
|---|---|---|---|
| `brand` | `#7776EE` | `#8D8CF5` | Lonora violet: unread pill, initials on brand |
| `selection` | `#2276EC` | `#347ADB` | Selection, focus, selected chips |
| `selectionFill` | `#2171E3` | `#3274D1` | Fills that carry white text (header pill, count disc), 4.6:1 |
| `link` | `#2276EC` | `#69A4F8` | Links |
| `success` / `successText` | `#25BA3B` / `#197E28` | `#5EB92D` / same | Status dots and icons / as small text |
| `warning` | `#E59900` | `#F5B734` | Warnings |
| `error` | `#FA3D43` | `#EA454A` | Errors, destructive rows |
| `attention` | `#FF6438` | `#FF7A52` | Needs-your-attention marks |
| `pending` | `#FFBF36` | `#FFC24D` | Waiting states |
| `positive` / `positiveText` | `#1FA971` / `#177C53` | `#2FD39A` / same | Market up (kept apart from the bubble blue) |
| `negative` | `#E5484D` | `#FF6369` | Market down (kept apart from `error`) |
| `onAccent` | white | white | Ink on brand, success, error and selection fills |

Fixed inks for images and tinted surfaces in both modes: `inkWhite` `#FFFFFF`, `inkWhiteMuted`
`#99FFFFFF`, `inkWhiteSubtle` `#4DFFFFFF`. A disabled control drawn in its own colours uses opacity
`0.45` (`LnPalette.disabledOpacity`).

## 3. Typography Rules

- **Family:** none named. Android draws Roboto and its system fallback for Arabic and other
  scripts; forui receives `sans-serif`. Tests pass explicit families because the test engine has
  none.
- **Leading:** every style uses `leadingDistribution: even`, so taller scripts such as Arabic grow
  evenly above and below the line instead of pushing into the next one.
- **Read styles from `context.ln.text`**; never build a `TextStyle` in a feature.

| Style | Size / line (dp) | Weight | Tracking | Use |
|---|---|---|---|---|
| `largeTitle` | 24 / 32 | 700 | 0 | Large page titles |
| `display` | 20 / 24 | 700 | 0 | Tab-root titles, sheet titles |
| `headline` | 18 / 22 | 600 | 0 | Section and card headlines |
| `title` | 16 / 24 | 500 | 0.5 | List titles, card titles, chip names |
| `body` | 16 / 24 | 400 | 0.5 | Message text, card values, field text |
| `button` | 16 / 24 | 500 | 0.5 | Block-button labels |
| `caption` | 14 / 20 | 400 | 0.25 | Previews, timestamps, inline event rows |
| `captionStrong` | 14 / 20 | 500 | 0.25 | |
| `footnote` | 13 / 18 | 400 | 0.3 | Secondary metadata, date separators |
| `footnoteStrong` | 13 / 18 | 500 | 0.3 | |
| `small` | 12 / 16 | 400 | 0.4 | Badges, helper text |
| `smallStrong` | 12 / 16 | 500 | 0.4 | Unread counts |
| `micro` | 10 / 12 | 500 | 0 | Badge counts |

forui's own scale is set to match: `xs` 12/16 +0.4, `sm` 14/20 +0.25, `base` 16/24 +0.5, `lg` 18/22,
`xl` 20/24; `xl2` and up keep forui's metrics. Material's display styles (used only where a Material
widget needs them) are 34/40, 28/34 and 22/28.

## 4. Component Stylings

Use the components in `apps/android/lib/design/components/` (exported by `lib/design/design.dart`).
A screen never uses a default Material look (AppBar, ListTile, FAB, ripples). forui 0.15.1 is the
kit underneath, themed by `lnForuiTheme`; see `docs/android/analysis/forui-0.15.1-baseline.md` §6
for every override and §7 for the forui defaults kept.

**Buttons and taps**
- `LnTappable`: every custom tap target. Press fades the child to 0.4 opacity (120 ms down, 180 ms
  up), no scale; `pressScale` only for an element that should bounce. Haptics only with
  `haptic: true` (selection click or medium impact).
- `BlockButton`: full-width 48 dp stadium (forui `FButton`, padding 20 × 16, radius 24), label in
  `button`. Disabled: `fill3` fill with a `fgSubtle` label. Shows forui's spinner while loading.
  Variants follow forui: primary (`fgStrong` fill), secondary (translucent `fill3`, reads on a raised
  card), destructive (`error`), outline, ghost.
- `CircleIconButton`: Ø44 `chromeCircle` with a 24 dp icon; light adds a hairline rim and the chrome
  shadow, dark has neither. It occupies 48 dp; place it 2 dp closer to the edge than its visual inset.
- `MenuPillButton`: the ☰ button that widens into a 44 dp stadium with a Ø20 `selectionFill` count
  disc ("99+").
- `HeaderPillButton`: the 36 dp primary pill at the end of a sheet header («إنشاء»), touch target 48.

**Conversation**
- `MessageBubble`: owner bubbles `userBubble`, end-aligned; agent bubbles `agentBubble`,
  start-aligned. Radius 24 (one line is a full stadium), padding 16 × 12, max width min(313 dp, 78 %
  of the screen), no border, no shadow, text `body`. In a run of one sender's bubbles the facing
  corners on the sender's side narrow to 5 dp, 4 dp apart.
- `DateSeparator`: centred `footnote` in `fgMuted`, 28 dp below the previous message, 16 dp above
  the next.
- `InlineEventRow`: "Memory updated ›": 20 dp icon slot, 14 dp label, optional muted detail and a
  chevron; centred for system events, on the bubble text column for agent events; 8 dp above and
  below, at least 48 dp tall when tappable.
- `TypingDots` / `TypingBubble`: three dots in `fgWarm`, 1.05 s loop, 83 ms stagger, inside a 44 dp
  agent stadium.
- `Composer`: 48 dp pill on `surface` with a hairline border and the chrome shadow, a leading «+» and
  a trailing mic (36 dp buttons, 20 dp icons) or the 36 dp send disc. Laid out at the 20 dp chrome gutter. An empty, unfocused composer can be a
  press-to-talk surface.
- `JumpToLatestButton`: Ø36 circle with a 20 dp arrow down in `fgWarm` and an unread count above it.
- `TitleCapsule`: a 31 dp name pill in `chromeCircle` with a narrow chevron. Direct chats have a
  48 dp avatar above it. Group chats have up to three live 34 dp faces, with 42 dp between their
  centres. The companion visits the 96 dp hero on its agent's page.

**Cards**
- `ActionCard` and `LnCardSurface`: the bordered conversation card for ask blocks
  (approvals, questions, secret requests, choices):
  width min(315 dp, 80 % of the screen), radius 24, hairline border, card shadow, optional 110 dp
  illustration band on `fill2`, 16 dp body padding, block buttons inset 12 dp.
- Ask blocks and the trade receipt are built on these. Their layout is fixed by the app; an agent's
  content fills them and never restyles them.
- `ScheduleCard`: 40 dp bordered icon tile with a clock, overflow menu, title, divider, label/value
  pairs and a bottom block button.
- Explore: `ExploreTile` 144 × 144 and `WideTile` 296 × 128 (radius 24, solid or gradient, icon at
  top-start, 16/500 label at bottom-start), `RecommendationCard` (full width, `fill1`, radius 24,
  32 dp illustration), `SectionHeader` (16/500 muted with a chevron, indented 32 dp).

**Lists and settings**
- `ChatListRow`: 66 dp row, 44 dp avatar at a 24 dp inset, text from 83 dp, title and muted preview,
  no dividers; unread pill or dot, pinned and muted marks, draft and failed prefixes, a selection
  state with a 22 dp `SelectionMark`. Each text reads in its own direction and stays aligned to the
  interface's start. `ChatListRow.compact` is the drawer's row.
- `LnSection` and its rows: grouped card on 6 % fill, radius 26, 52 dp rows, 20 dp icons, label in
  `caption` `fgMuted`; dividers in `borderStrong` under the title column only. Trailing glyphs: a
  chevron (mirrors) for a row that opens a page, an up-right arrow (never mirrors) for a row that
  leaves the app, up-down chevrons for a choice in place. Destructive rows are text only in `error`.
  `flat` lists rows on the page itself (the agent profile).
- `UnreadPill` (min 20 dp, `brand` fill), `DotBadge` (optional canvas ring), `StatusChip` ("Running",
  "Waiting for you", "Failed": leading dot or icon in a status colour).
- `LnChoiceChip` / `LnChipStrip`: 36 dp stadium chips inside a 48 dp target; the ink colour when
  selected, a light fill otherwise; selection haptic.

**Chrome and navigation**
- `ScreenHeader`: leading circle, centre slot, trailing circle at the 16 dp gutter; transparent,
  content scrolls under it. `LargeTitleHeader`: a `display` title at the gutter for tab roots.
- `FloatingTabBar`: a 62 dp stadium (padding 9 × 4, 54 dp items) with 26 dp icons and screen-reader labels. The
  sliding `tabHighlight` pill is 6 dp wider than its tab. The detached Ø62 action circle sits
  8 dp away. Side gutters are 21 dp and the bar sits at least 12 dp from the bottom. Dark: opaque `barSurface`, no rim; light keeps the hairline. Content pads by
  `FloatingTabBar.totalHeight`, and `BottomChromeFade` fades it under the chrome.
- `LnDrawerScaffold`: the chat drawer: the conversation card slides aside over `drawerSurface`
  (320 ms); with the drawer open the card is a close button and its content is hidden from screen
  readers.
- `NetworkStrip`: connectivity banner under (and behind) the status bar, animating its height.

**Overlays**
- `showLnSheet`: forui bottom sheet, up to 90 % of the screen, top radius 38, `sheet` fill over a
  blur, 36 × 4 `LnSheetHandle`.
- `showLnStackedSheet` / `LnStackedSheetRoute`: full-height stacked sheet on `sheetPage`, top radius
  12; the page beneath scales down, moves 7 % down, rounds to 12 and takes a 10 % veil.
  `LnSheetHeader`: ✕ chrome circle at the start, centred 16 dp title in `fgWarm`, optional action at
  the end.
- `LnMenuCard` / `LnMenuRow` / `showLnAnchoredMenu`: `menuSurface`, `menuBorder` hairline, radius 12,
  6 dp inset above the first and below the last row, menu shadow in light only; 48 dp rows with a
  24 dp icon 16 dp from the start and a 16 dp label 12 dp after it. The message menu adds a reaction
  pill (26 dp emoji).
- `showLnConfirm`: forui horizontal dialog.
- `LnToast.show`: one toast at a time for 2.4 s, top centre, `inverseSurface` stadium (radius 24), 18 dp icon,
  `sm` 500 title in `onInverse`, description in `onInverseMuted`.

**States**
- `EmptyState` (icon slot, title, body, optional action), `ErrorState` (with retry), `SkeletonRows`
  (66 dp pitch) and `ExploreSkeleton` shimmer, `LnSpinner` (forui's rotating loader icon).

**Forms**
- forui text fields with radius 24 and a translucent `border` when idle; focus, error and disabled
  keep forui's look. Switches: light keeps forui's; dark draws the off track in `fgSubtle` with an
  `fg` thumb so it is visible.

## 5. Layout Principles

**Spacing scale (`LnSpace`, dp):** `xxs` 4, `xs` 8, `sm` 12, `md` 16, `lg` 20, `xl` 24, `xxl` 32.

| Constant | dp | Use |
|---|---|---|
| `pageGutter` | 16 | Page content and header buttons |
| `chromeGutter` | 20 | Composer and other floating chrome |
| `listInset` | 24 | List rows' leading inset |
| `listTextGap` | 15 | Avatar to text in list rows |
| `sameSenderGap` | 7 | Bubble ↔ card of one sender |
| `bubbleRunGap` | 4 | Bubbles of one sender's run |
| `senderChangeGap` | 16 | Between senders |
| `composerToBar` | 8 | Composer ↔ tab bar |
| `tabBarGutter` / `tabBarSpacing` / `chromeBottom` | 21 / 8 / 12 | Floating tab bar placement |
| `cardPadding` / `cardButtonInset` | 16 / 12 | Bordered cards |
| `tileGap` | 8 | Explore grid |
| `menuInset` | 6 | Menu card's top and bottom padding |

**Radii (`LnRadius`, dp):** `bubble` 24 (`bubbleJoin` 5), `tile` 24, `card` 24, `group` 26,
`iconTile` 8, `menu` 12, `sheet` 38 (top corners), `stackedSheet` 12, `field` 14, `image` 16,
`stadium` 999, `tabHighlight` 100. forui's global radius is a plain 24.

**Sizes (`LnSize`, dp):** header circle 44, chrome icon 24, composer icon 20, composer button 36,
tool icon 18, avatars 44 (list) / 48 (header) / 28 (group), chip 32, name pill 31, settings row 52,
row icon 20, menu row 48, menu icon 24, header pill 36, composer 48, tab bar 62 (items 54), action
circle 62, block button 48, send button 36, list row 66, bubble max width 313 (78 %), card max width
315, header bar 64, bubble padding 16 × 12, illustration band 110, icon tile 40, explore tile 144,
wide tile 296 × 128, jump button 36.

- The app is edge to edge: transparent status and navigation bars; chrome respects the system
  insets.
- Content scrolls under floating chrome; nothing reserves a solid bar.
- Lists have no dividers; grouped cards separate rows with `borderStrong` under the title column.

## 6. Depth & Elevation

| Shadow | Value | Use |
|---|---|---|
| `chrome` | black 4 %, blur 12, y 4 | Header circles, name pill, composer, tab bar (light) |
| `card` | black 4 %, blur 10, y 4 | Bordered conversation cards; forui `FStyle.shadow` (popovers) |
| `darkChrome` | black 8 % blur 16 y 8 + black 4 % blur 4 y 2 | Dark chrome |
| `darkCard` | black 20 %, blur 6, y 3 | Cards in dark |
| `menu` | black 8 %, blur 24, y 8 | Menu cards in light only |
| `toast` | black 25 %, blur 10, y 4 | Toast stadium |
| `sheet` | black 8 %, blur 24, y −2 | Bottom sheets |

- **Light** separates layers with hairlines (`border`, 6 %) and these soft shadows.
- **Dark** separates layers with fills one step above the canvas (`#141414` → `#1F1F1F` → `#262626`
  → `#353535`); rims and most shadows are dropped.
- Surface order, back to front: canvas (`bg`), drawer panel, cards and bubbles, floating chrome,
  sheets (with `scrim`), menus and popovers, toasts.

## 7. Do's and Don'ts

**Do**
- Take every colour, size, radius, shadow and duration from `lib/design/tokens.dart` through
  `context.ln`.
- Build screens from `lib/design/components`; extend a component before adding a new one.
- Check every change in Arabic right to left first, then English, in light and in dark.
- Keep 48 dp touch targets; when a visual is smaller, the hit area grows around it.
- Use `EdgeInsetsDirectional`, `AlignmentDirectional` and start/end everywhere.
- Show errors through `context.l10n.errorText(code)`; take every visible string from the catalogs.
- Keep colour for meaning: `positive`/`negative` for market direction, status colours for state.
- Regenerate a golden only for a change you intended.

**Don't**
- No raw `Color(...)`, `TextStyle(...)` or magic numbers in feature code.
- No default Material look: AppBar, ListTile, FAB, ink ripples, Material dialogs.
- No trading kill switch. The only stop is the conversation's run Stop, which stops agent work
  and never cancels or closes a broker order.
- No raw tool names, ids, JSON or internal wrappers in normal views.
- No restyling of ask blocks or receipts from agent content; an agent's presentation lives in
  message blocks only.
- No hard-coded user-visible text, and no left/right where start/end is meant.
- Do not mix up `error` and `negative`, or `selection` and `positive`.

## 8. Responsive Behavior

- **Phones first.** Bubbles and cards cap their width (313 dp / 78 %, 315 dp / 80 %); other content
  takes the width between the gutters. The tab bar pill takes the width left by its gutters, the 8 dp
  spacing and the action circle.
- **Touch targets:** at least 48 dp (`LnSize.minTouch`) on every control.
- **Reduced motion:** with the system's animations off, the drawer, the menus and the ☰ pill jump
  instead of animating.

### Right to left

- Arabic (`ar`) is the default locale and reads right to left; the whole layout mirrors: chrome,
  rows, bubbles (the owner's stay at the end), the tab bar and the drawer.
- Directional glyphs mirror: chevrons and back arrows (Lucide icons use `matchTextDirection`;
  `LnGlyphs` with `mirror: true`, such as the menu glyph). Glyphs that point out of the app (the
  up-right arrow) and media symbols never mirror.
- Mixed text: numbers, tickers, prices and URLs are isolated with `isolate()` (FSI … PDI) or forced
  left to right with `ltr()` (LRI … PDI) from `lib/l10n/bidi.dart`, so they never reorder the
  surrounding Arabic.
- A row's title and preview read in their own direction (an English preview in the Arabic interface
  reads left to right) while staying aligned to the interface's start.
- Counts on pills use Latin digits.

### Motion (`LnMotion`)

| Token | Value |
|---|---|
| Press | opacity 0.4, no scale; 120 ms `easeInOutCubicEmphasized` down, 180 ms `easeOutCubic` up |
| Pop (opt-in bounce) | scale 0.82, 150 ms, `Cubic(0.45, 1.45, 0.8, 1)` |
| `fast` / `medium` / `slow` | 120 / 180 / 300 ms |
| `emphasized` / `standard` | `easeOutCubic` / `easeInOutCubic` |
| Tab indicator | 180 ms |
| Drawer | 320 ms |
| Typing dots | 1050 ms loop, 83 ms stagger |

forui's own motion stays at its defaults: dialogs 150 ms at scale 0.95, sheets 200 ms
`easeOutCubic`, popovers 150 ms, toasts a 400 ms slide and fade.

## 9. Agent Prompt Guide

**Quick reference**
- Canvas `#FFFFFF` / dark `#141414`; ink `#1F1F1F` / white; secondary ink 62 % / 60 %.
- Owner bubble `#2276EC` / `#347ADB`; agent bubble `#F5F5F5` / `#292929`.
- Brand violet `#7776EE` / `#8D8CF5`; selection blue `#2276EC` / `#347ADB`.
- Up `#1FA971` / `#2FD39A`; down `#E5484D` / `#FF6369`; error `#FA3D43` / `#EA454A`.
- Gutter 16, chrome gutter 20, radius 24, touch 48, body 16/24, rows 52 (settings) and 66 (lists).

**Before building a screen**
1. Read `apps/android/ARCHITECTURE.md` for the contracts (state, routing, strings, safety).
2. Find the closest existing screen and component; reuse them as they are.
3. Lay it out with the tokens above, start/end only, and both themes.
4. Write the strings in Arabic and English (and in every language the app carries).
5. Add or update the goldens for what you changed, in light and dark, LTR and RTL.

**Ready-to-use prompts**
- "Add a settings page in Lonora's style: `LargeTitleHeader` or `ScreenHeader`, `LnSection` grouped
  cards with 52 dp rows, chevrons on rows that open pages, an up-right arrow on rows that leave the
  app, Arabic first."
- "Add a conversation card: `ActionCard` at min(315 dp, 80 %), radius 24, hairline border, card
  shadow, 16 dp body, `BlockButton`s inset 12 dp."
- "Add a list: `ChatListRow`s at 66 dp, no dividers, `SkeletonRows` while loading, `EmptyState` and
  `ErrorState` with retry."
