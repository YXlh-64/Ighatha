package dz.connectedrelief.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.*
import android.os.Bundle
import android.os.Looper
import dz.connectedrelief.protocol.*
import kotlin.coroutines.resume
import kotlin.math.roundToInt
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull

@SuppressLint("MissingPermission")
suspend fun locate(context: Context): Pair<Fix, Boolean>? {
    val manager = context.getSystemService(LocationManager::class.java)
    val precise =
        context.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED
    val providers =
        manager.getProviders(true).filter {
            it == LocationManager.NETWORK_PROVIDER ||
                (precise && it == LocationManager.GPS_PROVIDER)
        }
    if (providers.isEmpty()) return null
    fun fix(loc: Location) =
        Fix(
            (loc.latitude * 1e6).roundToInt(),
            (loc.longitude * 1e6).roundToInt(),
            loc.accuracy.roundToInt().coerceAtLeast(0),
            loc.time / 1000,
        )
    val live =
        withTimeoutOrNull(12000) {
            suspendCancellableCoroutine<Location> { cont ->
                val listener =
                    object : LocationListener {
                        override fun onLocationChanged(loc: Location) {
                            if (cont.isActive) {
                                manager.removeUpdates(this)
                                cont.resume(loc)
                            }
                        }

                        override fun onStatusChanged(
                            provider: String?,
                            status: Int,
                            extras: Bundle?,
                        ) = Unit

                        override fun onProviderEnabled(provider: String) = Unit

                        override fun onProviderDisabled(provider: String) = Unit
                    }
                cont.invokeOnCancellation { manager.removeUpdates(listener) }
                for (provider in providers) manager.requestLocationUpdates(
                    provider,
                    0,
                    0f,
                    listener,
                    Looper.getMainLooper(),
                )
            }
        }
    return if (live != null) fix(live) to (nowSeconds() - live.time / 1000 > 60)
    else
        providers
            .mapNotNull { manager.getLastKnownLocation(it) }
            .maxByOrNull { it.time }
            ?.let { fix(it) to true }
}
