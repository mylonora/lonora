import 'l10n.dart';

final Expando<bool> _registered = Expando('message-strings');

/// Android-only labels of message bodies: code blocks, images and voice notes.
/// The renderer calls it on first build with `context.l10n`; the lead may call
/// `registerMessageStrings(L10n.instance)` at startup instead.
void registerMessageStrings(L10n l10n) {
  if (_registered[l10n] == true) return;
  _registered[l10n] = true;
  l10n.register(messageStrings);
}

const Map<String, List<String>> messageStrings = {
  // Web's code block header: the language, else «code»; its copy button (Q36).
  'rich_code': ['كود', 'Code'],
  'rich_copyCode': ['نسخ الكود', 'Copy code'],
  // A remote Markdown image never loads by itself (chat-ui `inlineMarkdownImageSrc`).
  'rich_openImage': ['فتح الصورة', 'Open image'],
  // Voice note playback.
  'rich_play': ['تشغيل', 'Play'],
  'rich_transcribing': ['جارٍ تحويل الصوت إلى نص…', 'Transcribing…'],
  'rich_transcriptFailed': ['تعذّر تحويل الصوت إلى نص', 'Could not transcribe'],
  'rich_voiceFailed': [
    'تعذّر تشغيل الرسالة الصوتية',
    'Could not play the voice message',
  ],
};
