package com.example.appgestin.model

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.ListenableWorker.Result
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import androidx.work.workDataOf
import com.example.appgestin.BuildConfig
import com.example.appgestin.MainActivity
import com.example.appgestin.R
import java.io.IOException
import java.util.concurrent.TimeUnit

internal fun activeStudySession(store: SecureSession): Session? = runCatching {
    store.activeAccountSession(BuildConfig.SAFE_API_BASE_URL)?.takeIf { it.participantCode != null }
}.getOrNull()

internal class StudyBackground(private val context: Context) {
    private val store = SecureSession(context)
    private val work get() = WorkManager.getInstance(context)
    private val notifications get() = context.getSystemService(NotificationManager::class.java)

    fun notificationsAllowed(): Boolean = NotificationManagerCompat.from(context).areNotificationsEnabled() &&
        notifications.getNotificationChannel(CHANNEL)?.importance != NotificationManager.IMPORTANCE_NONE

    fun reconcile(session: Session) {
        if (activeStudySession(store) != session) return
        if (store.studyOption(session, REMINDERS_OPTION) && notificationsAllowed()) {
            val refresh = PeriodicWorkRequestBuilder<RefreshEmaWorker>(1, TimeUnit.HOURS)
                .setConstraints(ONLINE).build()
            work.enqueueUniquePeriodicWork(EMA_REFRESH, ExistingPeriodicWorkPolicy.KEEP, refresh)
        } else cancelReminders()

        if (store.studyOption(session, AUTO_HEALTH_OPTION)) {
            val sync = PeriodicWorkRequestBuilder<HealthSyncWorker>(12, TimeUnit.HOURS)
                .setConstraints(ONLINE).build()
            work.enqueueUniquePeriodicWork(HEALTH_SYNC, ExistingPeriodicWorkPolicy.KEEP, sync)
        } else work.cancelUniqueWork(HEALTH_SYNC)
    }

    fun schedulePrompts(session: Session, prompts: List<EmaPrompt>) {
        if (!canRemind(session)) return
        val currentIds = prompts.mapTo(mutableSetOf()) { it.id }
        synchronized(REMINDER_LOCK) {
            store.setRemindedPrompts(session, store.remindedPrompts(session).intersect(currentIds))
            notifications.activeNotifications.filter {
                val tag = it.tag.orEmpty()
                tag.startsWith(EMA_TAG_PREFIX) && tag.removePrefix(EMA_TAG_PREFIX) !in currentIds
            }.forEach { notifications.cancel(it.tag, it.id) }
        }
        val now = System.currentTimeMillis()
        for (prompt in prompts) {
            val delay = prompt.notificationDelay(now) ?: continue
            val request = OneTimeWorkRequestBuilder<EmaReminderWorker>()
                .setInitialDelay(delay, TimeUnit.MILLISECONDS)
                .setConstraints(ONLINE)
                .setInputData(workDataOf(PROMPT_ID to prompt.id))
                .addTag(EMA_WORK)
                .build()
            work.enqueueUniqueWork("$EMA_WORK:${prompt.id}", ExistingWorkPolicy.KEEP, request)
        }
    }

    fun canRemind(session: Session): Boolean = activeStudySession(store) == session &&
        store.studyOption(session, REMINDERS_OPTION) && notificationsAllowed()

    fun notifyPrompt(session: Session, prompt: EmaPrompt): Boolean = synchronized(REMINDER_LOCK) {
        if (!canRemind(session) || !prompt.isAvailable()) return@synchronized false
        val reminded = store.remindedPrompts(session)
        if (prompt.id in reminded) return@synchronized true
        notifications.createNotificationChannel(NotificationChannel(CHANNEL, "Recordatorios de check-in",
            NotificationManager.IMPORTANCE_DEFAULT).apply {
            description = "Avisos de Safe cuando hay un check-in disponible."
        })
        val open = Intent(context, MainActivity::class.java)
            .setAction(OPEN_PROMPT)
            .setData(Uri.Builder().scheme("safe").authority("check-in").appendPath(prompt.id).build())
            .putExtra(PROMPT_ID, prompt.id)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
        val pending = PendingIntent.getActivity(context, 0, open, PendingIntent.FLAG_IMMUTABLE)
        val message = NotificationCompat.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("Safe")
            .setContentText("Tienes un check-in disponible.")
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setContentIntent(pending)
            .setAutoCancel(true)
            .setOnlyAlertOnce(true)
            .build()
        notifications.notify("$EMA_TAG_PREFIX${prompt.id}", 0, message)
        store.setRemindedPrompts(session, reminded + prompt.id)
        true
    }

    fun cancelPrompt(id: String) {
        work.cancelUniqueWork("$EMA_WORK:$id")
        synchronized(REMINDER_LOCK) { notifications.cancel("$EMA_TAG_PREFIX$id", 0) }
    }

    private fun cancelReminders() {
        work.cancelUniqueWork(EMA_REFRESH)
        work.cancelAllWorkByTag(EMA_WORK)
        synchronized(REMINDER_LOCK) {
            notifications.activeNotifications.filter { it.tag.orEmpty().startsWith(EMA_TAG_PREFIX) }
                .forEach { notifications.cancel(it.tag, it.id) }
        }
    }

    fun stop() {
        cancelReminders()
        work.cancelUniqueWork(HEALTH_SYNC)
    }

    companion object {
        const val REMINDERS_OPTION = "ema_reminders"
        const val AUTO_HEALTH_OPTION = "automatic_health"
        const val OPEN_PROMPT = "com.example.appgestin.OPEN_CHECK_IN"
        const val PROMPT_ID = "prompt_id"
        private const val CHANNEL = "safe_check_in"
        private const val EMA_REFRESH = "safe-ema-refresh"
        private const val EMA_WORK = "safe-ema-reminder"
        private const val EMA_TAG_PREFIX = "safe-ema:"
        private const val HEALTH_SYNC = "safe-health-sync"
        private val REMINDER_LOCK = Any()
        private val ONLINE = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()
    }
}

class RefreshEmaWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result = withStudySession { session, api ->
        val study = StudyBackground(applicationContext)
        if (study.canRemind(session)) study.schedulePrompts(session, api.prompts(session.token))
    }
}

class EmaReminderWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result = withStudySession { session, api ->
        val id = inputData.getString(StudyBackground.PROMPT_ID) ?: return@withStudySession
        val study = StudyBackground(applicationContext)
        if (!study.canRemind(session)) return@withStudySession
        val prompt = api.prompts(session.token).firstOrNull { it.id == id && it.status == "scheduled" }
            ?: return@withStudySession
        if (study.notifyPrompt(session, prompt)) api.delivered(session.token, id)
    }
}

class HealthSyncWorker(context: Context, parameters: WorkerParameters) : CoroutineWorker(context, parameters) {
    override suspend fun doWork(): Result = withStudySession { session, _ ->
        StudyHealthSync.sync(applicationContext, session, automatic = true)
    }
}

private suspend fun CoroutineWorker.withStudySession(block: suspend (Session, GstiApi) -> Unit): Result {
    val store = SecureSession(applicationContext)
    val session = activeStudySession(store) ?: return Result.success()
    return try {
        block(session, GstiApi(session.server))
        Result.success()
    } catch (error: ApiException) {
        when (error.status) {
            401, 403 -> {
                if (activeStudySession(store) == session) {
                    store.signOut(session)
                    StudyBackground(applicationContext).stop()
                }
                Result.success()
            }
            408, 429, in 500..599 -> Result.retry()
            else -> Result.failure()
        }
    } catch (_: IOException) {
        Result.retry()
    } catch (_: SecurityException) {
        Result.success()
    }
}
