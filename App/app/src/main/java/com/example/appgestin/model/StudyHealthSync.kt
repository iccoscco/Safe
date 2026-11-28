package com.example.appgestin.model

import android.content.Context
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import org.json.JSONObject

/** Manual and scheduled sync share one queue and preserve the batch ID on retries. */
internal object StudyHealthSync {
    private val queue = Mutex()

    suspend fun sync(context: Context, session: Session, automatic: Boolean = false): SensorAck? = queue.withLock {
        val store = SecureSession(context)
        val health = HealthConnectCollector(context)
        val api = GstiApi(session.server)

        fun isActive() = activeStudySession(store) == session &&
            (!automatic || store.studyOption(session, StudyBackground.AUTO_HEALTH_OPTION))

        if (!isActive()) return@withLock null
        if (automatic) {
            if (!health.hasBackgroundPermissions()) return@withLock null
            api.deviceMe(session.token)
            if (!isActive()) return@withLock null
        }

        val pending = store.pendingSensorPayload()
        val batch = if (pending != null) JSONObject(pending) else health.collectLastDay(
            includeWearableSteps = store.smartwatchChoice(session) == true
        )
        if (!isActive() || (automatic && !health.hasBackgroundPermissions())) return@withLock null
        if (batch.getJSONArray("observations").length() == 0) return@withLock null
        if (pending == null) store.setPendingSensorPayload(batch.toString())

        try {
            api.submitSensors(session.token, batch).also {
                if (activeStudySession(store) == session) store.setPendingSensorPayload(null)
            }
        } catch (error: ApiException) {
            if (error.status in 400..499 && error.status !in setOf(401, 403, 408, 429) &&
                activeStudySession(store) == session) {
                store.setPendingSensorPayload(null)
            }
            throw error
        }
    }
}
