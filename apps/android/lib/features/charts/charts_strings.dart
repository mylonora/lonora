import 'package:flutter/foundation.dart'
    show LicenseEntryWithLineBreaks, LicenseRegistry;
import 'package:flutter/services.dart' show rootBundle;

import '../../l10n/l10n.dart';

/// The licence files bundled with the chart page (assets/chart/vendor): KLineChart's notice and
/// licence, and the licence of the Lightweight Charts code its build holds.
const chartLicenseFiles = ['NOTICE', 'LICENSE', 'LICENSE-lightweight-charts'];

bool _licensed = false;

/// Lists the chart page's bundled licences with the app's other ones (About › Open-source
/// licenses), under KLineChart's package name; read only when that list is.
void registerChartLicenses() {
  if (_licensed) return;
  _licensed = true;
  LicenseRegistry.addLicense(() async* {
    for (final file in chartLicenseFiles) {
      yield LicenseEntryWithLineBreaks(const [
        'klinecharts',
      ], await rootBundle.loadString('assets/chart/vendor/$file'));
    }
  });
}

/// Android-only labels of the charts screen. Lonora's own chart keys (charts, chartEmpty,
/// chartDataEmpty, chartInitializing, chartUpdated, chartExpand, chartCollapse,
/// chartRendererUnavailable, createChart, chooseAccount, chooseSymbol, brokerMissing, timeframe,
/// quote, bid, ask…) are used directly. The toolbar's words follow the Web chart workspace's
/// (Indicators, Add indicator, Period, the drawing kinds, Remove).
///
/// It runs at start-up (registerAllStrings), so it lists the chart's licences too.
void registerChartsStrings([L10n? l10n]) {
  registerChartLicenses();
  final target = l10n ?? L10n.instance;
  if (target.has('ch_refreshRequested')) return;
  target.register(_chartsStrings);
}

const Map<String, List<String>> _chartsStrings = {
  'ch_refreshRequested': ['طُلب تحديث الرسم', 'Chart refresh requested'],
  'ch_candles': ['{0} شمعة', '{0} candles'],
  'ch_crosshair': [
    'المس الرسم لقراءة شمعة، واسحب للتنقل، وباعد بإصبعين للتكبير',
    'Touch the chart to read a candle, drag to move, pinch to zoom',
  ],
  'ch_notes': ['ملاحظات الرسم', 'Chart notes'],
  // The toolbar.
  'ch_indicators': ['المؤشرات', 'Indicators'],
  'ch_addIndicator': ['إضافة مؤشر', 'Add indicator'],
  'ch_period': ['الفترة', 'Period'],
  'ch_periodHint': ['من 2 إلى 500', 'From 2 to 500'],
  'ch_noIndicators': [
    'لا مؤشرات على هذا الرسم بعد',
    'No indicators on this chart yet',
  ],
  'ch_drawings': ['الرسومات', 'Drawings'],
  'ch_tools': ['أدوات الرسم', 'Drawing tools'],
  'ch_onChart': ['على هذا الرسم', 'On this chart'],
  'ch_full': [
    'يتسع هذا الرسم لـ100 رسمة: أزل واحدة لتضيف أخرى',
    'This chart holds 100 drawings: remove one to add another',
  ],
  'ch_noDrawings': [
    'لا رسومات على هذا الرسم بعد',
    'No drawings on this chart yet',
  ],
  'ch_byAgent': ['الوكيل', 'Agent'],
  'ch_remove': ['إزالة {0}', 'Remove {0}'],
  'ch_saving': ['جارٍ الحفظ', 'Saving'],
  // The ten drawing kinds (lonora_core chart_annotations).
  'ch_kind_price': ['المستوى السعري', 'Price level'],
  'ch_kind_horizontal_line': ['المستوى السعري', 'Price level'],
  'ch_kind_trend_line': ['خط اتجاه', 'Trend line'],
  'ch_kind_ray': ['شعاع', 'Ray'],
  'ch_kind_arrow': ['سهم', 'Arrow'],
  'ch_kind_price_zone': ['منطقة سعرية', 'Price zone'],
  'ch_kind_channel': ['القناة', 'Channel'],
  'ch_kind_fibonacci': ['فيبوناتشي', 'Fibonacci'],
  'ch_kind_scenario': ['سيناريو', 'Scenario'],
  'ch_kind_note': ['ملاحظة', 'Note'],
  // What the owner taps while placing a drawing, by the taps it takes.
  'ch_place_1': ['المس الرسم حيث تضعه', 'Tap the chart where it goes'],
  'ch_place_2': ['المس البداية ثم النهاية', 'Tap the start, then the end'],
  'ch_place_channel': [
    'المس البداية ثم النهاية ثم الخط الموازي',
    'Tap the start, the end, then the parallel line',
  ],
  'ch_place_scenario': [
    'المس الدخول ثم الهدف ثم الإيقاف',
    'Tap the entry, the target, then the stop',
  ],
  'ch_noteHint': ['اكتب الملاحظة', 'Write the note'],
  // A price level at a typed price (the Web chart workspace's form).
  'ch_addLine': ['إضافة خط', 'Add line'],
  'ch_linePrice': ['السعر', 'Price'],
  'ch_lineLabel': ['التسمية', 'Label'],
  // Points the server would refuse (lonora_core chart_annotations): not saved, placed again.
  'ch_unplaced_same_time': [
    'ضع النقطتين على شمعتين مختلفتين',
    'Place the two points on different candles',
  ],
  'ch_unplaced_same_price': [
    'ضع النقطتين عند سعرين مختلفين',
    'Place the two points at different prices',
  ],
  'ch_unplaced_on_line': [
    'ضع الخط الموازي بعيدًا عن الخط الأول',
    'Place the parallel line away from the first line',
  ],
  'ch_unplaced_scenario_order': [
    'ضع الهدف بعد الدخول، والإيقاف في الجهة الأخرى من الدخول',
    'Place the target after the entry, and the stop on the other side of the entry',
  ],
  // The server's refusal of a drawing (lonora_core chart_annotations).
  'invalid_chart_annotation': [
    'تعذّر حفظ الرسم: نقاطه غير صالحة. ارسمه مجددًا.',
    'The drawing could not be saved: its points are not valid. Draw it again.',
  ],
};
