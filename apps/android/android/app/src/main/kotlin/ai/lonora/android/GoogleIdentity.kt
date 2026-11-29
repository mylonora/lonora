package ai.lonora.android

import android.app.Activity
import android.os.CancellationSignal
import androidx.core.content.ContextCompat
import androidx.credentials.CredentialManager
import androidx.credentials.CredentialManagerCallback
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.GetCredentialResponse
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel

/**
 * Sign-in with Google (VISION Amendment 8): an ID token for Lonora Cloud's web client id with the
 * nonce the app chose, from Android's Credential Manager. Nothing is stored here; the token goes
 * back to Dart, which sends it to the owner's installation to check.
 */
class GoogleIdentity(private val activity: Activity) : MethodChannel.MethodCallHandler {
    override fun onMethodCall(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "available" -> result.success(
                GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(activity) ==
                    ConnectionResult.SUCCESS,
            )
            "idToken" -> idToken(call, result)
            else -> result.notImplemented()
        }
    }

    private fun idToken(call: MethodCall, result: MethodChannel.Result) {
        val clientId = call.argument<String>("clientId")
        val nonce = call.argument<String>("nonce")
        if (clientId.isNullOrEmpty() || nonce.isNullOrEmpty()) {
            result.error("bad_request", null, null)
            return
        }
        val request = GetCredentialRequest.Builder()
            .addCredentialOption(GetSignInWithGoogleOption.Builder(clientId).setNonce(nonce).build())
            .build()
        CredentialManager.create(activity).getCredentialAsync(
            activity,
            request,
            CancellationSignal(),
            ContextCompat.getMainExecutor(activity),
            object : CredentialManagerCallback<GetCredentialResponse, GetCredentialException> {
                override fun onResult(response: GetCredentialResponse) {
                    val credential = response.credential
                    if (credential is CustomCredential &&
                        credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
                    ) {
                        result.success(GoogleIdTokenCredential.createFrom(credential.data).idToken)
                    } else {
                        result.error("unexpected_credential", null, null)
                    }
                }

                override fun onError(e: GetCredentialException) {
                    if (e is GetCredentialCancellationException) {
                        result.success(null)
                    } else {
                        result.error("google_sign_in_failed", e.type, null)
                    }
                }
            },
        )
    }
}
