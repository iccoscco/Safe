package com.example.appgestin.model

import java.time.OffsetDateTime
import java.util.Date

private fun parseApiTime(value: String): Long? =
    runCatching { OffsetDateTime.parse(value).toInstant().toEpochMilli() }.getOrNull()

fun EmaPrompt.isAvailable(at: Date = Date()): Boolean {
    if (instrument != "EMA_DAILY") return false
    val starts = parseApiTime(scheduledAt) ?: return false
    val ends = parseApiTime(expiresAt) ?: return false
    return at.time >= starts && at.time < ends
}

internal fun EmaPrompt.notificationDelay(now: Long): Long? {
    if (instrument != "EMA_DAILY" || status != "scheduled") return null
    val starts = parseApiTime(scheduledAt) ?: return null
    val ends = parseApiTime(expiresAt) ?: return null
    if (starts >= ends || now >= ends) return null
    return (starts - now).coerceAtLeast(0)
}
