// The symbol sheet's price sparkline on fl_chart, and the readout time it and the charts screen
// print. The market chart itself is KLineChart (kline_chart.dart).
import 'dart:math' as math;

import 'package:fl_chart/fl_chart.dart';
import 'package:flutter/widgets.dart';

import '../../design/design.dart';
import '../market/market_data.dart';

String _two(int v) => v.toString().padLeft(2, '0');

/// A candle's full time for the readout: 2026-11-27 14:00.
String readoutTime(DateTime t) =>
    '${t.year}-${_two(t.month)}-${_two(t.day)} ${_two(t.hour)}:${_two(t.minute)}';

/// A small closing-price line (symbol sheet), green when the last close is at or above the
/// first, red otherwise, with a soft fill under it.
class PriceSparkline extends StatelessWidget {
  const PriceSparkline({
    super.key,
    required this.candles,
    this.height = 96,
    this.semanticLabel,
  });

  final List<MarketCandle> candles;
  final double height;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final c = context.ln.colors;
    if (candles.length < 2) return SizedBox(height: height);
    final up = candles.last.close >= candles.first.close;
    final color = up ? c.positive : c.negative;
    var lo = double.infinity, hi = double.negativeInfinity;
    for (final k in candles) {
      lo = math.min(lo, k.close);
      hi = math.max(hi, k.close);
    }
    final pad = (hi - lo) == 0 ? (hi.abs() * 0.001 + 1e-9) : (hi - lo) * 0.1;
    return Semantics(
      image: true,
      label: semanticLabel,
      child: Directionality(
        textDirection: TextDirection.ltr,
        child: SizedBox(
          height: height,
          child: LineChart(
            LineChartData(
              minY: lo - pad,
              maxY: hi + pad,
              lineBarsData: [
                LineChartBarData(
                  spots: [
                    for (final (i, k) in candles.indexed)
                      FlSpot(i.toDouble(), k.close),
                  ],
                  color: color,
                  barWidth: 2,
                  isCurved: true,
                  curveSmoothness: 0.2,
                  dotData: const FlDotData(show: false),
                  belowBarData: BarAreaData(
                    show: true,
                    color: color.withValues(alpha: 0.12),
                  ),
                ),
              ],
              titlesData: const FlTitlesData(show: false),
              gridData: const FlGridData(show: false),
              borderData: FlBorderData(show: false),
              lineTouchData: const LineTouchData(enabled: false),
            ),
            duration: Duration.zero,
          ),
        ),
      ),
    );
  }
}
