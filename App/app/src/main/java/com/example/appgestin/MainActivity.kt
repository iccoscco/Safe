package com.example.appgestin

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.lifecycle.lifecycleScope
import com.example.appgestin.controller.GstiController
import com.example.appgestin.model.StudyBackground
import com.example.appgestin.ui.GstiView
import com.example.appgestin.ui.theme.AppGestiónTheme
import java.util.UUID

class MainActivity : ComponentActivity() {
    private lateinit var controller: GstiController

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        controller = GstiController(applicationContext, lifecycleScope)
        handleReminder(intent)
        setContent {
            AppGestiónTheme {
                GstiView(controller.state, controller)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleReminder(intent)
    }

    override fun onResume() {
        super.onResume()
        controller.refreshBackgroundSettings()
    }

    private fun handleReminder(intent: Intent) {
        if (intent.action != StudyBackground.OPEN_PROMPT) return
        val id = intent.getStringExtra(StudyBackground.PROMPT_ID) ?: return
        intent.removeExtra(StudyBackground.PROMPT_ID)
        val validId = runCatching { UUID.fromString(id).toString() }.getOrNull() ?: return
        controller.openReminder(validId)
    }
}
