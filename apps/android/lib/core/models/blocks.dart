import '../json.dart';

/// One block of a protocol 2 message (docs/transformation/11 §3, §11.3). The server
/// validates what it writes; the app reads leniently and renders an unknown kind as nothing.
sealed class MessageBlock {
  const MessageBlock(this.raw);

  /// The block as the server sent it: small rows read their fields from it.
  final Json raw;

  String get kind => asStr(raw['kind']);

  static MessageBlock fromJson(Json j) => switch (asString(j['kind'])) {
    'text' => TextBlock(j),
    'card' => CardBlock(j),
    'ask' => AskBlock(j),
    'image' || 'file' => FileBlock(j),
    'chart' => ChartBlock(j),
    'trade_receipt' => TradeReceiptBlock(j),
    'page' => PageBlock(j),
    'app' => AppBlock(j),
    'billing_notice' => BillingNoticeBlock(j),
    'call_request' => CallRequestBlock(j),
    'meta' => MetaBlock(j),
    'choice' ||
    'voice_call' ||
    'subagent' ||
    'computer' ||
    'routine_event' ||
    'agent_message_sent' ||
    'agent_message_received' ||
    'handoff' ||
    'channel_message' => RowBlock(j),
    'app_connect' ||
    'mcp_approval' ||
    'tool_question' ||
    'skill_draft' ||
    'feedback_receipt' => GenericCardBlock(j),
    'steps' => StepsBlock(j),
    'delivery' || 'progress' => HiddenBlock(j),
    _ => UnknownBlock(j),
  };

  static List<MessageBlock> listFromJson(Object? value) =>
      asJsonList(value).map(fromJson).toList(growable: false);
}

final class TextBlock extends MessageBlock {
  const TextBlock(super.raw);
  String get text => asStr(raw['text']);
}

final class CardBlock extends MessageBlock {
  const CardBlock(super.raw);
  List<({String k, String v})> get lines => [
    for (final line in asJsonList(raw['lines']))
      (k: asStr(line['k']), v: asStr(line['v'])),
  ];
}

enum AskType { question, approval, tradeApproval, secret, settle }

/// A question, an approval card, a secret request or a settle card. The server's text only;
/// the agent's own words appear in [detail].
final class AskBlock extends MessageBlock {
  const AskBlock(super.raw);

  String get text => asStr(raw['text']);
  String? get detail => asString(raw['detail']);
  bool get detailIsCode => raw['detail_format'] == 'code';
  List<({String id, String label})> get actions => [
    for (final a in asJsonList(raw['actions']))
      (id: asStr(a['id']), label: asStr(a['label'])),
  ];
  String? get approvalEffectId => asString(raw['approval_effect_id']);
  Json? get tradeOrder =>
      raw['trade_order'] is Map ? asJson(raw['trade_order']) : null;
  Json? get settleOperation =>
      raw['settle_operation'] is Map ? asJson(raw['settle_operation']) : null;
  String? get input => asString(raw['input']);
  String? get answer => asString(raw['answer']);
  bool get answered => raw['status'] == 'answered';
  bool get expired => raw['expired'] == true;
  bool get dismissed => raw['dismissed'] == true;

  AskType get type => settleOperation != null
      ? AskType.settle
      : tradeOrder != null
      ? AskType.tradeApproval
      : approvalEffectId != null
      ? AskType.approval
      : input == 'secret'
      ? AskType.secret
      : AskType.question;

  bool get pending => !answered && !expired && !dismissed;
}

/// An image or a file: an artifact the app fetches by id.
final class FileBlock extends MessageBlock {
  const FileBlock(super.raw);
  bool get isImage => kind == 'image';
  String get artifactId => asStr(raw['artifact_id']);
  String get name => asStr(raw['name']);
  String get mimeType => asStr(raw['mime_type']);
}

final class ChartBlock extends MessageBlock {
  const ChartBlock(super.raw);
  String get name => asStr(raw['name']);
}

final class TradeReceiptBlock extends MessageBlock {
  const TradeReceiptBlock(super.raw);
}

final class PageBlock extends MessageBlock {
  const PageBlock(super.raw);
  String get pageId => asStr(raw['page_id']);
  int get version => asInt(raw['version']) ?? 1;
  String get title => asStr(raw['title']);
}

/// An MCP server's view of one tool call: its HTML is a hidden artifact; the view receives the
/// call's arguments and result.
final class AppBlock extends MessageBlock {
  const AppBlock(super.raw);
  String get artifactId => asStr(raw['artifact_id']);
  String get server => asStr(raw['server']);
  String get tool => asStr(raw['tool']);
  Json get toolArguments => asJson(raw['tool_arguments']);
  Json get toolResult => asJson(raw['tool_result']);
  List<String> get connectDomains =>
      asStringList(asJson(raw['csp'])['connect_domains']);
  List<String> get resourceDomains =>
      asStringList(asJson(raw['csp'])['resource_domains']);

  /// False when the server asks for no border around its view.
  bool get prefersBorder => raw['prefers_border'] != false;
}

final class BillingNoticeBlock extends MessageBlock {
  const BillingNoticeBlock(super.raw);

  /// `balance` or `subscription`.
  String get reason => asStr(raw['reason']);

  /// `message`, `run` or `approval`.
  String get stopped => asStr(raw['stopped']);
}

final class CallRequestBlock extends MessageBlock {
  const CallRequestBlock(super.raw);
  String get callId => asStr(raw['call_id']);
  String get status => asStr(raw['status']);
}

final class MetaBlock extends MessageBlock {
  const MetaBlock(super.raw);
  String get text => asStr(raw['text']);
}

/// A small row: a helper, a handoff, a message between agents, a routine or computer note.
final class RowBlock extends MessageBlock {
  const RowBlock(super.raw);
  String get text => asStr(raw['text']);
}

/// A card the app shows by its text alone (app connect, MCP approval, tool question, …).
final class GenericCardBlock extends MessageBlock {
  const GenericCardBlock(super.raw);
}

/// Never rendered in the body (`delivery`, `progress`).
final class HiddenBlock extends MessageBlock {
  const HiddenBlock(super.raw);
}

/// The tools a finished reply's run called, drawn folded above the reply, not in its body.
final class StepsBlock extends MessageBlock {
  const StepsBlock(super.raw);

  /// Each call in order: its tool's name and `ok` or `failed`.
  List<({String name, String status, String? note})> get steps => [
    for (final s in asJsonList(raw['steps']))
      (
        name: asStr(s['name']),
        status: asStr(s['status'], 'ok'),
        note: asString(s['note']),
      ),
  ];
  int get durationMs => asInt(raw['duration_ms']) ?? 0;
  bool get routine => raw['origin'] == 'routine';
  String? get routineTitle => asString(raw['routine_title']);
}

/// A kind this build does not know: renders nothing.
final class UnknownBlock extends MessageBlock {
  const UnknownBlock(super.raw);
}

const _textKinds = {
  'text',
  'ask',
  'choice',
  'handoff',
  'agent_message_sent',
  'agent_message_received',
};

/// The words of [blocks] for previews and search, by the server's `blocks_plain_text` rules
/// (a billing notice is left to the screens, which word it in the app's language).
String blocksPlainText(List<MessageBlock> blocks) {
  final lines = <String>[];
  for (final block in blocks) {
    final raw = block.raw;
    final kind = block.kind;
    if (_textKinds.contains(kind)) {
      lines.add(asStr(raw['text']));
      if (kind == 'ask') lines.add(asStr(raw['detail']));
    } else if (block is CardBlock) {
      lines.add([for (final l in block.lines) '${l.k}: ${l.v}'].join('\n'));
    } else if (kind == 'image' || kind == 'file' || kind == 'chart') {
      lines.add(asStr(raw['name']));
    } else if (block is PageBlock) {
      lines.add(block.title);
    } else if (block is AppBlock) {
      lines.add(block.server);
    }
  }
  return lines.where((line) => line.isNotEmpty).join('\n\n');
}
