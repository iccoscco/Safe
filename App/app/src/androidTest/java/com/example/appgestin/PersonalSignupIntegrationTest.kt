package com.example.appgestin

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.util.UUID

@RunWith(AndroidJUnit4::class)
class PersonalSignupIntegrationTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test fun anyoneCanRegisterAndReturnWithTheirPassword() {
        val email = InstrumentationRegistry.getArguments().getString("safePersonalTestEmail").orEmpty()
        assumeTrue(email.isNotBlank())
        val password = UUID.randomUUID().toString()

        compose.onNodeWithText("Crear cuenta").performScrollTo().performClick()
        compose.onNodeWithText("Crea tu cuenta").assertIsDisplayed()
        fill("Correo electrónico", email)
        fill("Contraseña", password)
        fill("Confirma tu contraseña", password)
        compose.onNodeWithText("Crear cuenta").performScrollTo().performClick()
        awaitText("Hacer mi check-in")
        compose.onNodeWithText("Datos de salud").assertDoesNotExist()

        compose.onNodeWithText("Hacer mi check-in").performClick()
        compose.onNodeWithText("Finalizar").performScrollTo().performClick()
        compose.onNodeWithText("Actividad completada. Las respuestas se descartaron.").assertIsDisplayed()

        compose.onNodeWithText("Perfil").performClick()
        compose.onNodeWithText("Cuenta personal").assertIsDisplayed()
        compose.onNodeWithText("Cerrar sesión").performScrollTo().performClick()
        awaitText("Crear cuenta")
        fill("Correo electrónico", email)
        fill("Contraseña", password)
        compose.onNode(hasText("Iniciar sesión") and hasClickAction())
            .performScrollTo().performClick()
        awaitText("Hacer mi check-in")

        compose.onNodeWithText("Perfil").performClick()
        compose.onNodeWithText("Cerrar sesión").performScrollTo().performClick()
        awaitText("Crear cuenta")
    }

    private fun fill(label: String, value: String) {
        compose.onNode(hasSetTextAction() and hasText(label)).performScrollTo().performTextReplacement(value)
    }

    private fun awaitText(text: String) {
        compose.waitUntil(timeoutMillis = 20_000) { compose.onAllNodesWithText(text).fetchSemanticsNodes().isNotEmpty() }
    }
}
