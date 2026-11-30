package com.example.appgestin.model

import com.example.appgestin.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

data class MobileInstallation(val id: String, val previousToken: String?, val pendingParticipantCode: String?)
data class EmaPrompt(
    val id: String,
    val instrument: String,
    val scheduledAt: String,
    val expiresAt: String,
    val status: String
)
data class DeviceInfo(val id: String, val model: String, val platform: String, val createdAt: String)
data class ResponseAck(val supportResources: Boolean)
data class SensorAck(val accepted: Int, val duplicate: Int, val rejected: Int, val reasons: List<String> = emptyList())
data class StudyInstrument(val code: String, val name: String, val administration: String)
data class StudyMetric(val code: String, val description: String, val unit: String)
enum class StudyRequestStatus { NONE, PENDING, APPROVED, DECLINED, WITHDRAWN }
const val CHAT_MESSAGE_LIMIT = 1200
data class ChatMessage(val content: String, val user: Boolean)
data class ChatStatus(val aiAvailable: Boolean, val supportAvailable: Boolean, val historyAvailable: Boolean)
data class ChatReply(val reply: String, val supportResources: Boolean, val offerStudyRequest: Boolean,
    val saved: Boolean = true)
data class ChatHistoryPage(
    val generation: String,
    val messages: List<ChatMessage>,
    val lastReply: ChatReply?,
    val nextBefore: Long?,
)

class ApiException(val status: Int, message: String) : Exception(message)

class GstiApi(private val server: String) {
    private val base = server.trim().trimEnd('/')

    init {
        require(base.startsWith("https://") ||
            (BuildConfig.DEBUG && base == "http://10.0.2.2:8000")) {
            "Usa HTTPS. Para el emulador se permite http://10.0.2.2:8000."
        }
    }

    suspend fun googleClientId(): String? {
        val options = request("GET", "/auth/options", null)
        return if (options.isNull("google_client_id")) null else options.getString("google_client_id")
    }

    suspend fun login(email: String, password: String, installation: MobileInstallation): Session =
        authenticate("/login", installation, JSONObject().put("email", email.trim()).put("password", password))

    suspend fun register(email: String, password: String, installation: MobileInstallation): Session =
        authenticate("/register", installation.copy(previousToken = null, pendingParticipantCode = null),
            JSONObject().put("email", email.trim()).put("password", password))

    suspend fun loginWithGoogle(credential: GoogleCredential, installation: MobileInstallation): Session =
        authenticate("/google", installation,
            JSONObject().put("credential", credential.idToken).put("verifier", credential.verifier))

    suspend fun logout(token: String) {
        exchange("POST", "/mobile/auth/logout", token, null)
    }

    suspend fun checkPersonalSession(token: String) {
        exchange("GET", "/mobile/auth/me", token, null)
    }

    suspend fun chatStatus(token: String): ChatStatus {
        val result = request("GET", "/mobile/chat/status", token, readTimeoutMillis = 45_000)
        return ChatStatus(result.getBoolean("available"), result.optBoolean("support_available"),
            result.optBoolean("history_available"))
    }

    suspend fun sendChat(token: String, messages: List<ChatMessage>, shareStudyAlerts: Boolean): ChatReply {
        val history = JSONArray()
        for (message in messages.takeLast(9)) {
            history.put(JSONObject().put("role", if (message.user) "user" else "assistant")
                .put("content", message.content))
        }
        val body = JSONObject().put("messages", history)
        if (shareStudyAlerts) body.put("share_study_alerts", true)
        val result = request("POST", "/mobile/chat", token, body,
            readTimeoutMillis = 60_000)
        return chatReply(result)
    }

    suspend fun chatHistory(token: String, before: Long? = null): ChatHistoryPage {
        val path = if (before == null) "/mobile/chat/history" else "/mobile/chat/history?before=$before"
        return parseChatHistory(request("GET", path, token, readTimeoutMillis = 45_000))
    }

    suspend fun clearChatHistory(token: String): ChatHistoryPage =
        parseChatHistory(request("DELETE", "/mobile/chat/history", token, readTimeoutMillis = 45_000))

    suspend fun saveChatTurn(token: String, content: String, clientId: String, generation: String,
        shareStudyAlerts: Boolean): ChatReply {
        val body = JSONObject().put("content", content).put("client_id", clientId)
            .put("generation", generation).put("share_study_alerts", shareStudyAlerts)
        return chatReply(request("POST", "/mobile/chat/turns", token, body, readTimeoutMillis = 60_000))
    }

    private fun chatReply(result: JSONObject) = ChatReply(
        result.getString("reply"), result.getBoolean("support_resources"),
        result.optBoolean("offer_study_request"), result.optBoolean("saved", true),
    )

    private fun parseChatHistory(result: JSONObject): ChatHistoryPage {
        val turns = result.getJSONArray("turns")
        val messages = buildList {
            for (i in 0 until turns.length()) {
                val turn = turns.getJSONObject(i)
                add(ChatMessage(turn.getString("content"), user = true))
                add(ChatMessage(turn.getString("reply"), user = false))
            }
        }
        return ChatHistoryPage(result.getString("generation"), messages,
            if (turns.length() == 0) null else chatReply(turns.getJSONObject(turns.length() - 1)),
            if (result.isNull("next_before")) null else result.getLong("next_before"))
    }

    suspend fun studyRequest(token: String, contactEmail: String? = null): StudyRequestStatus {
        val body = contactEmail?.let { JSONObject().put("contact_email", it) }
        val result = request(if (body == null) "GET" else "POST", "/mobile/auth/study-request", token, body)
        return StudyRequestStatus.valueOf(result.getString("status").uppercase(Locale.ROOT))
    }

    private suspend fun authenticate(path: String, installation: MobileInstallation, credentials: JSONObject): Session {
        val json = request("POST", "/mobile/auth$path", installation.previousToken, credentials.apply {
            put("installation_id", installation.id)
            put("pending_participant_code", installation.pendingParticipantCode)
            put("platform", "android-${android.os.Build.VERSION.RELEASE}")
            put("model", "${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL}")
            put("app_version", BuildConfig.VERSION_NAME)
        })
        return if (json.has("account_id")) {
            Session(base, json.getString("session_token"), appAccountId = json.getString("account_id"))
        } else {
            Session(base, json.getString("device_token"), participantCode = json.getString("participant_code"))
        }
    }

    suspend fun deviceMe(token: String): DeviceInfo {
        val result = request("GET", "/devices/me", token)
        return DeviceInfo(result.getString("id"), result.optString("model"),
            result.optString("platform"), result.getString("created_at"))
    }

    suspend fun instruments(): List<StudyInstrument> {
        val arr = requestArray("GET", "/catalog/instruments", null)
        return (0 until arr.length()).map { index ->
            val item = arr.getJSONObject(index)
            StudyInstrument(item.getString("code"), item.getString("name"),
                item.getString("administration"))
        }
    }

    suspend fun metrics(): List<StudyMetric> {
        val arr = requestArray("GET", "/catalog/metrics", null)
        return (0 until arr.length()).map { index ->
            val item = arr.getJSONObject(index)
            StudyMetric(item.getString("code"), item.getString("description"),
                item.getString("unit"))
        }
    }

    suspend fun questionnaireDocuments(): List<JSONObject> {
        val catalog = requestArray("GET", "/catalog/questionnaires", null)
        val available = (0 until catalog.length()).map { i ->
            catalog.getJSONObject(i).getString("instrument")
        }.toSet()
        return Questionnaires.codes.filter { it in available }.map { code ->
            request("GET", "/catalog/questionnaires/$code", null)
        }
    }

    suspend fun prompts(token: String): List<EmaPrompt> {
        val arr = requestArray("GET", "/ema/prompts?hours=168", token)
        return (0 until arr.length()).map { index ->
            val item = arr.getJSONObject(index)
            EmaPrompt(
                item.getString("id"), item.getString("instrument_code"),
                item.getString("scheduled_at"), item.getString("expires_at"),
                item.getString("status")
            )
        }
    }

    suspend fun delivered(token: String, promptId: String) {
        request("POST", "/ema/prompts/$promptId/delivered", token, JSONObject())
    }

    suspend fun submitEma(token: String, payload: JSONObject): ResponseAck {
        return ResponseAck(request("POST", "/questionnaires/responses", token, payload)
            .getBoolean("support_resources"))
    }

    suspend fun submitSensors(token: String, payload: JSONObject): SensorAck {
        val result = request("POST", "/ingest/sensors", token, payload)
        return SensorAck(result.getInt("accepted"), result.getInt("duplicate"),
            result.getInt("rejected"), result.optJSONArray("rejections")?.let { arr ->
                (0 until arr.length()).map { arr.getJSONObject(it).optString("reason") }
            }.orEmpty())
    }

    private suspend fun request(
        method: String, path: String, token: String?, body: JSONObject? = null, readTimeoutMillis: Int = 12_000
    ): JSONObject = JSONObject(exchange(method, path, token, body, readTimeoutMillis))

    private suspend fun requestArray(method: String, path: String, token: String?): JSONArray =
        JSONArray(exchange(method, path, token, null))

    private suspend fun exchange(
        method: String, path: String, token: String?, body: JSONObject?, readTimeoutMillis: Int = 12_000
    ): String = withContext(Dispatchers.IO) {
        val connection = (URL("$base/api/v1$path").openConnection() as HttpURLConnection)
        try {
            connection.requestMethod = method
            connection.instanceFollowRedirects = false
            connection.connectTimeout = 12_000
            connection.readTimeout = readTimeoutMillis
            connection.setRequestProperty("Accept", "application/json")
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                connection.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
            }
            val status = connection.responseCode
            val result = (if (status in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (status !in 200..299) {
                val detail = runCatching { JSONObject(result).opt("detail") as? String }.getOrNull()
                throw ApiException(status, detail?.takeIf { it.isNotBlank() } ?: "Error HTTP $status")
            }
            result
        } finally {
            connection.disconnect()
        }
    }
}

fun timestampNow(): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.US).format(Date())

fun emaPayload(responseId: String, promptId: String?, startedAt: String, answers: List<Int>): JSONObject =
    JSONObject().apply {
        put("client_response_id", responseId)
        put("instrument", "EMA_DAILY")
        put("context", "ema")
        if (promptId != null) put("ema_prompt_id", promptId)
        put("started_at", startedAt)
        put("completed_at", timestampNow())
        put("answers", JSONArray().apply {
            answers.forEachIndexed { index, value ->
                put(JSONObject().put("item", index + 1).put("value", value))
            }
        })
    }

