// Lonora's persistent market charts (apps/mobile app/charts.tsx): the charts of a conversation or
// an agent as chips «SYMBOL · TF», the stored scene drawn by KLineChart as the server draws it for
// the agent (kline_chart.dart: candles, the server's indicator series, every saved drawing), a
// light toolbar (timeframe, indicators, drawings, full screen) whose edits are saved as the Web
// chart workspace saves them (`PUT /charts/{id}`), its quote, a refresh request, live updates
// (`cloud_charts.scene_updated`) and chart creation (account, exact broker symbol — never
// auto-picked — and one of the 21 MT5 intervals). Composed from the kit.
import 'dart:async';

import 'package:async_redux/async_redux.dart';
import 'package:collection/collection.dart';
import 'package:flutter/material.dart' show Scaffold;
import 'package:flutter/services.dart';
import 'package:flutter/widgets.dart';
import 'package:forui/forui.dart' show FIcons;
import 'package:go_router/go_router.dart';

import '../../app/routes.dart';
import '../../core/api/api_error.dart';
import '../../core/broker_identity.dart';
import '../../core/json.dart';
import '../../core/models/models.dart';
import '../../core/realtime/lonora_event.dart';
import '../../design/design.dart';
import '../../l10n/l10n.dart';
import '../../state/app_state.dart';
import '../../state/realtime.dart';
import '../market/market_data.dart';
import '../market/market_kit.dart';
import '../market/market_widgets.dart' show FactRow, FactsCard;
import '../settings/settings_common.dart'
    show ChoiceTile, LnRefresh, LoadFailure, errorMessage, showErrorToast;
import 'chart_toolbar.dart';
import 'charts_data.dart';
import 'kline_chart.dart';
import 'sparkline.dart' show readoutTime;

class ChartsScreen extends StatefulWidget {
  const ChartsScreen({
    super.key,
    this.threadId,
    this.agentId,
    this.chartId,
    this.chartSurface,
  });
  final String? threadId;
  final String? agentId;
  final String? chartId;

  /// The chart page's WebView (a fake in tests); the app's WebView by default.
  final ChartSurface Function()? chartSurface;

  /// How often the open scene and the list are read again while in front (the Expo app polls
  /// every 5 s; events make most reads immediate).
  static const sceneEvery = Duration(seconds: 5);

  @override
  State<ChartsScreen> createState() => _ChartsScreenState();
}

class _ChartsScreenState extends State<ChartsScreen>
    with WidgetsBindingObserver {
  List<ChartRow>? _charts;
  Object? _listError;
  String? _selected;
  ChartScene? _scene;
  Object? _sceneError;
  bool _requesting = false;
  bool _foreground = true;
  bool _sceneBusy = false;
  bool _sceneDirty = false;
  Timer? _timer;
  int _ticks = 0;
  StreamSubscription<LonoraEvent>? _events;

  /// The chart page, kept while its view moves between the page and full screen.
  late final ChartPageController _page;
  final _chartKey = GlobalKey();

  /// The drawing type the owner's taps place, or null.
  String? _tool;

  /// An edit of the chart is being saved.
  bool _saving = false;
  bool _fullscreen = false;

  @override
  void initState() {
    super.initState();
    _page = ChartPageController(surface: widget.chartSurface)
      ..onDrawn = _onDrawn
      ..onUnplaced = _onUnplaced;
    WidgetsBinding.instance.addObserver(this);
    unawaited(_loadList());
    _timer = Timer.periodic(ChartsScreen.sceneEvery, (_) {
      if (!_foreground || !mounted) return;
      if (!TickerMode.getValuesNotifier(context).value.enabled) return;
      _ticks++;
      unawaited(_loadScene());
      if (_ticks % 3 == 0) unawaited(_loadList());
    });
    try {
      _events = realtime.events.listen(_onEvent);
    } catch (_) {
      // No realtime controller (previews): the timer keeps the scene fresh.
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    unawaited(_events?.cancel());
    _page.dispose();
    if (_fullscreen) {
      unawaited(SystemChrome.setEnabledSystemUIMode(SystemUiMode.edgeToEdge));
    }
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final front = state == AppLifecycleState.resumed;
    if (front && !_foreground) unawaited(_loadScene());
    _foreground = front;
  }

  void _onEvent(LonoraEvent e) {
    if (e.kind == 'cloud_charts.scene_updated') {
      if (e.payload['id'] == _selected) unawaited(_loadScene());
    } else if (e.kind.startsWith('cloud_charts.')) {
      unawaited(_loadList());
    }
  }

  Agent? get _agent {
    final id = widget.agentId;
    if (id == null) return null;
    return StoreProvider.state<AppState>(context).shell.agents[id];
  }

  ChartRow? get _row => _charts?.where((r) => r.id == _selected).firstOrNull;

  /// The agent's own market only, when it is bound to one (apps/mobile app/charts.tsx load).
  List<ChartRow> _filter(List<ChartRow> all) {
    final agent = _agent;
    final account = agent?.tradingAccountId;
    if (agent == null || account == null || account.isEmpty) return all;
    return [
      for (final r in all)
        if (r.accountId == account &&
            r.symbol == agent.tradingSymbol &&
            (r.agentId == null || r.agentId == agent.id))
          r,
    ];
  }

  Future<void> _loadList() async {
    try {
      final fetched = _filter(await fetchCharts(threadId: widget.threadId));
      if (!mounted) return;
      // A read that started before the owner's own save keeps the saved row.
      final rows = [
        for (final r in fetched)
          switch (_charts?.firstWhereOrNull((o) => o.id == r.id)) {
            final ChartRow o when o.version > r.version => o,
            _ => r,
          },
      ];
      final keep = rows.any((r) => r.id == _selected);
      final next = keep
          ? _selected
          : (rows.where((r) => r.id == widget.chartId).firstOrNull ??
                    rows.firstOrNull)
                ?.id;
      setState(() {
        _charts = rows;
        _listError = null;
      });
      if (next != _selected) _select(next);
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted) setState(() => _listError = e);
    }
  }

  void _select(String? id) {
    setState(() {
      _selected = id;
      _scene = null;
      _sceneError = null;
      _tool = null;
    });
    unawaited(_loadScene());
  }

  /// Reads the selected scene; a read asked while one runs is done right after it.
  Future<void> _loadScene() async {
    final id = _selected;
    if (id == null) return;
    if (_sceneBusy) {
      _sceneDirty = true;
      return;
    }
    _sceneBusy = true;
    _sceneDirty = false;
    try {
      final scene = await fetchScene(id);
      if (!mounted || id != _selected) return;
      setState(() {
        final old = _scene;
        if (old == null || old.acceptsUpdate(scene)) _scene = scene;
        _sceneError = null;
      });
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted && id == _selected) setState(() => _sceneError = e);
    } finally {
      _sceneBusy = false;
      if (_sceneDirty && mounted) unawaited(_loadScene());
    }
  }

  Future<void> _refreshAll() async {
    await _loadList();
    await _loadScene();
  }

  Future<void> _requestRefresh() async {
    final id = _selected;
    if (id == null || _requesting) return;
    setState(() => _requesting = true);
    try {
      await requestChartRefresh(id);
      if (mounted) {
        LnToast.show(context, context.t('ch_refreshRequested'));
      }
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) setState(() => _requesting = false);
    }
  }

  Future<void> _create() async {
    final agent = _agent;
    final created = await showLnSheet<ChartRow>(
      context,
      title: context.t('createChart'),
      maxHeightFraction: 0.94,
      builder: (_) => CreateChartSheet(
        agentId: widget.agentId,
        threadId: widget.threadId,
        lockedAccount: agent?.tradingAccountId,
        lockedSymbol: agent?.tradingSymbol,
      ),
    );
    if (created == null || !mounted) return;
    await _loadList();
    if (mounted) _select(created.id);
  }

  // ---- The owner's edits: saved as the agent's are, then drawn from the server's next scene ----

  /// Saves [change] to the selected chart; the armed tool and a placed drawing end with it.
  Future<void> _save(Json Function(Json payload) change) async {
    final row = _row;
    if (row == null || _saving) return;
    setState(() => _saving = true);
    try {
      final saved = await saveChart(row, change);
      if (!mounted) return;
      setState(() {
        _charts = [
          for (final r in _charts ?? const <ChartRow>[])
            r.id == saved.id ? saved : r,
        ];
      });
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted) showErrorToast(context, e);
    } finally {
      if (mounted) {
        setState(() {
          _saving = false;
          _tool = null;
        });
      }
    }
  }

  Future<void> _onDrawn(Json drawing) async {
    if (_saving || _row == null) return;
    String? text;
    if (drawing['type'] == 'note') {
      text = await showLnSheet<String>(
        context,
        title: context.t('ch_kind_note'),
        builder: (_) => const NoteSheet(),
      );
      if (!mounted) return;
      if (text == null) {
        setState(() => _tool = null);
        return;
      }
    }
    await _save(
      (payload) => {
        ...payload,
        'annotations': [
          ...asJsonList(payload['annotations']),
          ownerDrawing(drawing, text: text),
        ],
      },
    );
  }

  /// The page did not send the owner's points, which the server would refuse: why, and the tool
  /// stays armed.
  void _onUnplaced(String code) {
    if (mounted) LnToast.show(context, context.t('ch_unplaced_$code'));
  }

  Future<void> _pickTimeframe(ChartRow row) async {
    final tf = await showLnSheet<String>(
      context,
      title: context.t('timeframe'),
      builder: (_) => TimeframeSheet(current: row.timeframe),
    );
    if (tf == null || tf == row.timeframe || !mounted) return;
    await _save((payload) => {...payload, 'timeframe': tf});
  }

  Future<void> _editIndicators(ChartRow row) async {
    final list = await showLnSheet<List<Json>>(
      context,
      title: context.t('ch_indicators'),
      maxHeightFraction: 0.94,
      builder: (_) => IndicatorsSheet(indicators: row.indicators),
    );
    if (list == null || !mounted) return;
    await _save((payload) => {...payload, 'indicators': list});
  }

  Future<void> _openDrawings(ChartRow row) async {
    final choice = await showLnSheet<DrawingChoice>(
      context,
      title: context.t('ch_drawings'),
      maxHeightFraction: 0.94,
      builder: (_) => DrawingsSheet(
        annotations: row.sceneAnnotations,
        canAdd: row.annotations.length < 100,
      ),
    );
    if (!mounted) return;
    switch (choice) {
      case PlaceDrawing(:final tool):
        setState(() => _tool = tool);
      case AddLevel(:final price, :final label):
        await _save(
          (payload) => {
            ...payload,
            'annotations': [
              ...asJsonList(payload['annotations']),
              ownerDrawing({
                'type': 'horizontal_line',
                'price': price,
              }, text: label),
            ],
          },
        );
      case RemoveDrawing(:final annotation):
        await _save(
          (payload) => {
            ...payload,
            'annotations': withoutDrawing(
              asJsonList(payload['annotations']),
              annotation,
            ),
          },
        );
      case null:
        break;
    }
  }

  void _setFullscreen(bool on) {
    if (on == _fullscreen) return;
    unawaited(
      SystemChrome.setEnabledSystemUIMode(
        on ? SystemUiMode.immersiveSticky : SystemUiMode.edgeToEdge,
      ),
    );
    setState(() => _fullscreen = on);
  }

  Widget _toolbar(ChartRow row) => ChartToolbar(
    timeframe: row.timeframe,
    tool: _tool,
    saving: _saving,
    fullscreen: _fullscreen,
    onTimeframe: () => _pickTimeframe(row),
    onIndicators: () => _editIndicators(row),
    onDrawings: () => _openDrawings(row),
    onFullscreen: () => _setFullscreen(!_fullscreen),
    onCancelTool: () => setState(() => _tool = null),
  );

  /// The chart; without [scene] veiled, and kept with its WebView while the next scene loads.
  Widget _chart(ChartRow row, ChartScene? scene) => KLineChartView(
    key: _chartKey,
    controller: _page,
    scene: scene == null ? null : sceneToDraw(scene, row),
    accountId: row.accountId,
    tool: _tool,
    allTouches: _fullscreen || _tool != null,
    semanticLabel: scene == null
        ? null
        : '${scene.symbol} · ${scene.timeframe}',
  );

  @override
  Widget build(BuildContext context) {
    ensureWpfStrings(context);
    final charts = _charts;
    final row = _row;
    final scene = _scene;
    if (_fullscreen &&
        row != null &&
        scene != null &&
        scene.candles.isNotEmpty) {
      return _fullscreenPage(row, scene);
    }
    final Widget body;
    if (charts == null && _listError != null) {
      body = LoadFailure(
        error: _listError!,
        onRetry: () {
          setState(() => _listError = null);
          unawaited(_loadList());
        },
      );
    } else if (charts == null) {
      body = const Center(child: LnSpinner(size: 28));
    } else if (charts.isEmpty) {
      body = LnRefresh(
        onRefresh: _refreshAll,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            const SizedBox(height: 120),
            EmptyState(
              icon: FIcons.chartCandlestick,
              title: context.t('chartEmpty'),
              actionLabel: context.t('createChart'),
              onAction: _create,
            ),
          ],
        ),
      );
    } else {
      body = LnRefresh(onRefresh: _refreshAll, child: _content(charts));
    }
    return PushedPage(
      title: context.t('charts'),
      fallback: Routes.market,
      trailing: [
        CircleIconButton(
          icon: const Icon(FIcons.plus),
          semanticLabel: context.t('createChart'),
          onTap: _create,
        ),
      ],
      body: body,
    );
  }

  /// The chart and its toolbar across the screen, the system bars hidden; back leaves full screen.
  Widget _fullscreenPage(ChartRow row, ChartScene scene) {
    final c = context.ln.colors;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) _setFullscreen(false);
      },
      child: Scaffold(
        backgroundColor: c.bg,
        body: SafeArea(
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsetsDirectional.symmetric(
                  horizontal: LnSpace.xs,
                ),
                child: _toolbar(row),
              ),
              Expanded(child: _chart(row, scene)),
            ],
          ),
        ),
      ),
    );
  }

  Widget _content(List<ChartRow> charts) {
    final ln = context.ln;
    final c = ln.colors;
    final current = charts.where((r) => r.id == _selected).firstOrNull;
    final scene = _scene;
    final children = <Widget>[
      LnChipStrip(
        children: [
          for (final r in charts)
            LnChoiceChip(
              label: '${r.symbol} · ${r.timeframe}',
              textDirection: TextDirection.ltr,
              selected: r.id == _selected,
              onTap: () {
                if (r.id != _selected) _select(r.id);
              },
            ),
        ],
      ),
      const SizedBox(height: LnSpace.sm),
    ];
    if (current != null) {
      children.add(
        Padding(
          padding: const EdgeInsetsDirectional.fromSTEB(
            LnSpace.pageGutter,
            0,
            LnSpace.pageGutter - 2,
            0,
          ),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      current.symbol,
                      textDirection: TextDirection.ltr,
                      style: ln.text.largeTitle.copyWith(color: c.fg),
                    ),
                    Text(
                      current.timeframe,
                      textDirection: TextDirection.ltr,
                      style: ln.text.footnote.copyWith(color: c.fgMuted),
                    ),
                  ],
                ),
              ),
              if (scene?.quote != null)
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(
                      marketNumber(scene!.quote!.bid),
                      textDirection: TextDirection.ltr,
                      style: ln.text.headline.copyWith(color: c.fg),
                    ),
                    Text(
                      '${context.t('ask')} ${ltr(marketNumber(scene.quote!.ask))}',
                      style: ln.text.footnote.copyWith(color: c.fgMuted),
                    ),
                  ],
                ),
              const SizedBox(width: 4),
              _requesting
                  ? const SizedBox.square(
                      dimension: 48,
                      child: Center(child: LnSpinner()),
                    )
                  : CircleIconButton(
                      icon: const Icon(FIcons.refreshCw),
                      semanticLabel: context.t('refresh'),
                      onTap: _requestRefresh,
                    ),
            ],
          ),
        ),
      );
      children.add(const SizedBox(height: LnSpace.sm));
      children.addAll(_scenePart(current, scene));
      if (current.threadId != null && current.threadId != widget.threadId) {
        children
          ..add(const SizedBox(height: LnSpace.lg))
          ..add(
            Padding(
              padding: const EdgeInsetsDirectional.symmetric(
                horizontal: LnSpace.pageGutter,
              ),
              child: BlockButton(
                label: context.t('openConversation'),
                icon: FIcons.messageCircle,
                variant: BlockButtonVariant.secondary,
                onPressed: () => context.go(Routes.thread(current.threadId!)),
              ),
            ),
          );
      }
    }
    return ListView(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: EdgeInsets.only(
        bottom: LnSpace.xxl + MediaQuery.paddingOf(context).bottom,
      ),
      children: children,
    );
  }

  List<Widget> _scenePart(ChartRow current, ChartScene? scene) {
    final ln = context.ln;
    final c = ln.colors;
    const gutter = EdgeInsetsDirectional.symmetric(
      horizontal: LnSpace.pageGutter,
    );
    bool initializing(Object? e) =>
        e is ApiError && e.code == 'chart_initializing';
    final height = (MediaQuery.sizeOf(context).height * 0.52).clamp(
      320.0,
      480.0,
    );
    // No chart to draw: the chart stays in the tree, hidden and still, so its WebView is not
    // dropped and made again for the next scene (a chart switch, an empty chart, a failed read).
    Widget hidden() => Visibility(
      visible: false,
      maintainState: true,
      child: SizedBox(height: height, child: _chart(current, null)),
    );
    if (scene == null) {
      final error = _sceneError;
      if (initializing(error)) {
        return [
          const SizedBox(height: 60),
          const Center(child: LnSpinner(size: 24)),
          const SizedBox(height: 12),
          Center(
            child: Text(
              context.t('chartInitializing'),
              style: ln.text.caption.copyWith(color: c.fgMuted),
            ),
          ),
          hidden(),
        ];
      }
      if (error != null) {
        return [
          const SizedBox(height: 40),
          LoadFailure(
            error: error,
            onRetry: () {
              setState(() => _sceneError = null);
              unawaited(_loadScene());
            },
          ),
          hidden(),
        ];
      }
      return [
        const SizedBox(height: 80),
        const Center(child: LnSpinner(size: 28)),
        hidden(),
      ];
    }
    if (scene.candles.isEmpty) {
      return [
        const SizedBox(height: 40),
        EmptyState(
          icon: FIcons.chartCandlestick,
          title: context.t('chartDataEmpty'),
        ),
        hidden(),
      ];
    }
    // A later read failed (broker gone, offline): the chart shown is the last one read. While the
    // server prepares a new timeframe or new indicators, the chart shown is the last one too; so
    // it is while the server prepares an edit the screen has not read yet (the agent's). The
    // owner's own drawings are shown at once (sceneToDraw), so the server preparing them is not.
    final error = _sceneError;
    final preparing =
        sceneReshaping(scene, current) ||
        (initializing(error) && current.version <= scene.revision);
    final stale = error == null || initializing(error)
        ? null
        : errorMessage(context, error);
    final notes = scene.notes(accountId: current.accountId);
    return [
      if (stale != null)
        Footnote(stale, icon: FIcons.triangleAlert)
      else if (preparing)
        Footnote(context.t('chartInitializing'), icon: FIcons.hourglass),
      Padding(
        padding: const EdgeInsetsDirectional.symmetric(
          horizontal: LnSpace.pageGutter - 4,
        ),
        child: _toolbar(current),
      ),
      SizedBox(height: height, child: _chart(current, scene)),
      Footnote(context.t('ch_crosshair'), icon: FIcons.move),
      if (scene.quote != null) ...[
        const SizedBox(height: LnSpace.sm),
        Padding(
          padding: gutter,
          child: FactsCard(
            title: context.t('quote'),
            children: [
              FactRow(
                label: context.t('bid'),
                value: marketNumber(scene.quote!.bid),
              ),
              FactRow(
                label: context.t('ask'),
                value: marketNumber(scene.quote!.ask),
              ),
              FactRow(
                label: context.t('mk_spread'),
                value: scene.quote!.spread,
              ),
              if (scene.quote!.source.isNotEmpty)
                FactRow(
                  label: context.t('mk_source'),
                  value: quoteSource(context, scene.quote!.source),
                ),
            ],
          ),
        ),
      ],
      if (notes.isNotEmpty) ...[
        const SizedBox(height: LnSpace.sm),
        Padding(
          padding: gutter,
          child: FactsCard(
            title: context.t('ch_notes'),
            children: [
              for (final n in notes)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Text(
                    n,
                    textDirection: readingDirection(n),
                    style: ln.text.caption.copyWith(color: c.fg),
                  ),
                ),
            ],
          ),
        ),
      ],
      if (scene.updatedAt != null)
        Footnote(
          // A date: in the date digits; the chart's own axes stay Latin.
          '${context.t('chartUpdated')} · '
          '${ltr(dateDigits(readoutTime(scene.updatedAt!), context.l10n.lang))}',
        ),
    ];
  }
}

/// Chart creation (apps/mobile app/charts.tsx create): an enabled broker account, then one of
/// its exact symbols (never picked automatically), then an interval; Save posts the chart.
/// An agent bound to a market locks its account and symbol.
class CreateChartSheet extends StatefulWidget {
  const CreateChartSheet({
    super.key,
    this.agentId,
    this.threadId,
    this.lockedAccount,
    this.lockedSymbol,
  });

  final String? agentId;
  final String? threadId;
  final String? lockedAccount;
  final String? lockedSymbol;

  @override
  State<CreateChartSheet> createState() => _CreateChartSheetState();
}

class _CreateChartSheetState extends State<CreateChartSheet> {
  /// Every connection (labels count over all of them, as on the Web).
  List<MarketConnection> _all = const [];
  List<MarketConnection>? _connections;
  Object? _error;
  String? _account;
  List<String>? _symbols;
  String? _symbol;
  String _timeframe = '1h';
  String _query = '';
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    unawaited(_loadConnections());
  }

  Future<void> _loadConnections() async {
    try {
      final all = await fetchMarketConnections();
      final locked = widget.lockedAccount;
      final enabled = [
        for (final c in all)
          if (c.enabled && (locked == null || locked.isEmpty || c.id == locked))
            c,
      ];
      if (!mounted) return;
      setState(() {
        _all = all;
        _connections = enabled;
      });
      if (locked != null && enabled.any((c) => c.id == locked)) {
        await _pickAccount(locked);
      }
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _pickAccount(String id) async {
    setState(() {
      _account = id;
      _symbols = null;
      _symbol = null;
    });
    try {
      final rows = await fetchMarketSymbols(id);
      if (!mounted || _account != id) return;
      final locked = widget.lockedSymbol;
      final matching = locked == null || locked.isEmpty
          ? rows
          : rows.where((s) => s == locked).toList();
      setState(() {
        _symbols = matching;
        // The broker catalog is not an instruction to pick its first market: only an
        // agent's exact binding fills the field.
        _symbol = id == widget.lockedAccount && matching.contains(locked)
            ? locked
            : null;
      });
    } on SessionRequestCancelled {
      return;
    } catch (e) {
      if (mounted) setState(() => _error = e);
    }
  }

  Future<void> _save() async {
    final account = _account, symbol = _symbol;
    if (account == null || symbol == null || _busy) return;
    setState(() => _busy = true);
    try {
      final chart = await createChart(
        accountId: account,
        symbol: symbol,
        timeframe: _timeframe,
        agentId: widget.agentId,
        threadId: widget.threadId,
      );
      if (mounted) Navigator.of(context).pop(chart);
    } catch (e) {
      if (mounted) {
        setState(() {
          _busy = false;
          _error = e;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    ensureWpfStrings(context);
    final ln = context.ln;
    final c = ln.colors;
    final connections = _connections;
    final symbols = _symbols;
    final needle = _query.trim().toUpperCase();
    final hits = symbols == null
        ? const <String>[]
        : [
            for (final s in symbols)
              if (needle.isEmpty || s.toUpperCase().contains(needle)) s,
          ];
    Widget label(String text) => Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(4, 16, 4, 8),
      child: Text(
        text,
        style: ln.text.footnoteStrong.copyWith(color: c.fgMuted),
      ),
    );
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Flexible(
          child: SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (_error != null)
                  Footnote(
                    errorMessage(context, _error!) ??
                        context.t('request_failed'),
                    icon: FIcons.triangleAlert,
                  ),
                label(context.t('brokerAccount')),
                if (connections == null)
                  const Padding(
                    padding: EdgeInsets.all(16),
                    child: Center(child: LnSpinner()),
                  )
                else if (connections.isEmpty)
                  Footnote(context.t('brokerMissing'))
                else
                  LnSection(
                    padding: EdgeInsets.zero,
                    children: [
                      for (final x in connections)
                        ChoiceTile(
                          title: brokerAccountLabel(
                            context.l10n,
                            x.raw,
                            _all.indexOf(x),
                          ),
                          icon: x.isSimulation
                              ? FIcons.flaskConical
                              : FIcons.landmark,
                          selected: x.id == _account,
                          enabled: widget.lockedAccount == null,
                          onSelect: () => _pickAccount(x.id),
                        ),
                    ],
                  ),
                if (_account != null) ...[
                  label(context.t('symbol')),
                  if (symbols == null)
                    const Padding(
                      padding: EdgeInsets.all(16),
                      child: Center(child: LnSpinner()),
                    )
                  else ...[
                    if (widget.lockedSymbol == null && symbols.length > 6)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 8),
                        child: LnTextField(
                          hint: context.t('searchBrokerSymbols'),
                          prefix: const Icon(FIcons.search),
                          onChanged: (v) => setState(() => _query = v),
                        ),
                      ),
                    if (hits.isEmpty)
                      Footnote(context.t('noResults'))
                    else
                      LnSection(
                        padding: EdgeInsets.zero,
                        children: [
                          for (final s in hits.take(8))
                            ChoiceTile(
                              title: s,
                              selected: s == _symbol,
                              onSelect: () => setState(() => _symbol = s),
                            ),
                        ],
                      ),
                  ],
                ],
                label(context.t('timeframe')),
                Wrap(
                  spacing: 8,
                  children: [
                    for (final tf in chartTimeframes)
                      LnChoiceChip(
                        label: tf,
                        textDirection: TextDirection.ltr,
                        selected: tf == _timeframe,
                        onTap: () => setState(() => _timeframe = tf),
                      ),
                  ],
                ),
                const SizedBox(height: 16),
              ],
            ),
          ),
        ),
        BlockButton(
          label: context.t('save'),
          loading: _busy,
          onPressed: _account == null || _symbol == null ? null : _save,
        ),
      ],
    );
  }
}
