package ai.lonora.android

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat

/**
 * A page on the home screen (page_app_shortcut.dart): a pinned shortcut that opens
 * `lonora://pages/<pageId>?app=<appId>` in Lonora. Android lets an app disable a pinned
 * shortcut but never unpin it, so removing the page app disables it.
 */
object PageShortcuts {
    private const val LABEL_SHORT = 25
    private const val LABEL_LONG = 100

    fun pin(context: Context, id: String?, label: String?, uri: String?): Boolean {
        if (id.isNullOrBlank() || label.isNullOrBlank() || uri == null) return false
        if (!uri.startsWith("lonora://pages/")) return false
        if (!ShortcutManagerCompat.isRequestPinShortcutSupported(context)) return false
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(uri), context, MainActivity::class.java)
        val shortcut = ShortcutInfoCompat.Builder(context, "page-$id")
            .setShortLabel(label.take(LABEL_SHORT))
            .setLongLabel(label.take(LABEL_LONG))
            .setIcon(IconCompat.createWithResource(context, R.mipmap.ic_launcher))
            .setIntent(intent)
            .build()
        return ShortcutManagerCompat.requestPinShortcut(context, shortcut, null)
    }

    fun disable(context: Context, id: String?) {
        if (id.isNullOrBlank()) return
        ShortcutManagerCompat.disableShortcuts(context, listOf("page-$id"), null)
    }
}
