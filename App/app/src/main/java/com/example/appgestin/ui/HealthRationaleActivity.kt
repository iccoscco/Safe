package com.example.appgestin.ui

import android.app.Activity
import android.os.Bundle
import android.widget.TextView

/** Shown from Health Connect when the user asks why these permissions are needed. */
class HealthRationaleActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(TextView(this).apply {
            textSize = 18f
            setPadding(36, 64, 36, 36)
            text = "Safe usa Health Connect cuando eliges sincronizar o activas la sincronización automática. " +
                "Lee pasos, duración del sueño y frecuencia cardiaca, los resume en bloques " +
                "y los envía al servidor del estudio con tu código seudónimo. " +
                "No lee rutas, coordenadas ni nombres de aplicaciones. " +
                "Puedes desactivar la sincronización automática en Safe y revocar los permisos en Health Connect. " +
                "La app no ofrece diagnósticos; el equipo autorizado revisa los resultados."
        })
    }
}
