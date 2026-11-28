package com.example.appgestin.model

import android.app.Activity
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import java.security.MessageDigest
import java.util.UUID

data class GoogleCredential(val idToken: String, val verifier: String)

suspend fun googleCredential(activity: Activity, clientId: String): GoogleCredential {
    val verifier = UUID.randomUUID().toString()
    val nonce = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.UTF_8))
        .joinToString("") { "%02x".format(it.toInt() and 0xff) }
    val option = GetSignInWithGoogleOption.Builder(clientId).setNonce(nonce).build()
    val request = GetCredentialRequest.Builder().addCredentialOption(option).build()
    val credential = CredentialManager.create(activity).getCredential(activity, request).credential
    require(credential is CustomCredential && credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL) {
        "No se recibió una credencial de Google válida."
    }
    return GoogleCredential(GoogleIdTokenCredential.createFrom(credential.data).idToken, verifier)
}
