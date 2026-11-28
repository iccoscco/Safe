package com.example.appgestin.model

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyStore
import java.util.UUID
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import org.json.JSONObject

data class Session(
    val server: String,
    val token: String,
    val participantCode: String? = null,
    val appAccountId: String? = null,
)

class SecureSession(context: Context) {
    private val preferences = context.getSharedPreferences("gsti_session", Context.MODE_PRIVATE)
    private val profilePreferences = context.getSharedPreferences("safe_local_profile", Context.MODE_PRIVATE)
    private val alias = "gsti_device_session_v1"

    fun save(session: Session) {
        if (session.appAccountId != null) {
            val personal = JSONObject().put("server", session.server).put("token", session.token)
                .put("account_id", session.appAccountId)
            preferences.edit().putString("personal_session", encrypt(personal.toString()))
                .remove("account_session").apply()
            return
        }
        preferences.edit()
            .putString("server", session.server)
            .putString("participant_code", session.participantCode)
            .putString("token", encrypt(session.token))
            .putBoolean("account_session", true)
            .remove("personal_session")
            .apply()
    }

    fun load(): Session? {
        val server = preferences.getString("server", null) ?: return null
        val code = preferences.getString("participant_code", null) ?: return null
        val token = preferences.getString("token", null) ?: return null
        return Session(server, decrypt(token), code)
    }

    fun activeAccountSession(server: String): Session? {
        val personal = preferences.getString("personal_session", null)
        if (personal != null) {
            val json = JSONObject(decrypt(personal))
            return Session(json.getString("server"), json.getString("token"),
                appAccountId = json.getString("account_id")).takeIf { it.server == server }
        }
        return if (preferences.getBoolean("account_session", false)) load()?.takeIf { it.server == server } else null
    }

    fun participantCode(server: String): String? =
        preferences.getString("participant_code", null).takeIf { preferences.getString("server", null) == server }

    fun installationId(): String = preferences.getString("installation_id", null) ?: UUID.randomUUID().toString().also {
        preferences.edit().putString("installation_id", it).apply()
    }

    fun signOut(session: Session) {
        val edit = preferences.edit()
        if (session.appAccountId != null) edit.remove("personal_session")
        else edit.remove("token").remove("account_session")
        edit.apply()
    }

    fun hasPendingStudyData(): Boolean = preferences.contains("pending_payload") ||
        preferences.contains("pending_sensor_payload")

    fun studyOption(session: Session, option: String): Boolean =
        preferences.getBoolean(studyKey(session, option), false)

    fun setStudyOption(session: Session, option: String, enabled: Boolean) {
        preferences.edit().putBoolean(studyKey(session, option), enabled).apply()
    }

    fun remindedPrompts(session: Session): Set<String> =
        preferences.getStringSet(studyKey(session, "ema_notified"), emptySet()).orEmpty()

    fun setRemindedPrompts(session: Session, prompts: Set<String>) {
        preferences.edit().putStringSet(studyKey(session, "ema_notified"), prompts).apply()
    }

    private fun studyKey(session: Session, key: String) = "$key:${session.server}:${requireNotNull(session.participantCode)}"

    fun smartwatchChoice(session: Session): Boolean? {
        val key = smartwatchKey(session)
        return if (preferences.contains(key)) preferences.getBoolean(key, false) else null
    }

    fun setSmartwatchChoice(session: Session, hasSmartwatch: Boolean) {
        preferences.edit().putBoolean(smartwatchKey(session), hasSmartwatch).apply()
    }

    private fun smartwatchKey(session: Session): String {
        val owner = session.appAccountId?.let { "account:$it" } ?: "participant:${requireNotNull(session.participantCode)}"
        return "has_smartwatch:${session.server}:$owner"
    }

    fun pendingPayload(): String? = preferences.getString("pending_payload", null)?.let(::decrypt)

    fun setPendingPayload(payload: String?) {
        preferences.edit().putString("pending_payload", payload?.let(::encrypt)).apply()
    }

    fun pendingSensorPayload(): String? =
        preferences.getString("pending_sensor_payload", null)?.let(::decrypt)

    fun setPendingSensorPayload(payload: String?) {
        preferences.edit().putString("pending_sensor_payload", payload?.let(::encrypt)).apply()
    }

    fun cachedQuestionnaires(): String? = preferences.getString("questionnaire_catalog", null)?.let(::decrypt)

    fun cacheQuestionnaires(json: String) {
        preferences.edit().putString("questionnaire_catalog", encrypt(json)).apply()
    }

    fun loadProfile(accountId: String? = null): LocalProfile {
        val default = if (accountId == null) LocalProfile() else LocalProfile(name = "")
        return runCatching {
            val saved = profilePreferences.getString(profileKey(accountId), null) ?: return default
            val json = JSONObject(decrypt(saved))
            LocalProfile(json.optString("name", default.name), json.optString("email"),
                json.optString("bio"), json.optString("photo").takeIf { it.isNotBlank() })
        }.getOrDefault(default)
    }

    fun saveProfile(profile: LocalProfile, accountId: String? = null) {
        val json = JSONObject().put("name", profile.name).put("email", profile.email)
            .put("bio", profile.bio).put("photo", profile.photoPath.orEmpty())
        profilePreferences.edit().putString(profileKey(accountId), encrypt(json.toString())).apply()
    }

    private fun profileKey(accountId: String?): String = accountId?.let { "profile_$it" } ?: "profile"

    fun clearProfile() {
        profilePreferences.edit().remove("profile").apply()
    }

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build())
        }.generateKey()
    }

    private fun encrypt(value: String): String {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        return Base64.encodeToString(cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8)), Base64.NO_WRAP)
    }

    private fun decrypt(value: String): String {
        val bytes = Base64.decode(value, Base64.NO_WRAP)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes.copyOfRange(0, 12)))
        }
        return String(cipher.doFinal(bytes.copyOfRange(12, bytes.size)), Charsets.UTF_8)
    }
}
