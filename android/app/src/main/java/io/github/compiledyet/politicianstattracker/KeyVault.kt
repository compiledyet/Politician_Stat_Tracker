package io.github.compiledyet.politicianstattracker

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.io.IOException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Keeps the user's API keys encrypted. The key that encrypts them is made and held by Android's
 * Keystore and cannot leave the phone, so a copy of the app's files reveals nothing.
 *
 * Called from Python (class Vault in bridge.py), which handles any exception.
 */
class KeyVault(context: Context) {
    private val saved = context.getSharedPreferences("api_keys", Context.MODE_PRIVATE)

    fun read(entry: String): String? {
        val bytes = Base64.decode(saved.getString(entry, null) ?: return null, Base64.NO_WRAP)
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, bytes, 0, IV_SIZE))
        cipher.updateAAD(entry.toByteArray())
        return String(cipher.doFinal(bytes, IV_SIZE, bytes.size - IV_SIZE))
    }

    fun write(entry: String, key: String) {
        val cipher = Cipher.getInstance(CIPHER)
        cipher.init(Cipher.ENCRYPT_MODE, secret())
        cipher.updateAAD(entry.toByteArray())
        val bytes = cipher.iv + cipher.doFinal(key.toByteArray())
        val done = saved.edit().putString(entry, Base64.encodeToString(bytes, Base64.NO_WRAP)).commit()
        if (!done) throw IOException("The phone could not save the key.")
    }

    fun delete(entry: String) {
        if (!saved.edit().remove(entry).commit()) throw IOException("The phone could not remove it.")
    }

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance(STORE).apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE).apply {
            init(KeyGenParameterSpec.Builder(
                ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256).build())
        }.generateKey()
    }

    private companion object {
        const val STORE = "AndroidKeyStore"
        const val ALIAS = "api_keys"
        const val CIPHER = "AES/GCM/NoPadding"
        const val IV_SIZE = 12
    }
}
