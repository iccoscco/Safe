package com.example.appgestin.controller

import android.app.Activity
import android.content.Context
import android.net.Uri
import android.util.Patterns
import androidx.credentials.ClearCredentialStateRequest
import androidx.credentials.CredentialManager
import androidx.credentials.exceptions.ClearCredentialException
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.example.appgestin.BuildConfig
import com.example.appgestin.model.LocalProfile
import com.example.appgestin.model.MobileInstallation
import com.example.appgestin.model.googleCredential
import com.example.appgestin.model.importProfilePhoto
import com.example.appgestin.model.deleteProfilePhoto
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.example.appgestin.model.DeviceInfo
import com.example.appgestin.model.ApiException
import com.example.appgestin.model.ChatMessage
import com.example.appgestin.model.ChatReply
import com.example.appgestin.model.EmaPrompt
import com.example.appgestin.model.GstiApi
import com.example.appgestin.model.HealthConnectCollector
import com.example.appgestin.model.Questionnaire
import com.example.appgestin.model.Questionnaires
import com.example.appgestin.model.SecureSession
import com.example.appgestin.model.Session
import com.example.appgestin.model.StudyInstrument
import com.example.appgestin.model.StudyMetric
import com.example.appgestin.model.StudyRequestStatus
import com.example.appgestin.model.StudyBackground
import com.example.appgestin.model.StudyHealthSync
import com.example.appgestin.model.activeStudySession
import com.example.appgestin.model.emaPayload
import com.example.appgestin.model.isAvailable
import com.example.appgestin.model.questionnairePayload
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import org.json.JSONArray
import com.example.appgestin.model.parseQuestionnaire
import java.util.UUID

enum class Page { Login, Register, Home, CheckIn, Questionnaire, Study, StudyRequest, Health, Smartwatch, Resources, Settings }

data class AppState(
    val page: Page = Page.Login,
    val profile: LocalProfile = LocalProfile(),
    val participantCode: String = "",
    val device: DeviceInfo? = null,
    val prompts: List<EmaPrompt> = emptyList(),
    val instruments: List<StudyInstrument> = emptyList(),
    val metrics: List<StudyMetric> = emptyList(),
    val questionnaires: List<Questionnaire> = emptyList(),
    val catalogFromServer: Boolean = false,
    val studyRequestStatus: StudyRequestStatus? = null,
    val selectedPrompt: EmaPrompt? = null,
    val selectedQuestionnaire: Questionnaire? = null,
    val hasPendingResponse: Boolean = false,
    val hasPendingSensorBatch: Boolean = false,
    val healthAvailable: Boolean = false,
    val hasSmartwatch: Boolean? = null,
    val remindersEnabled: Boolean = false,
    val notificationsAllowed: Boolean = false,
    val automaticHealthAvailable: Boolean = false,
    val automaticHealthEnabled: Boolean = false,
    val busy: Boolean = false,
    val error: String? = null,
    val notice: String? = null
) {
    val studyParticipant: Boolean get() = participantCode.isNotEmpty()
}

/** Coordinates UI events; storage, API calls and navigation never live in Compose screens. */
class GstiController(context: Context, private val scope: CoroutineScope) {
    private val appContext = context.applicationContext
    private val store = SecureSession(appContext)
    private val server = BuildConfig.SAFE_API_BASE_URL
    private val health = HealthConnectCollector(context.applicationContext)
    private val background = StudyBackground(appContext)
    private var session: Session? = runCatching { store.activeAccountSession(server) }.getOrNull()
    private var requestedPromptId: String? = null
    private var smartwatchReturnPage = Page.Settings

    var state by mutableStateOf(session?.let(::signedInState) ?: AppState())
        private set

    init {
        if (session?.participantCode == null) background.stop()
        else refreshBackgroundSettings()
        refresh()
    }

    private fun signedInState(current: Session): AppState = AppState(
        page = Page.Home,
        profile = store.loadProfile(current.appAccountId),
        participantCode = current.participantCode.orEmpty(),
        hasPendingResponse = current.participantCode != null && runCatching { store.pendingPayload() != null }.getOrDefault(false),
        hasPendingSensorBatch = current.participantCode != null && runCatching { store.pendingSensorPayload() != null }.getOrDefault(false),
        healthAvailable = current.participantCode != null && runCatching { health.isAvailable() }.getOrDefault(false),
        hasSmartwatch = store.smartwatchChoice(current),
        questionnaires = cachedForms()
    )

    private fun cachedForms(): List<Questionnaire> = runCatching {
        val arr = JSONArray(store.cachedQuestionnaires() ?: "[]")
        Questionnaires.supported((0 until arr.length()).map { parseQuestionnaire(arr.getJSONObject(it)) })
    }.getOrDefault(emptyList())

    private suspend fun loadCatalog(server: String) {
        val api = GstiApi(server)
        val instruments = api.instruments()
        val metrics = api.metrics()
        val documents = api.questionnaireDocuments()
        val remote = documents.map(::parseQuestionnaire)
        val forms = Questionnaires.supported(remote).filter { q -> instruments.any { it.code == q.code } }
        store.cacheQuestionnaires(JSONArray(documents).toString())
        state = state.copy(instruments = instruments, metrics = metrics,
            questionnaires = forms, catalogFromServer = true)
    }

    fun login(email: String, password: String) {
        if (state.busy || state.page != Page.Login || !validateEmail(email)) return
        authenticate { api, installation -> api.login(email, password, installation) }
    }

    fun showRegistration() {
        if (state.page == Page.Login && !state.busy) state = state.copy(page = Page.Register, error = null)
    }

    fun showLogin() {
        if (state.page == Page.Register && !state.busy) state = state.copy(page = Page.Login, error = null)
    }

    fun register(email: String, password: String) {
        if (state.busy || state.page != Page.Register || !validateEmail(email)) return
        if (password.length < 12) {
            state = state.copy(error = "Usa una contraseña de al menos 12 caracteres.")
            return
        }
        authenticate { api, installation -> api.register(email, password, installation) }
    }

    private fun validateEmail(email: String): Boolean {
        if (email.length > 254 || !Patterns.EMAIL_ADDRESS.matcher(email.trim()).matches()) {
            state = state.copy(error = "Escribe un correo electrónico válido.")
            return false
        }
        return true
    }

    fun loginWithGoogle(activity: Activity) {
        authenticate { api, installation ->
            val clientId = api.googleClientId() ?: error("El acceso con Google aún no está configurado.")
            api.loginWithGoogle(googleCredential(activity, clientId), installation)
        }
    }

    private fun authenticate(signIn: suspend (GstiApi, MobileInstallation) -> Session) {
        if (state.busy || (state.page != Page.Login && state.page != Page.Register)) return
        scope.launch {
            state = state.copy(busy = true, error = null, notice = null)
            try {
                check(server.isNotEmpty()) { "El servidor de Safe aún no está configurado." }
                val saved = runCatching { store.load() }.getOrNull()?.takeIf { it.server == server }
                val owner = store.participantCode(server)
                val pending = store.hasPendingStudyData()
                val installation = MobileInstallation(store.installationId(), saved?.token, owner?.takeIf { pending })
                val current = signIn(GstiApi(server), installation)
                if (current.participantCode != null && owner != current.participantCode) {
                    check(!pending) { "Hay envíos pendientes de otra cuenta o servidor. Contacta al equipo del estudio." }
                    val oldPhoto = store.loadProfile().photoPath
                    store.clearProfile()
                    withContext(Dispatchers.IO) { deleteProfilePhoto(appContext, oldPhoto) }
                }
                store.save(current)
                session = current
                state = signedInState(current).copy(busy = true)
                refreshBackgroundSettings()
                refreshSession(current)
                if (session != null) loadCatalog(current.server)
            } catch (_: GetCredentialCancellationException) {
                // Cerrar el selector deja al participante en el formulario.
            } catch (_: NoCredentialException) {
                state = state.copy(error = "No hay una cuenta de Google disponible en este dispositivo.")
            } catch (_: GetCredentialException) {
                state = state.copy(error = "No se pudo abrir el acceso con Google. Revisa tu cuenta y Google Play Services.")
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false)
            }
        }
    }

    fun saveProfile(name: String, email: String, bio: String) {
        val current = session ?: return
        if (state.busy) return
        val updated = state.profile.copy(name = name.trim().take(64), email = email.trim().take(120), bio = bio.trim().take(180))
        if (updated.name.isBlank()) {
            state = state.copy(error = "Escribe un nombre para tu perfil.")
            return
        }
        store.saveProfile(updated, current.appAccountId)
        state = state.copy(profile = updated, error = null, notice = "Perfil actualizado en este teléfono.")
    }

    fun setProfilePhoto(uri: Uri) {
        val current = session ?: return
        if (state.busy) return
        scope.launch {
            state = state.copy(busy = true, error = null, notice = null)
            try {
                val path = withContext(Dispatchers.IO) { importProfilePhoto(appContext, uri) }
                val old = state.profile.photoPath
                val updated = state.profile.copy(photoPath = path)
                store.saveProfile(updated, current.appAccountId)
                state = state.copy(profile = updated, notice = "Foto de perfil actualizada.")
                withContext(Dispatchers.IO) { deleteProfilePhoto(appContext, old) }
            } catch (e: Exception) {
                state = state.copy(error = "No se pudo guardar esa foto. Prueba con otra imagen.")
            } finally { state = state.copy(busy = false) }
        }
    }

    fun removeProfilePhoto() {
        val current = session ?: return
        if (state.busy) return
        val old = state.profile.photoPath
        val updated = state.profile.copy(photoPath = null)
        store.saveProfile(updated, current.appAccountId)
        state = state.copy(profile = updated, error = null, notice = "Foto eliminada de tu perfil.")
        scope.launch(Dispatchers.IO) { deleteProfilePhoto(appContext, old) }
    }

    fun refresh() {
        val current = session ?: return
        if (state.busy) return
        scope.launch {
            state = state.copy(busy = true, error = null)
            try {
                refreshSession(current)
                if (session != null) loadCatalog(current.server)
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false)
            }
        }
    }

    private suspend fun refreshSession(current: Session) {
        try {
            val api = GstiApi(current.server)
            if (current.participantCode == null) {
                api.checkPersonalSession(current.token)
                return
            }
            val device = api.deviceMe(current.token)
            val prompts = api.prompts(current.token)
            state = state.copy(device = device, prompts = prompts, error = null,
                hasPendingSensorBatch = runCatching { store.pendingSensorPayload() != null }.getOrDefault(false))
            background.schedulePrompts(current, prompts)
            requestedPromptId?.let { id ->
                requestedPromptId = null
                val prompt = prompts.firstOrNull { it.id == id && it.isAvailable() }
                if (prompt != null && !state.hasPendingResponse) openCheckIn(prompt)
                else state = state.copy(page = Page.Home, notice = if (state.hasPendingResponse)
                    "Confirma el envío pendiente antes de empezar otro check-in."
                    else "Este check-in ya no está disponible.")
            }
        } catch (e: ApiException) {
            if (e.status == 401 || e.status == 403) {
                endSession("La sesión terminó. Vuelve a iniciar sesión.")
            } else throw e
        }
    }

    fun openReminder(id: String) {
        if (session?.participantCode == null) return
        requestedPromptId = id
        refresh()
    }

    fun openCheckIn(prompt: EmaPrompt?) {
        if (state.hasPendingResponse) return
        if (prompt != null && !prompt.isAvailable()) {
            state = state.copy(error = "Este check-in ya no está disponible.")
            return
        }
        state = state.copy(page = Page.CheckIn, selectedPrompt = prompt, error = null)
        val current = session ?: return
        if (prompt != null && prompt.status == "scheduled") {
            scope.launch {
                runCatching { GstiApi(current.server).delivered(current.token, prompt.id) }
            }
        }
    }

    fun submitCheckIn(answers: List<Int>, startedAt: String) {
        val current = session ?: return
        if (state.busy) return
        if (current.participantCode == null) {
            finishPersonalActivity(showResources = false)
            return
        }
        scope.launch {
            state = state.copy(busy = true, error = null)
            try {
                if (store.pendingPayload() != null) {
                    throw IllegalStateException("Hay una respuesta pendiente. Vuelve al inicio para reintentar su envío.")
                }
                val payload = emaPayload(UUID.randomUUID().toString(),
                    state.selectedPrompt?.id, startedAt, answers)
                store.setPendingPayload(payload.toString())
                state = state.copy(hasPendingResponse = true)
                val ack = GstiApi(current.server).submitEma(current.token, payload)
                completeSubmission(current, ack.supportResources)
            } catch (e: ApiException) {
                if (loseAccess(e)) return@launch
                if (e.status in 400..499) clearPending()
                state = state.copy(error = explain(e))
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false)
            }
        }
    }

    fun openQuestionnaire(code: String) {
        if (state.hasPendingResponse || state.busy) return
        val questionnaire = state.questionnaires.firstOrNull { it.code == code } ?: return
        state = state.copy(page = Page.Questionnaire, selectedQuestionnaire = questionnaire,
            error = null, notice = null)
    }

    fun submitQuestionnaire(answers: List<Int>, startedAt: String) {
        val questionnaire = state.selectedQuestionnaire ?: return
        if (state.busy || !questionnaire.complete(answers)) return
        val current = session ?: return
        if (current.participantCode == null) {
            finishPersonalActivity(questionnaire.needsSupport(answers))
            return
        }
        scope.launch {
            state = state.copy(busy = true, error = null)
            try {
                if (store.pendingPayload() != null) {
                    throw IllegalStateException("Hay una respuesta pendiente. Vuelve al inicio para reintentar su envío.")
                }
                val payload = questionnairePayload(UUID.randomUUID().toString(), questionnaire,
                    startedAt, answers)
                store.setPendingPayload(payload.toString())
                val showResourcesNow = questionnaire.needsSupport(answers)
                state = state.copy(hasPendingResponse = true,
                    page = if (showResourcesNow) Page.Resources else state.page)
                val ack = GstiApi(current.server).submitEma(current.token, payload)
                completeSubmission(current, ack.supportResources || showResourcesNow)
            } catch (e: ApiException) {
                if (loseAccess(e)) return@launch
                if (e.status in 400..499) clearPending()
                state = state.copy(error = explain(e))
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false)
            }
        }
    }

    fun retryPending() {
        val current = session?.takeIf { it.participantCode != null } ?: return
        if (state.busy) return
        scope.launch {
            state = state.copy(busy = true, error = null)
            try {
                val payload = JSONObject(store.pendingPayload()
                    ?: throw IllegalStateException("Sin respuesta pendiente"))
                val ack = GstiApi(current.server).submitEma(current.token, payload)
                completeSubmission(current, ack.supportResources)
            } catch (e: ApiException) {
                if (loseAccess(e)) return@launch
                if (e.status in 400..499) clearPending()
                state = state.copy(error = explain(e))
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false)
            }
        }
    }

    private suspend fun completeSubmission(current: Session, showResources: Boolean) {
        state.selectedPrompt?.let { background.cancelPrompt(it.id) }
        clearPending()
        state = state.copy(page = if (showResources) Page.Resources else Page.Home,
            notice = "Respuesta recibida. Gracias por este momento.", error = null)
        try {
            refreshSession(current)
        } catch (e: Exception) {
            state = state.copy(error = explain(e))
        }
    }

    private fun finishPersonalActivity(showResources: Boolean) {
        state = state.copy(page = if (showResources) Page.Resources else Page.Home,
            notice = "Actividad completada. Las respuestas se descartaron.", error = null)
    }

    private fun clearPending() {
        store.setPendingPayload(null)
        state = state.copy(hasPendingResponse = false)
    }

    private fun loseAccess(e: ApiException): Boolean {
        if (e.status != 401 && e.status != 403) return false
        endSession(explain(e))
        return true
    }

    private fun endSession(message: String? = null) {
        session?.let(store::signOut)
        session = null
        requestedPromptId = null
        background.stop()
        state = AppState(error = message, busy = state.busy)
    }

    fun showResources() { state = state.copy(page = Page.Resources, error = null) }
    fun showHealth() {
        if (!state.studyParticipant) return
        state = state.copy(page = Page.Health, error = null, notice = null)
        refreshBackgroundSettings()
    }

    fun showSmartwatch() {
        if (session == null) return
        smartwatchReturnPage = state.page
        state = state.copy(page = Page.Smartwatch, error = null, notice = null)
    }

    fun closeSmartwatch() {
        if (state.page == Page.Smartwatch) state = state.copy(page = smartwatchReturnPage)
    }

    fun setSmartwatchChoice(hasSmartwatch: Boolean) {
        val current = session ?: return
        store.setSmartwatchChoice(current, hasSmartwatch)
        state = state.copy(hasSmartwatch = hasSmartwatch)
    }

    internal suspend fun checkWearable(packageName: String): Boolean {
        val current = session
        check(current != null && current.participantCode != null && state.hasSmartwatch == true &&
            activeStudySession(store) == current) { "Activa la participación en el estudio para comprobar los datos." }
        return health.hasWearableSteps(packageName)
    }

    fun refreshBackgroundSettings() {
        val current = session?.takeIf { it.participantCode != null } ?: return
        if (activeStudySession(store) != current) {
            endSession("La sesión del estudio terminó. Vuelve a iniciar sesión.")
            return
        }
        val notificationsAllowed = background.notificationsAllowed()
        state = state.copy(notificationsAllowed = notificationsAllowed,
            remindersEnabled = notificationsAllowed && store.studyOption(current, StudyBackground.REMINDERS_OPTION),
            healthAvailable = runCatching { health.isAvailable() }.getOrDefault(false),
            automaticHealthAvailable = runCatching { health.isBackgroundAvailable() }.getOrDefault(false),
            automaticHealthEnabled = store.studyOption(current, StudyBackground.AUTO_HEALTH_OPTION),
            hasPendingSensorBatch = runCatching { store.pendingSensorPayload() != null }.getOrDefault(false))
        background.reconcile(current)
        if (state.automaticHealthEnabled) scope.launch {
            val granted = runCatching { health.hasBackgroundPermissions() }.getOrNull()
            if (granted == false && session == current && store.studyOption(current, StudyBackground.AUTO_HEALTH_OPTION)) {
                store.setStudyOption(current, StudyBackground.AUTO_HEALTH_OPTION, false)
                state = state.copy(automaticHealthEnabled = false)
                background.reconcile(current)
            }
        }
    }

    fun setRemindersEnabled(enabled: Boolean) {
        val current = session?.takeIf { it.participantCode != null } ?: return
        if (enabled && !background.notificationsAllowed()) {
            state = state.copy(notificationsAllowed = false, remindersEnabled = false,
                error = "Autoriza las notificaciones de Safe desde los ajustes de Android.")
            return
        }
        store.setStudyOption(current, StudyBackground.REMINDERS_OPTION, enabled)
        state = state.copy(notificationsAllowed = background.notificationsAllowed(), remindersEnabled = enabled, error = null)
        background.reconcile(current)
        if (enabled) background.schedulePrompts(current, state.prompts)
    }

    fun setAutomaticHealthEnabled(enabled: Boolean) {
        val current = session?.takeIf { it.participantCode != null } ?: return
        if (!enabled) {
            store.setStudyOption(current, StudyBackground.AUTO_HEALTH_OPTION, false)
            state = state.copy(automaticHealthEnabled = false, error = null)
            background.reconcile(current)
            return
        }
        scope.launch {
            val granted = runCatching { health.hasBackgroundPermissions() }.getOrDefault(false)
            if (session != current) return@launch
            if (!granted) {
                state = state.copy(error = "Autoriza los datos de salud y el acceso en segundo plano para activar esta opción.")
                return@launch
            }
            store.setStudyOption(current, StudyBackground.AUTO_HEALTH_OPTION, true)
            state = state.copy(automaticHealthEnabled = true, error = null)
            background.reconcile(current)
        }
    }

    fun healthPermissionDenied() {
        state = state.copy(error = "Autoriza pasos, sueño y frecuencia cardiaca para sincronizar.")
    }

    fun syncHealth() {
        val current = session?.takeIf { it.participantCode != null } ?: return
        if (state.busy) return
        scope.launch {
            state = state.copy(busy = true, error = null, notice = null)
            try {
                val ack = StudyHealthSync.sync(appContext, current)
                if (ack == null) {
                    state = state.copy(notice = "No hay datos de pasos, sueño o pulso para enviar en el último día.")
                } else {
                    state = state.copy(
                        notice = "Sincronización: ${ack.accepted} nuevos, ${ack.duplicate} repetidos, ${ack.rejected} rechazados." +
                            if (ack.reasons.isNotEmpty()) " ${ack.reasons.distinct().joinToString("; ")}" else "")
                }
            } catch (e: ApiException) {
                if (loseAccess(e)) return@launch
                state = state.copy(error = explain(e))
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false, hasPendingSensorBatch = session == current &&
                    runCatching { store.pendingSensorPayload() != null }.getOrDefault(false))
            }
        }
    }
    fun showStudy() {
        val current = session ?: return
        state = state.copy(page = Page.Study, error = null)
        if (state.busy) return
        scope.launch {
            state = state.copy(busy = true)
            try {
                loadCatalog(current.server)
            } catch (e: Exception) {
                state = state.copy(error = explain(e))
            } finally {
                state = state.copy(busy = false)
            }
        }
    }
    fun showSettings() { state = state.copy(page = Page.Settings, error = null) }

    suspend fun chatStatus() = withChatSession { api, token -> api.chatStatus(token) }

    suspend fun chatHistory(before: Long? = null) = withChatSession { api, token -> api.chatHistory(token, before) }

    suspend fun clearChatHistory() = withChatSession { api, token -> api.clearChatHistory(token) }

    suspend fun saveChatTurn(content: String, clientId: String, generation: String, shareStudyAlerts: Boolean) =
        withChatSession { api, token ->
            api.saveChatTurn(token, content, clientId, generation, shareStudyAlerts && state.studyParticipant)
        }

    suspend fun sendChat(messages: List<ChatMessage>, shareStudyAlerts: Boolean): ChatReply =
        withChatSession { api, token -> api.sendChat(token, messages, shareStudyAlerts && state.studyParticipant) }

    private suspend fun <T> withChatSession(call: suspend (GstiApi, String) -> T): T {
        val current = checkNotNull(session) { "Inicia sesión para usar el chat." }
        try {
            val result = call(GstiApi(current.server), current.token)
            if (session != current) throw CancellationException("Cambió la sesión del chat")
            return result
        } catch (e: ApiException) {
            if (session == current) loseAccess(e)
            throw e
        }
    }

    fun showStudyRequest() {
        if (state.busy || session?.appAccountId == null) return
        state = state.copy(page = Page.StudyRequest, studyRequestStatus = null, error = null, notice = null)
        readOrSendStudyRequest()
    }

    fun refreshStudyRequest() = readOrSendStudyRequest()

    fun submitStudyRequest(email: String) {
        if (state.busy || state.page != Page.StudyRequest || !validateEmail(email)) return
        readOrSendStudyRequest(email.trim())
    }

    private fun readOrSendStudyRequest(contactEmail: String? = null) {
        val current = session?.takeIf { it.appAccountId != null } ?: return
        if (state.busy || state.page != Page.StudyRequest) return
        state = state.copy(busy = true, error = null)
        scope.launch {
            try {
                val status = GstiApi(current.server).studyRequest(current.token, contactEmail)
                if (session == current && state.page == Page.StudyRequest) {
                    state = state.copy(studyRequestStatus = status)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (session == current && state.page == Page.StudyRequest) {
                    if (e is ApiException && loseAccess(e)) return@launch
                    state = state.copy(error = explain(e))
                }
            } finally {
                if (session == current) state = state.copy(busy = false)
            }
        }
    }

    fun goHome() { state = state.copy(page = if (session != null) Page.Home else Page.Login, error = null) }

    fun signOut() {
        if (state.busy) return
        val current = session ?: return
        endSession()
        state = AppState(busy = true)
        scope.launch {
            try {
                CredentialManager.create(appContext).clearCredentialState(ClearCredentialStateRequest())
            } catch (_: ClearCredentialException) {
                // La sesión de Safe ya está cerrada aunque el proveedor no responda.
            } finally {
                state = state.copy(busy = false)
            }
        }
        scope.launch { runCatching { GstiApi(current.server).logout(current.token) } }
    }

    private fun explain(e: Exception): String = when (e) {
        is ApiException -> if (e.status == 422) "Revisa los datos e inténtalo de nuevo."
            else e.message ?: "Error del servidor (${e.status})."
        is java.net.ConnectException -> "No se pudo conectar. Revisa la dirección y que el backend esté encendido."
        is java.net.SocketTimeoutException -> "La conexión tardó demasiado. Puedes reintentar sin duplicar la respuesta."
        else -> e.message ?: "Ocurrió un problema. Inténtalo de nuevo."
    }
}
