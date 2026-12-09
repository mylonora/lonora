/// The owner text of an API error code, with the Expo app's lookup order.
library;

import 'core/agent_permission_errors.dart';
import 'core/financial_boundary.dart';
import 'core/chatgpt_plan.dart';
import 'core/owner_profile.dart';
import 'core/text.dart';

/// The text for an `ApiError.code` (apps/mobile/lib/session.tsx:192-209 `errorText`):
/// `agentPermissionError` → `financialBoundaryError` → `chatgptError` → `ownerProfileError` → the app label with the same key → Android's own
/// [serverErrorTexts] → [fallback] → the `request_failed` label. A null [code] means no HTTP
/// answer arrived: the `network` label. [label] and [hasLabel] read the app catalog in
/// [locale].
///
/// A request the session itself cancelled is never shown; callers skip it before asking.
String errorTextFor(
  String? code,
  String locale, {
  required String Function(String key) label,
  required bool Function(String key) hasLabel,
  String? fallback,
}) {
  if (code == null) return label('network');
  return agentPermissionError(code, locale) ??
      financialBoundaryError(code, locale) ??
      chatgptError(code, locale) ??
      ownerProfileError(code, locale) ??
      (hasLabel(code)
          ? label(code)
          : _serverText(code, locale) ?? fallback ?? label('request_failed'));
}

/// [serverErrorTexts]' words for [code] in [locale]'s language (an added language translates
/// the English in its file's `core` part).
String? _serverText(String code, String locale) {
  final text = serverErrorTexts[code];
  return text == null ? null : coreIn(locale, text[1], text[0]);
}

/// Android-only owner texts, as `[ar, en]`, for codes the server can answer this app with and
/// Lonora's catalogs have no words for, where «try again» would be the wrong advice. Each says
/// what the server's check means (where it is raised is noted).
const Map<String, List<String>> serverErrorTexts = {
  // Protocol 2: a person's request refused while the installation is on a billing hold
  // (apps/api routes/threads.py answer, messages.py send).
  'billing_hold': [
    'لونورا متوقّف الآن لنفاد الرصيد أو انتهاء الاشتراك. اشحن الرصيد أو جدّد الاشتراك ثم أعد المحاولة.',
    'Lonora is paused: your balance is used up or your subscription has ended. Top up or renew, then try again.',
  ],
  // The card was answered already, on this device or another (runs/pause.py).
  'card_already_answered': [
    'أُجيب عن هذه البطاقة من قبل.',
    'This card was already answered.',
  ],
  // Caddy refuses every write while the server updates (infra/compose/Caddyfile.prod:15-28:
  // 503 {"error":"maintenance"}, read as this code by ApiError.fromResponse).
  'maintenance': [
    'يجري تحديث Lonora. حاول مجددًا بعد دقائق.',
    'Lonora is being updated. Try again in a few minutes.',
  ],
  // POST /runs/{id}/resume on the work of a paused task (apps/api routes/runs.py).
  'task_resume_required': [
    'هذا العمل جزء من مهمة متوقفة مؤقتًا. استأنف المهمة أولًا.',
    'This work is part of a paused task. Resume the task first.',
  ],
  // The workspace is not seen or not reachable now (routes/workspace_running.py,
  // packages/workspace client.py).
  'workspace_unavailable': [
    'مساحة العمل غير متاحة الآن. حاول مجددًا بعد قليل.',
    'The workspace is not available right now. Try again in a moment.',
  ],
  // Saving text into a file that is not text (routes/artifacts.py).
  'artifact_not_text': [
    'هذا الملف ليس نصًا، فلا يمكن تعديله هنا.',
    'This file is not text, so it cannot be edited here.',
  ],
  // The name and every numbered form of it are taken (packages/db agent_creation.py).
  'agent_name_unavailable': [
    'هذا الاسم مستخدم بالفعل. اختر اسمًا آخر.',
    'This name is already taken. Choose another name.',
  ],
  // Pause asked of a failed task that is not waiting to retry (packages/db tasks.py).
  'task_cannot_pause': [
    'لا يمكن إيقاف هذه المهمة مؤقتًا في حالتها الحالية.',
    'This task cannot be paused in its current state.',
  ],
  // The task already completed, failed or was cancelled (packages/db tasks.py).
  'task_terminal': [
    'انتهت هذه المهمة بالفعل، فلا يمكن تغييرها.',
    'This task has already ended, so it cannot be changed.',
  ],
  // Only a failed plain reply that started nothing else is retried (packages/db
  // run_retry.py). The app's Retry already asks only for those (conversation_timeline.dart
  // retryableFailure), so this answer mostly means the reply touched the executor, started other
  // work or belongs to a task: it may have moved money, and asking again could repeat it.
  'run_not_retryable': [
    'لا يمكن إعادة محاولة هذا الرد: ربما بدأ عملًا آخر، مثل صفقة. راجع المحادثة وصفقاتك قبل أن تطلبه مجددًا.',
    'This reply cannot be retried: it may already have started other work, such as a trade. '
        'Check the conversation and your trades before asking again.',
  ],
  // Only work waiting for input or takeover, or failed, resumes (packages/session
  // continuation.py).
  'run_cannot_resume': [
    'لا يمكن استئناف هذا العمل في حالته الحالية.',
    'This work cannot be resumed in its current state.',
  ],
  // Another call of this owner is still open on the server (packages/voice sessions.py).
  'voice_call_already_active': [
    'ما زالت مكالمة أخرى جارية على حسابك. أنهِها أو انتظر قليلًا، ثم حاول مجددًا.',
    'Another call is still active on your account. End it or wait a little, then try again.',
  ],
  // Protocol 2 voice (lonora_agent/voice/speech.py, calls.py).
  'voice_not_configured': [
    'المكالمات الصوتية غير مفعّلة على هذا الخادم.',
    'Voice calls are not set up on this server.',
  ],
  'voice_transcription_failed': [
    'تعذّر تحويل الكلام إلى نص. حاول مرة أخرى.',
    'Your speech could not be turned into text. Try again.',
  ],
  'voice_note_empty': [
    'لم يُسمع كلام في التسجيل، فلم يُرسل.',
    'No speech was heard in the recording, so it was not sent.',
  ],
  'call_answered_elsewhere': [
    'رُدّ على هذه المكالمة من جهاز آخر.',
    'This call was answered on another device.',
  ],
  'call_not_ringing': [
    'لم تعد هذه المكالمة ترنّ.',
    'This call is no longer ringing.',
  ],
  // Integration and MCP server refusals, first owner-actions.ts `errors` (trusted_sources.py,
  // secret_cards.py, secret_store.py, integrations.py, tools/mcp.py).
  'trusted_source_write_blocked': [
    'يقدّم هذا الخادم أدوات يبدو أنها تتداول أو تحرّك المال، فلا تعمل إلا أدواته التي تقرأ.',
    'This server offers tools that look like they trade or move money, so only its reading tools can run.',
  ],
  'secret_value_too_short': [
    'تحتاج كل قيمة إلى 3 أحرف على الأقل. لم يُحفظ شيء.',
    'Each value needs at least 3 characters. Nothing was saved.',
  ],
  'mcp_url_invalid': [
    'أدخل عنوان الخادم الذي يبدأ بـ https://، دون اسم مستخدم أو كلمة مرور فيه.',
    "Enter the server's https:// address, without a user name or password in it.",
  ],
  'integration_source_invalid': [
    'أدخل عنوان التقويم الذي يبدأ بـ https://، دون اسم مستخدم أو كلمة مرور فيه.',
    "Enter the calendar's https:// address, without a user name or password in it.",
  ],
  'mcp_owner_trust_disabled': [
    'مشغّل هذا الخادم يسمح فقط بأدوات MCP المعلنة.',
    "This server's operator allows only declared MCP tools.",
  ],
  'mcp_tools_changed': [
    'تغيّرت أدوات الخادم منذ نظرت إليها. راجعها من جديد.',
    "The server's tools changed since you looked. Review them again.",
  ],
  'mcp_nothing_to_trust': [
    'لا يقدّم هذا الخادم أي أداة يمكن الوثوق بها.',
    'This server offers no tool that can be trusted.',
  ],
  'news_feed_url_invalid': [
    'أدخل عنوان موجز عامًا يبدأ بـ https://.',
    'Enter a public https:// feed address.',
  ],
};
