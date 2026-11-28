package com.example.appgestin

import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.example.appgestin.controller.GstiController
import com.example.appgestin.controller.Page
import com.example.appgestin.model.*
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class AccountIntegrationTest {
    private class IsolatedContext(base: Context): ContextWrapper(base) {
        private val id = UUID.randomUUID().toString()
        override fun getApplicationContext(): Context = this
        override fun getSharedPreferences(name: String, mode: Int): SharedPreferences =
            baseContext.getSharedPreferences("safe_test_${id}_$name", mode)
        override fun getFilesDir(): File = File(baseContext.cacheDir, "safe_profile_test_$id").apply { mkdirs() }
    }

    @Test fun localAdminCredentialsAreRejected() {
        val ctx = IsolatedContext(InstrumentationRegistry.getInstrumentation().targetContext)
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            val c = GstiController(ctx, scope)
            assertEquals(Page.Login, c.state.page)
            c.login("admin", "admin")
            assertEquals(Page.Login, c.state.page)
            assertEquals("Escribe un correo electrónico válido.", c.state.error)
            scope.cancel()
        }
    }

    @Test fun closingSessionPreservesPendingResponseOwnerAndProfile() {
        val ctx = IsolatedContext(InstrumentationRegistry.getInstrumentation().targetContext)
        val store = SecureSession(ctx)
        val session = Session("https://example.org", "test_device_token", "TEST-PARTICIPANT")
        store.save(session)
        store.setPendingPayload("{\"client_response_id\":\"test\"}")
        store.saveProfile(LocalProfile("Nombre de prueba", "demo@example.org", "Perfil local"))
        val installation = store.installationId()
        assertEquals(session, store.activeAccountSession(session.server))
        assertNull(store.activeAccountSession("https://another.example.org"))
        store.signOut(session)
        assertNull(store.load())
        assertNull(store.activeAccountSession(session.server))
        assertEquals(session.participantCode, store.participantCode(session.server))
        assertNotNull(store.pendingPayload())
        assertEquals("Nombre de prueba", store.loadProfile().name)
        assertEquals(installation, SecureSession(ctx).installationId())
    }

    @Test fun personalSessionKeepsStudyQueueAndProfilesSeparate() {
        val context = IsolatedContext(InstrumentationRegistry.getInstrumentation().targetContext)
        val store = SecureSession(context)
        val server = "https://example.org"
        val study = Session(server, "study-token", "STUDY")
        val personal = Session(server, "personal-token", appAccountId = "personal-account")
        store.save(study)
        store.setPendingPayload("{\"client_response_id\":\"study-test\"}")
        store.saveProfile(LocalProfile(name = "Study profile"))
        store.save(personal)
        store.saveProfile(LocalProfile(name = "Personal profile"), personal.appAccountId)

        assertEquals(personal, store.activeAccountSession(server))
        assertEquals("Study profile", store.loadProfile().name)
        assertEquals("Personal profile", store.loadProfile(personal.appAccountId).name)
        store.signOut(personal)
        assertNull(store.activeAccountSession(server))
        assertEquals(study.participantCode, store.participantCode(server))
        assertNotNull(store.pendingPayload())
    }

    @Test fun legacyDeviceTokenCannotBypassAccountLogin() {
        val ctx = IsolatedContext(InstrumentationRegistry.getInstrumentation().targetContext)
        val store = SecureSession(ctx)
        store.save(Session("http://10.0.2.2:8000", "legacy_device_token", "TEST"))
        ctx.getSharedPreferences("gsti_session", Context.MODE_PRIVATE).edit().remove("account_session").apply()
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
        InstrumentationRegistry.getInstrumentation().runOnMainSync {
            val controller = GstiController(ctx, scope)
            assertEquals(Page.Login, controller.state.page)
            assertEquals("", controller.state.participantCode)
            assertNotNull(store.load())
            scope.cancel()
        }
    }

    @Test fun selectedPhotoIsCopiedToPrivateStorageAndResized() {
        val ctx = IsolatedContext(InstrumentationRegistry.getInstrumentation().targetContext)
        val source = File(ctx.filesDir, "selected.jpg")
        val bitmap = Bitmap.createBitmap(1400, 800, Bitmap.Config.ARGB_8888)
        bitmap.eraseColor(android.graphics.Color.BLUE)
        source.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, 90, it) }
        bitmap.recycle()
        val imported = importProfilePhoto(ctx, Uri.fromFile(source))
        source.delete()
        assertTrue(File(imported).exists())
        assertEquals(ctx.filesDir.canonicalFile, File(imported).parentFile?.canonicalFile)
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(imported, bounds)
        assertTrue(bounds.outWidth in 1..512 && bounds.outHeight in 1..512)
        val store = SecureSession(ctx)
        store.saveProfile(LocalProfile(photoPath = imported))
        assertEquals(imported, SecureSession(ctx).loadProfile().photoPath)
        deleteProfilePhoto(ctx, imported)
        assertFalse(File(imported).exists())
    }
}
