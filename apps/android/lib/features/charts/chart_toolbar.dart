// The chart's light toolbar (it follows the interface's direction; the chart stays left to right):
// the timeframe, the indicators, the drawings and full screen; while a drawing tool is armed, what
// to tap and Cancel. Its sheets choose a timeframe, add or remove an indicator, arm a drawing tool,
// add a price level at a typed price or remove a drawing, and write a note. Each returns the
// owner's choice; the screen saves it.
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;

import '../../core/json.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../market/market_kit.dart' show Footnote;
import '../trading/trade_numbers.dart' show asciiDigits;
import 'chart_bridge.dart';
import 'charts_data.dart';

/// The icon of each drawing kind (`price` draws as a level).
const drawingIcons = <String, IconData>{
  'price': FIcons.minus,
  'horizontal_line': FIcons.minus,
  'trend_line': FIcons.trendingUp,
  'ray': FIcons.moveUpRight,
  'arrow': FIcons.moveRight,
  'price_zone': FIcons.rectangleHorizontal,
  'channel': FIcons.equal,
  'fibonacci': FIcons.alignJustify,
  'scenario': FIcons.target,
  'note': FIcons.stickyNote,
};

/// What to tap for [tool].
String placementHint(BuildContext context, String tool) =>
    context.t(switch (tool) {
      'channel' => 'ch_place_channel',
      'scenario' => 'ch_place_scenario',
      _ => drawingTools[tool] == 1 ? 'ch_place_1' : 'ch_place_2',
    });

class ChartToolbar extends StatelessWidget {
  const ChartToolbar({
    super.key,
    required this.timeframe,
    required this.fullscreen,
    required this.onTimeframe,
    required this.onIndicators,
    required this.onDrawings,
    required this.onFullscreen,
    required this.onCancelTool,
    this.tool,
    this.saving = false,
  });

  final String timeframe;

  /// The drawing type the owner's taps place now, or null.
  final String? tool;

  /// An edit is being saved: the buttons wait.
  final bool saving;
  final bool fullscreen;
  final VoidCallback onTimeframe;
  final VoidCallback onIndicators;
  final VoidCallback onDrawings;
  final VoidCallback onFullscreen;
  final VoidCallback onCancelTool;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    final armed = tool;
    final Widget row;
    if (armed != null) {
      row = Row(
        children: [
          const SizedBox(width: 4),
          Icon(drawingIcons[armed], size: 20, color: c.fg),
          const SizedBox(width: LnSpace.xs),
          Expanded(
            child: Semantics(
              liveRegion: true,
              child: Text(
                '${context.t('ch_kind_$armed')} · ${placementHint(context, armed)}',
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: ln.text.caption.copyWith(color: c.fg),
              ),
            ),
          ),
          if (saving)
            _Saving(label: context.t('ch_saving'))
          else
            _ToolButton(
              label: context.t('cancelAction'),
              icon: FIcons.x,
              onTap: onCancelTool,
            ),
        ],
      );
    } else {
      final ready = !saving;
      row = Row(
        children: [
          Expanded(
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: Row(
                children: [
                  _ToolButton(
                    label: timeframe,
                    labelDirection: TextDirection.ltr,
                    semanticLabel: '${context.t('timeframe')} $timeframe',
                    icon: FIcons.clock,
                    onTap: ready ? onTimeframe : null,
                  ),
                  const SizedBox(width: LnSpace.xs),
                  _ToolButton(
                    label: context.t('ch_indicators'),
                    icon: FIcons.activity,
                    onTap: ready ? onIndicators : null,
                  ),
                  const SizedBox(width: LnSpace.xs),
                  _ToolButton(
                    label: context.t('ch_drawings'),
                    icon: FIcons.pencilRuler,
                    onTap: ready ? onDrawings : null,
                  ),
                ],
              ),
            ),
          ),
          if (saving) _Saving(label: context.t('ch_saving')),
          LnTappable(
            onTap: onFullscreen,
            semanticLabel: context.t(
              fullscreen ? 'chartCollapse' : 'chartExpand',
            ),
            excludeChildSemantics: true,
            child: SizedBox.square(
              dimension: LnSize.minTouch,
              child: Icon(
                fullscreen ? FIcons.minimize2 : FIcons.maximize2,
                size: 20,
                color: c.fg,
              ),
            ),
          ),
        ],
      );
    }
    return SizedBox(height: LnSize.minTouch, child: row);
  }
}

/// A 36 dp stadium in the light fill, inside a 48 dp touch target; dimmed while it waits.
class _ToolButton extends StatelessWidget {
  const _ToolButton({
    required this.label,
    required this.icon,
    this.onTap,
    this.semanticLabel,
    this.labelDirection,
  });

  final String label;
  final IconData icon;
  final VoidCallback? onTap;
  final String? semanticLabel;
  final TextDirection? labelDirection;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return LnTappable(
      onTap: onTap,
      haptic: true,
      enabled: onTap != null,
      semanticLabel: semanticLabel ?? label,
      excludeChildSemantics: true,
      child: Opacity(
        opacity: onTap == null ? LnPalette.disabledOpacity : 1,
        child: SizedBox(
          height: LnSize.minTouch,
          child: Center(
            widthFactor: 1,
            child: Container(
              height: LnChoiceChip.height,
              padding: const EdgeInsetsDirectional.symmetric(horizontal: 12),
              decoration: BoxDecoration(
                color: c.fill2,
                borderRadius: const BorderRadius.all(
                  Radius.circular(LnRadius.stadium),
                ),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(icon, size: 16, color: c.fg),
                  const SizedBox(width: 6),
                  Text(
                    label,
                    maxLines: 1,
                    textDirection: labelDirection,
                    style: ln.text.captionStrong.copyWith(color: c.fg),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _Saving extends StatelessWidget {
  const _Saving({required this.label});
  final String label;

  @override
  Widget build(BuildContext context) => SizedBox.square(
    dimension: LnSize.minTouch,
    child: Center(child: LnSpinner(semanticLabel: label)),
  );
}

Widget _label(BuildContext context, String text) {
  final ln = context.ln;
  return Padding(
    padding: const EdgeInsetsDirectional.fromSTEB(4, 16, 4, 8),
    child: Semantics(
      header: true,
      child: Text(
        text,
        style: ln.text.footnoteStrong.copyWith(color: ln.colors.fgMuted),
      ),
    ),
  );
}

/// A row of a sheet's list: a title, a muted line, and a remove button at its end.
class _RemovableRow extends StatelessWidget {
  const _RemovableRow({
    required this.title,
    required this.removeLabel,
    required this.onRemove,
    this.subtitle,
    this.icon,
  });

  final String title;
  final String? subtitle;
  final IconData? icon;
  final String removeLabel;
  final VoidCallback onRemove;

  @override
  Widget build(BuildContext context) {
    final ln = context.ln;
    final c = ln.colors;
    return ConstrainedBox(
      constraints: const BoxConstraints(minHeight: LnSize.minTouch),
      child: Row(
        children: [
          if (icon != null) ...[
            Icon(icon, size: 18, color: c.fgMuted),
            const SizedBox(width: LnSpace.sm),
          ],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  textDirection: readingDirection(title),
                  style: ln.text.body.copyWith(color: c.fg),
                ),
                if (subtitle != null)
                  Text(
                    subtitle!,
                    style: ln.text.caption.copyWith(color: c.fgMuted),
                  ),
              ],
            ),
          ),
          LnTappable(
            onTap: onRemove,
            haptic: true,
            semanticLabel: removeLabel,
            excludeChildSemantics: true,
            child: SizedBox.square(
              dimension: LnSize.minTouch,
              child: Icon(FIcons.trash2, size: 18, color: c.negative),
            ),
          ),
        ],
      ),
    );
  }
}

/// One of the 21 intervals; the current one is selected.
class TimeframeSheet extends StatelessWidget {
  const TimeframeSheet({super.key, required this.current});
  final String current;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    child: Wrap(
      spacing: 8,
      children: [
        for (final tf in chartTimeframes)
          LnChoiceChip(
            label: tf,
            textDirection: TextDirection.ltr,
            selected: tf == current,
            onTap: () => Navigator.of(context).pop(tf),
          ),
      ],
    ),
  );
}

/// The chart's indicators with a remove button each, and the form adding one (the Web chart
/// workspace's: a name, a period of 2 to 500, at most 12, no two alike). Pops the new list.
class IndicatorsSheet extends StatefulWidget {
  const IndicatorsSheet({super.key, required this.indicators});
  final List<Json> indicators;

  @override
  State<IndicatorsSheet> createState() => _IndicatorsSheetState();
}

class _IndicatorsSheetState extends State<IndicatorsSheet> {
  final _periodText = TextEditingController(text: '14');
  String _name = 'ema';
  int? _period = 14;

  @override
  void dispose() {
    _periodText.dispose();
    super.dispose();
  }

  bool get _canAdd {
    final period = _period;
    return period != null &&
        period >= 2 &&
        period <= 500 &&
        widget.indicators.length < 12 &&
        !widget.indicators.any(
          (i) =>
              asStr(i['name']).toLowerCase() == _name &&
              asInt(i['period']) == period,
        );
  }

  @override
  Widget build(BuildContext context) {
    final list = widget.indicators;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Flexible(
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (list.isEmpty)
                  Footnote(context.t('ch_noIndicators'))
                else
                  for (final (n, i) in list.indexed)
                    _RemovableRow(
                      title: indicatorLabel(i),
                      icon: FIcons.activity,
                      removeLabel: context.t('ch_remove', [indicatorLabel(i)]),
                      onRemove: () =>
                          Navigator.of(context)
                              .pop([...list.take(n), ...list.skip(n + 1)]),
                    ),
                _label(context, context.t('ch_addIndicator')),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final name in chartIndicators)
                      LnChoiceChip(
                        label: name.toUpperCase(),
                        textDirection: TextDirection.ltr,
                        selected: name == _name,
                        onTap: () => setState(() => _name = name),
                      ),
                  ],
                ),
                _label(context, context.t('ch_period')),
                LnTextField(
                  controller: _periodText,
                  hint: context.t('ch_periodHint'),
                  keyboardType: TextInputType.number,
                  inputFormatters: [FilteringTextInputFormatter.digitsOnly],
                  textDirection: TextDirection.ltr,
                  maxLength: 3,
                  onChanged: (v) => setState(() => _period = int.tryParse(v)),
                ),
                const SizedBox(height: LnSpace.md),
              ],
            ),
          ),
        ),
        BlockButton(
          label: context.t('ch_addIndicator'),
          onPressed: _canAdd
              ? () => Navigator.of(context).pop([
                  ...list,
                  {'name': _name, 'period': _period},
                ])
              : null,
        ),
      ],
    );
  }
}

/// What the drawings sheet chose.
sealed class DrawingChoice {
  const DrawingChoice();
}

/// Arm a drawing tool.
final class PlaceDrawing extends DrawingChoice {
  const PlaceDrawing(this.tool);
  final String tool;
}

/// Remove a saved drawing (as saved).
final class RemoveDrawing extends DrawingChoice {
  const RemoveDrawing(this.annotation);
  final Json annotation;
}

/// Add a price level at the price the owner typed, with its label (empty: none).
final class AddLevel extends DrawingChoice {
  const AddLevel(this.price, this.label);
  final double price;
  final String label;
}

/// The price the owner typed (ASCII or Arabic-Indic digits), when the server takes it: above
/// zero, at most 1e100 (lonora_core chart_annotations).
double? levelPrice(String text) {
  final price = double.tryParse(asciiDigits(text.trim()));
  return price != null && price.isFinite && price > 0 && price <= 1e100
      ? price
      : null;
}

/// The drawing tools, a price level at a typed price (the Web chart workspace's «Add line»), then
/// the chart's drawings, the agent's and the owner's, each removable.
class DrawingsSheet extends StatefulWidget {
  const DrawingsSheet({
    super.key,
    required this.annotations,
    required this.canAdd,
  });

  /// The drawings on this chart (the row's, as the server's scene holds them).
  final List<Json> annotations;

  /// Under the server's 100 drawings a chart holds.
  final bool canAdd;

  @override
  State<DrawingsSheet> createState() => _DrawingsSheetState();
}

class _DrawingsSheetState extends State<DrawingsSheet> {
  final _price = TextEditingController();
  final _text = TextEditingController();

  @override
  void dispose() {
    _price.dispose();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final drawings = [
      for (final a in widget.annotations)
        if (ChartDrawing.fromJson(a) case final d?) (a, d),
    ];
    final price = levelPrice(_price.text);
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _label(context, context.t('ch_tools')),
          if (widget.canAdd) ...[
            Wrap(
              spacing: 8,
              children: [
                for (final tool in drawingTools.keys)
                  LnChoiceChip(
                    label: context.t('ch_kind_$tool'),
                    icon: drawingIcons[tool],
                    selected: false,
                    onTap: () => Navigator.of(context).pop(PlaceDrawing(tool)),
                  ),
              ],
            ),
            _label(context, context.t('ch_addLine')),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Expanded(
                  child: LnTextField(
                    controller: _price,
                    hint: context.t('ch_linePrice'),
                    hintTextDirection: Directionality.of(context),
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    inputFormatters: [
                      FilteringTextInputFormatter.allow(
                        RegExp('[0-9٠-٩۰-۹.٫]'),
                      ),
                    ],
                    textDirection: TextDirection.ltr,
                    autocorrect: false,
                    enableSuggestions: false,
                    onChanged: (_) => setState(() {}),
                  ),
                ),
                const SizedBox(width: LnSpace.sm),
                Expanded(
                  child: LnTextField(
                    controller: _text,
                    hint: context.t('ch_lineLabel'),
                    maxLength: 1000,
                  ),
                ),
              ],
            ),
            const SizedBox(height: LnSpace.sm),
            BlockButton(
              label: context.t('ch_addLine'),
              variant: BlockButtonVariant.secondary,
              onPressed: price == null
                  ? null
                  : () =>
                        Navigator.of(context)
                            .pop(AddLevel(price, _text.text.trim())),
            ),
          ] else
            Footnote(context.t('ch_full')),
          _label(context, context.t('ch_onChart')),
          if (drawings.isEmpty)
            Footnote(context.t('ch_noDrawings'))
          else
            for (final (raw, d) in drawings)
              _RemovableRow(
                title: d.label.isEmpty
                    ? context.t('ch_kind_${d.kind}')
                    : d.label,
                subtitle: [
                  if (d.label.isNotEmpty) context.t('ch_kind_${d.kind}'),
                  context.t(d.byAgent ? 'ch_byAgent' : 'you'),
                ].join(dotSeparator),
                icon: drawingIcons[d.kind],
                removeLabel: context.t('ch_remove', [
                  d.label.isEmpty ? context.t('ch_kind_${d.kind}') : d.label,
                ]),
                onRemove: () => Navigator.of(context).pop(RemoveDrawing(raw)),
              ),
        ],
      ),
    );
  }
}

/// The text of a note placed on the chart; pops it.
class NoteSheet extends StatefulWidget {
  const NoteSheet({super.key});

  @override
  State<NoteSheet> createState() => _NoteSheetState();
}

class _NoteSheetState extends State<NoteSheet> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      LnTextField(
        controller: _text,
        hint: context.t('ch_noteHint'),
        autofocus: true,
        maxLines: 4,
        minLines: 2,
        maxLength: 1000,
        onChanged: (_) => setState(() {}),
      ),
      const SizedBox(height: LnSpace.md),
      BlockButton(
        label: context.t('save'),
        onPressed: _text.text.trim().isEmpty
            ? null
            : () => Navigator.of(context).pop(_text.text.trim()),
      ),
    ],
  );
}
