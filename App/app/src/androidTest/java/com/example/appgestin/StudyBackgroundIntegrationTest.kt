package com.example.appgestin

import android.Manifest
import android.app.NotificationManager
import android.os.Build
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.example.appgestin.model.HealthConnectCollector
import com.example.appgestin.model.SecureSession
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.time.Instant
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class StudyBackgroundIntegrationTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun scheduledCheckInCanOpenFromNotificationAndSubmit() {
        val args = InstrumentationRegistry.getArguments()
        val email = args.getString("safeStudyTestEmail").orEmpty()
        val password = args.getString("safeStudyTestPassword").orEmpty()
        val prompt = args.getString("safeStudyTestPrompt").orEmpty()
        assumeTrue(email.isNotBlank() && password.isNotBlank() && prompt.isNotBlank())

        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            instrumentation.uiAutomation.grantRuntimePermission(context.packageName, Manifest.permission.POST_NOTIFICATIONS)
        }
        val notifications = context.getSystemService(NotificationManager::class.java)
        compose.onNode(hasSetTextAction() and hasText("Correo electrónico")).performTextReplacement(email)
        compose.onNode(hasSetTextAction() and hasText("Contraseña")).performTextReplacement(password)
        compose.onNode(hasText("Iniciar sesión") and hasClickAction()).performScrollTo().performClick()
        awaitText("Registrar mi estado de ánimo")

        compose.onNodeWithText("Perfil").performClick()
        compose.onNodeWithContentDescription("Recordatorios de check-in").performScrollTo().performClick()
        val tag = "safe-ema:$prompt"
        compose.waitUntil(timeoutMillis = 45_000) { notifications.activeNotifications.any { it.tag == tag } }
        val reminder = notifications.activeNotifications.single { it.tag == tag }
        reminder.notification.contentIntent.send()
        awaitText("Enviar respuestas")
        compose.onNodeWithText("Enviar respuestas").performScrollTo().performClick()
        awaitText("Respuesta recibida. Gracias por este momento.")
        compose.waitUntil(timeoutMillis = 5_000) { notifications.activeNotifications.none { it.tag == tag } }

        val health = HealthConnectCollector(context)
        if (health.isBackgroundAvailable()) {
            HealthConnectCollector.backgroundPermissions.forEach { permission ->
                instrumentation.uiAutomation.grantRuntimePermission(context.packageName, permission)
            }
            assertTrue(runBlocking { health.hasBackgroundPermissions() })
            val storage = SecureSession(context)
            val end = Instant.ofEpochSecond(Instant.now().epochSecond / 1800 * 1800)
            val observation = JSONObject().put("metric", "steps").put("source", "health_connect")
                .put("window_start", end.minusSeconds(1800).toString()).put("window_end", end.toString())
                .put("value", 123)
            storage.setPendingSensorPayload(JSONObject().put("batch_id", UUID.randomUUID().toString())
                .put("observations", JSONArray().put(observation)).toString())
            assertNotNull(storage.pendingSensorPayload())
            compose.onNodeWithText("Datos de salud").performScrollTo().performClick()
            compose.onNodeWithContentDescription("Sincronización automática").performScrollTo().performClick()
            compose.waitUntil(timeoutMillis = 45_000) { storage.pendingSensorPayload() == null }
        }

        compose.onNodeWithText("Perfil").performClick()
        compose.onNodeWithText("Cerrar sesión").performScrollTo().performClick()
        awaitText("Crear cuenta")
    }

    private fun awaitText(text: String) {
        compose.waitUntil(timeoutMillis = 20_000) { compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty() }
    }
}
