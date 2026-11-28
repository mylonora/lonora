package ai.lonora.android

import android.app.PendingIntent
import android.content.ActivityNotFoundException
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentSender
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.annotation.RequiresApi
import androidx.core.content.pm.PackageInfoCompat
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.security.DigestInputStream
import java.security.MessageDigest
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Self-update of the build installed from lonora.io (channel `ai.lonora.android/updates`).
 *
 * Dart downloads the APK into the app's private storage and checks its SHA-256 against the
 * release manifest. Here, `inspectApk` reads the archive's package, version and signers (its
 * rotation lineage included), and whether its signing lineage continues the installed app's;
 * `install` streams it into a PackageInstaller session that, on Android 12+, asks for no
 * confirmation, hashing what it streams: only the bytes with the manifest's SHA-256 are
 * committed. The commit happens only while Lonora cannot be seen ([commitAway]); otherwise the
 * session is dropped and Dart tries again at the next background (`deferred`). Whenever Android
 * still needs the user (Android 11 and older, «Install unknown apps» off,
 * STATUS_PENDING_USER_ACTION) nothing is shown from here: the session is abandoned and Dart falls
 * back to the «Download» notice. Only regular files inside the app's own data directory are
 * read. The Google Play build (`--dart-define=LONORA_DISTRIBUTION=play`, see app/build.gradle.kts)
 * has neither the install permissions nor [UpdateStatusReceiver], and never installs.
 */
class UpdateInstaller(private val activity: MainActivity) : MethodChannel.MethodCallHandler {
    private val context: Context = activity.applicationContext
    private val playBuild = context.resources.getBoolean(R.bool.play_build)

    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "installState" -> result.success(
                mapOf(
                    "sdk" to Build.VERSION.SDK_INT,
                    "canRequestInstalls" to canRequestInstalls(),
                    "selfUpdateSupported" to (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && !playBuild),
                    "installerPackage" to activity.installerPackage(),
                ),
            )
            // Dart reads installState again when the app resumes.
            "openInstallSettings" -> {
                if (!playBuild) {
                    try {
                        activity.startActivity(
                            Intent(
                                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                Uri.parse("package:${context.packageName}"),
                            ),
                        )
                    } catch (_: ActivityNotFoundException) {
                    }
                }
                result.success(null)
            }
            "inspectApk" -> {
                val file = privateFile(call.argument<String>("path"))
                if (file == null) {
                    result.error("invalid_apk", "Not a file in Lonora's private storage.", null)
                    return
                }
                worker.execute {
                    val info = try {
                        inspect(file)
                    } catch (_: Exception) {
                        null
                    }
                    main.post {
                        if (info != null) result.success(info) else result.error("invalid_apk", "Unreadable APK.", null)
                    }
                }
            }
            "install" -> install(call.argument<String>("path"), call.argument<String>("sha256"), result)
            else -> result.notImplemented()
        }
    }

    /** False in the Play build, where asking would throw (the permission is not declared). */
    private fun canRequestInstalls(): Boolean =
        !playBuild &&
            try {
                context.packageManager.canRequestPackageInstalls()
            } catch (_: SecurityException) {
                false
            }

    /** [path] as a regular file inside the app's own data directory (files, cache…), else null. */
    private fun privateFile(path: String?): File? {
        if (path.isNullOrEmpty()) return null
        return try {
            val root = context.dataDir.canonicalFile
            File(path).canonicalFile.takeIf { it.isFile && it.path.startsWith(root.path + File.separator) }
        } catch (_: Exception) {
            null
        }
    }

    private fun install(path: String?, sha256: String?, result: MethodChannel.Result) {
        val file = privateFile(path)
        if (file == null) {
            result.success(outcome(PackageInstaller.STATUS_FAILURE_INVALID, "Not a file in Lonora's private storage."))
            return
        }
        val expected = sha256?.lowercase()
        if (expected == null || !expected.matches(Regex("[0-9a-f]{64}"))) {
            result.success(outcome(PackageInstaller.STATUS_FAILURE_INVALID, "No SHA-256 to check the file against."))
            return
        }
        if (playBuild) {
            result.success(outcome(PackageInstaller.STATUS_FAILURE_BLOCKED, "This build is updated by Google Play."))
            return
        }
        // Android always asks the user here, so nothing is staged.
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S || !canRequestInstalls()) {
            result.success(outcome(PackageInstaller.STATUS_PENDING_USER_ACTION, "Android asks the user to install."))
            return
        }
        if (!busy.compareAndSet(false, true)) {
            result.success(outcome(PackageInstaller.STATUS_FAILURE, "An update is already being installed."))
            return
        }
        worker.execute { commit(file, expected, result) }
    }

    /**
     * On [worker]: streams [file] into a new session, then [commitAway] on the main thread. The
     * outcome arrives in [UpdateStatusReceiver], or here when staging fails.
     */
    @RequiresApi(Build.VERSION_CODES.S)
    private fun commit(file: File, sha256: String, result: MethodChannel.Result) {
        val installer = context.packageManager.packageInstaller
        // Sessions an earlier process left behind (half-written, or waiting for the user) go first.
        for (stale in installer.mySessions) abandon(installer, stale.sessionId)
        val id = try {
            installer.createSession(
                PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
                    setAppPackageName(context.packageName)
                    setSize(file.length())
                    setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
                },
            )
        } catch (e: Exception) {
            busy.set(false)
            main.post { result.success(outcome(PackageInstaller.STATUS_FAILURE, e.toString())) }
            return
        }
        synchronized(waiters) { waiters[id] = result }
        try {
            val digest = MessageDigest.getInstance("SHA-256")
            installer.openSession(id).use { session ->
                DigestInputStream(file.inputStream(), digest).use { input ->
                    session.openWrite("base.apk", 0, file.length()).use { output ->
                        input.copyTo(output, 1 shl 16)
                        session.fsync(output)
                    }
                }
            }
            // What was streamed is what Dart verified, whatever lies at the path by now.
            if (hex(digest.digest()) != sha256) {
                abandon(installer, id)
                finish(id, outcome(PackageInstaller.STATUS_FAILURE_INVALID, "The file is not the verified update (SHA-256)."))
                return
            }
        } catch (e: Exception) {
            abandon(installer, id)
            finish(id, outcome(PackageInstaller.STATUS_FAILURE, e.toString()))
            return
        }
        main.post { commitAway(installer, id) }
    }

    /**
     * On the main thread, where MainActivity's onStart runs, so Lonora cannot come back in
     * between: Dart asked in the background, but streaming takes seconds, so the session is
     * committed only if no MainActivity is started; otherwise it is dropped (`deferred`). After
     * the commit nothing stops Android from replacing the app. On Android 14+, once Lonora is its
     * installer of record (after its first automatic update), Android itself also waits until
     * Lonora is not in the foreground (no foreground service, so no voice call of Lonora's) and
     * no call is ongoing on the phone; [started] drops a session still waiting when Lonora comes
     * back.
     */
    @RequiresApi(Build.VERSION_CODES.S)
    private fun commitAway(installer: PackageInstaller, id: Int) {
        if (visible > 0) {
            abandon(installer, id)
            finish(id, deferred("Lonora came back to the front."))
            return
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE &&
                activity.installerPackage() == context.packageName
            ) {
                commitWithConstraints(installer, id)
            } else {
                installer.openSession(id).use { it.commit(statusSender(id)) }
            }
        } catch (e: Exception) {
            abandon(installer, id)
            finish(id, outcome(PackageInstaller.STATUS_FAILURE, e.toString()))
        }
    }

    /**
     * Not setAppNotInteractingRequired: Android counts any network traffic of Lonora's in the
     * last 10 minutes as interacting (AppStateHelper), which the download itself rules out.
     * Android checks only the installer of record's constraints (else SecurityException).
     */
    @RequiresApi(Build.VERSION_CODES.UPSIDE_DOWN_CAKE)
    private fun commitWithConstraints(installer: PackageInstaller, id: Int) {
        val constraints = PackageInstaller.InstallConstraints.Builder()
            .setAppNotForegroundRequired()
            .setNotInCallRequired()
            .build()
        synchronized(waiters) { waiting = id }
        installer.commitSessionAfterInstallConstraintsAreMet(id, statusSender(id), constraints, CONSTRAINTS_TIMEOUT_MS)
    }

    // Mutable: PackageInstaller fills in the status extras. Explicit, so allowed on Android 14+.
    @RequiresApi(Build.VERSION_CODES.S)
    private fun statusSender(id: Int): IntentSender =
        PendingIntent.getBroadcast(
            context,
            id,
            Intent(context, UpdateStatusReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE,
        ).intentSender

    private fun inspect(file: File): Map<String, Any?>? {
        val pm = context.packageManager
        @Suppress("DEPRECATION")
        val archive = pm.getPackageArchiveInfo(file.path, signingFlags) ?: return null
        @Suppress("DEPRECATION")
        val installed = pm.getPackageInfo(context.packageName, signingFlags)
        val signers = signers(archive)
        if (signers.isEmpty()) return null
        return mapOf(
            "package" to archive.packageName,
            "versionCode" to PackageInfoCompat.getLongVersionCode(archive),
            "certSha256" to signers.map { hex(MessageDigest.getInstance("SHA-256").digest(it.toByteArray())) },
            "sameSigner" to sameSigner(archive, installed),
        )
    }

    /**
     * The certificates the package is signed with, and after a key rotation its past ones too (the
     * manifest's `signer_sha256` is the one apksigner names first, the original key).
     */
    private fun signers(info: PackageInfo): List<Signature> {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) {
            @Suppress("DEPRECATION")
            return info.signatures?.toList().orEmpty()
        }
        val signing = info.signingInfo ?: return emptyList()
        return if (signing.hasMultipleSigners()) {
            signing.apkContentsSigners?.toList().orEmpty()
        } else {
            signing.signingCertificateHistory?.toList().orEmpty()
        }
    }

    /**
     * Whether the archive is signed as an update of this app may be: by the same certificates or,
     * on API 28+ with a rotated key, with a signing lineage that includes the installed app's
     * current certificate. The reverse (an archive signed only with an older certificate of the
     * installed app's lineage, which hasSigningCertificate would accept) is refused.
     */
    private fun sameSigner(archive: PackageInfo, installed: PackageInfo): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.P) {
            @Suppress("DEPRECATION")
            val signers = archive.signatures?.toSet().orEmpty()
            @Suppress("DEPRECATION")
            return signers.isNotEmpty() && signers == installed.signatures?.toSet()
        }
        val ours = installed.signingInfo ?: return false
        val theirs = archive.signingInfo ?: return false
        if (ours.hasMultipleSigners() || theirs.hasMultipleSigners()) {
            // Several signers cannot rotate: the sets must be equal.
            return ours.hasMultipleSigners() && theirs.hasMultipleSigners() &&
                ours.apkContentsSigners.toSet() == theirs.apkContentsSigners.toSet()
        }
        val current = ours.signingCertificateHistory?.lastOrNull() ?: return false
        return theirs.signingCertificateHistory?.contains(current) == true
    }

    companion object {
        @Suppress("DEPRECATION")
        private val signingFlags =
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) PackageManager.GET_SIGNING_CERTIFICATES else PackageManager.GET_SIGNATURES

        private val worker = Executors.newSingleThreadExecutor()
        private val main = Handler(Looper.getMainLooper())
        private val busy = AtomicBoolean(false)

        /** Android 14+: how long Android may wait for its install constraints (a phone call). */
        private const val CONSTRAINTS_TIMEOUT_MS = 15 * 60 * 1000L

        /** The pending `install` call of each committed session (at most one). */
        private val waiters = HashMap<Int, MethodChannel.Result>()

        /** The session Android 14+ commits once its install constraints are met; guarded by [waiters]. */
        private var waiting: Int? = null

        /** Started MainActivity instances (main thread only): Lonora can be seen. */
        private var visible = 0

        /** MainActivity.onStart: a session still waiting for its constraints is dropped. */
        fun started(context: Context) {
            visible++
            val id = synchronized(waiters) { waiting } ?: return
            abandon(context.packageManager.packageInstaller, id)
            finish(id, deferred("Lonora came back to the front."))
        }

        /** MainActivity.onStop. */
        fun stopped() {
            visible--
        }

        /** Answers session [id]'s `install` call once; a null [outcome] (success) answers nothing. */
        fun finish(id: Int, outcome: Map<String, Any?>?) {
            val result = synchronized(waiters) {
                if (waiting == id) waiting = null
                waiters.remove(id)
            } ?: return
            busy.set(false)
            if (outcome != null) main.post { result.success(outcome) }
        }

        /**
         * The `install` reply for a PackageInstaller status; `code` is that status. Null for
         * STATUS_SUCCESS: the process is being replaced by the new version.
         */
        fun outcome(status: Int, message: String?): Map<String, Any?>? {
            val name = when (status) {
                PackageInstaller.STATUS_SUCCESS -> return null
                PackageInstaller.STATUS_PENDING_USER_ACTION -> "pending_user_action"
                PackageInstaller.STATUS_FAILURE_ABORTED -> "aborted"
                // Android 14+: the constraints were not met in time. Dart tries again later.
                PackageInstaller.STATUS_FAILURE_TIMEOUT -> "deferred"
                // FAILURE, BLOCKED, INVALID, CONFLICT, STORAGE, INCOMPATIBLE, TIMEOUT, any newer.
                else -> "failure"
            }
            return mapOf("status" to name, "code" to status, "message" to message)
        }

        /** Lonora dropped the session before its commit: Dart tries again at the next background. */
        fun deferred(message: String): Map<String, Any?> =
            mapOf("status" to "deferred", "code" to PackageInstaller.STATUS_FAILURE_ABORTED, "message" to message)

        fun abandon(installer: PackageInstaller, id: Int) {
            try {
                installer.abandonSession(id)
            } catch (_: Exception) {
                // Already finished, or gone.
            }
        }

        private fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }
    }
}

/** PackageInstaller's verdict on a session [UpdateInstaller] committed. Not exported. */
class UpdateStatusReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1)
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        // The confirmation (EXTRA_INTENT) is never launched: Dart shows «Download» instead. A
        // session whose constraints were not met in time is sealed but never committed.
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION || status == PackageInstaller.STATUS_FAILURE_TIMEOUT) {
            UpdateInstaller.abandon(context.packageManager.packageInstaller, id)
        }
        UpdateInstaller.finish(id, UpdateInstaller.outcome(status, intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)))
    }
}
