// The safety sheet's signed-grant line: which markets (full delegation, every pair, or the
// pairs, isolated and joined in the owner's language), until when, and whether the owner's
// own positions are included, from Lonora's shared labels.
import 'package:flutter_test/flutter_test.dart';
import 'package:lonora/l10n/l10n.dart';

const _fsi = '\u2068';
const _pdi = '\u2069';

Map<String, Object?> _grant({
  String scope = 'selected',
  List<String> symbols = const ['XAUUSD'],
  bool manual = false,
  bool full = false,
  String? until,
}) => {
  'account_id': 'acc-a',
  'symbol_scope': scope,
  'symbols': symbols,
  'actions': ['buy', 'sell'],
  'allow_manual_positions': manual,
  'valid_until': until,
  'full_delegation': full,
};

void main() {
  setUpAll(ensureDateFormatting);
  final now = DateTime(2026, 11, 27, 9);

  test('the pairs, until stopped, the owner\'s positions excluded', () {
    expect(
      readinessGrantLine(_grant(), 'en', now),
      '${_fsi}XAUUSD$_pdi${dotSeparator}until you stop it'
      '${dotSeparator}Your own positions excluded',
    );
    expect(
      readinessGrantLine(_grant(), 'ar', now),
      '${_fsi}XAUUSD$_pdi$dotSeparatorحتى توقفه$dotSeparatorلا يشمل مراكزك اليدوية',
    );
  });

  test('several pairs join with the language\'s comma, each isolated', () {
    final grant = _grant(symbols: ['XAUUSD', 'EURUSD']);
    expect(
      readinessGrantLine(grant, 'ar', now),
      startsWith('${_fsi}XAUUSD$_pdi، ${_fsi}EURUSD$_pdi$dotSeparator'),
    );
    expect(
      readinessGrantLine(grant, 'en', now),
      startsWith('${_fsi}XAUUSD$_pdi, ${_fsi}EURUSD$_pdi$dotSeparator'),
    );
  });

  test('every pair until a time, the owner\'s positions included', () {
    final until = DateTime(2026, 11, 27, 17, 30).toIso8601String();
    final grant = _grant(scope: 'account', manual: true, until: until);
    expect(
      readinessGrantLine(grant, 'en', now),
      'All pairs on this account${dotSeparator}until '
      '${readinessTime(until, 'en', now)}'
      '${dotSeparator}Your own positions included',
    );
    expect(
      readinessGrantLine(grant, 'ar', now),
      'كل أزواج هذا الحساب$dotSeparatorحتى ${readinessTime(until, 'ar', now)}'
      '$dotSeparatorيشمل مراكزك اليدوية',
    );
  });

  test('full delegation already includes the owner\'s positions', () {
    final grant = _grant(full: true, manual: true, symbols: const []);
    expect(
      readinessGrantLine(grant, 'en', now),
      'Full delegation${dotSeparator}until you stop it',
    );
    expect(
      readinessGrantLine(grant, 'ar', now),
      'تفويض كامل$dotSeparatorحتى توقفه',
    );
  });

  test('a grant with no pairs says only until when', () {
    expect(
      readinessGrantLine(_grant(symbols: const []), 'en', now),
      'until you stop it${dotSeparator}Your own positions excluded',
    );
  });
}
