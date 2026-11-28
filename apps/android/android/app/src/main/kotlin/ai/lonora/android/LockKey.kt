package ai.lonora.android

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

/**
 * The app lock's fingerprint key (lib/features/lock/app_lock.dart, LockBiometrics).
 *
 * An AndroidKeyStore AES key that needs the owner's biometric for each use and that Android
 * invalidates for good once a biometric is enrolled on the phone (or all are removed, or the
 * screen lock goes). It encrypts nothing: before a fingerprint may open Lonora, the lock checks
 * that the key still initialises a cipher. Only strong (Class 3) biometrics bind to it, so a weak
 * face unlock added later does not invalidate it.
 */
internal object LockKey {
    private const val ALIAS = "ai.lonora.android.lock.biometric"
    private const val CIPHER = "AES/CBC/PKCS7Padding"

    /** Makes the key, replacing the last one; nothing is made where the phone cannot. */
    fun create() {
        try {
            val generator =
                KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
            generator.init(
                KeyGenParameterSpec.Builder(
                    ALIAS,
                    KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
                )
                    .setBlockModes(KeyProperties.BLOCK_MODE_CBC)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_PKCS7)
                    .setUserAuthenticationRequired(true)
                    .setInvalidatedByBiometricEnrollment(true)
                    .build(),
            )
            generator.generateKey()
        } catch (_: Exception) {
        }
    }

    /** False once invalidated; true while valid; null without a key or when it cannot be told. */
    fun valid(): Boolean? =
        try {
            val key = keyStore().getKey(ALIAS, null) as SecretKey?
            if (key == null) {
                null
            } else {
                Cipher.getInstance(CIPHER).init(Cipher.ENCRYPT_MODE, key)
                true
            }
        } catch (_: KeyPermanentlyInvalidatedException) {
            false
        } catch (_: Exception) {
            null
        }

    fun delete() {
        try {
            keyStore().deleteEntry(ALIAS)
        } catch (_: Exception) {
        }
    }

    private fun keyStore(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
}
