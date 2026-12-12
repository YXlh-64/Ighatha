package dz.connectedrelief.app

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build

internal const val DELIVERY_CHANNEL = "delivery_receipts"

internal fun notifyDestinationConfirmed(app: Context, key: String, gateway: Boolean) {
    val ctx = localizedContext(app)
    val manager = ctx.getSystemService(NotificationManager::class.java)
    if (!manager.areNotificationsEnabled() || (Build.VERSION.SDK_INT >= 33 &&
            ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)) return
    manager.createNotificationChannel(NotificationChannel(
        DELIVERY_CHANNEL, ctx.getString(R.string.receipt_channel), NotificationManager.IMPORTANCE_DEFAULT,
    ))
    val open = Intent(ctx, MainActivity::class.java).setData(Uri.fromParts("relief-receipt", key, null))
    val notice = Notification.Builder(ctx, DELIVERY_CHANNEL)
        .setSmallIcon(R.drawable.radio_notification)
        .setContentTitle(ctx.getString(R.string.receipt_title))
        .setContentText(ctx.getString(if (gateway) R.string.platform_received else R.string.receipt_message))
        .setVisibility(Notification.VISIBILITY_SECRET)
        .setContentIntent(PendingIntent.getActivity(ctx, 0, open, PendingIntent.FLAG_IMMUTABLE))
        .setOnlyAlertOnce(true)
        .setAutoCancel(true)
        .build()
    try {
        manager.notify(key, 1, notice)
    } catch (_: SecurityException) {
        // Notification permission can change after the receipt is committed.
    }
}
