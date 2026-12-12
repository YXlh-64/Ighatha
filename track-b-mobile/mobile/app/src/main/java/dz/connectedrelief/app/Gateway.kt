package dz.connectedrelief.app

import android.net.ConnectivityManager
import dz.connectedrelief.protocol.*
import java.net.URL
import javax.net.ssl.HttpsURLConnection
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

/** Optional Part A hand-off. Only signed events and scoped cursors leave the device. */
class Gateway(private val repo: Repository) {
    private var offset = 0
    private val syncLock = Mutex()

    private class Rejected(val status: Int, val retryAfter: Long?) : Exception()

    private fun post(base: String, path: String, data: ByteArray): Fields {
        val connection =
            URL(base.trimEnd('/') + "/api/v1/mesh/" + path).openConnection() as HttpsURLConnection
        try {
            connection.connectTimeout = 7000
            // The hosted API can be starting up when a relay first regains internet.
            connection.readTimeout = 75000
            connection.instanceFollowRedirects = false
            connection.requestMethod = "POST"
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/cbor")
            connection.setFixedLengthStreamingMode(data.size)
            connection.outputStream.use { it.write(data) }
            if (connection.responseCode !in 200..299) throw Rejected(connection.responseCode, connection.getHeaderField("Retry-After")?.toLongOrNull())
            val bytes = connection.inputStream.use { it.bounded(70000) }
            return Cbor.decode(bytes, 70000)
        } finally {
            connection.disconnect()
        }
    }

    suspend fun sync(base: String) = syncLock.withLock {
        if (base.isNotEmpty() && base == repo.gatewayUrl) syncOnce(base)
    }

    private suspend fun syncOnce(base: String) =
        withContext(Dispatchers.IO) {
            require(URL(base).protocol == "https")
            for (p in repo.store.uploads(nowSeconds())) {
                try {
                    val result = post(base, "events", p.raw)
                    result.exact(0, 1, 2, 3)
                    require(result.num(0) in 0L..1L)
                    require(
                        result.bytes(1, 16).hex() == p.id && result.bytes(2, 32).hex() == p.digest
                    )
                    val receipt = result.bytes(3)
                    if (p.kind <= Kind.CANCEL.ordinal) {
                        val e = Event.verify(receipt, repo.trust(), nowSeconds())
                        require(
                            e.kind == Kind.RECEIPT && e.matches(repo.parsed(p)) && repo.trust().bySigner(e.author)?.role == 0
                        )
                        repo.receive(receipt, e.hops)
                        repo.store.uploaded(e.id)
                    }
                    repo.store.uploaded(p.id)
                } catch (e: Rejected) {
                    // A proxy can return 400 for its HTTPS configuration before it checks the packet.
                    if (e.status in listOf(409, 413, 422)) {
                        repo.store.rejectUpload(p.id)
                        repo.prefs.edit().putBoolean("gatewayRejected", true).apply()
                    } else {
                        defer(p, e.retryAfter)
                        if (e.status != 425) throw e
                    }
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    defer(p, null)
                    throw e
                }
            }
            val keys = repo.store.subscriptions(nowSeconds(), offset)
            offset = if (keys.size == 32) offset + 32 else 0
            if (keys.isNotEmpty()) {
                val cursorName = "cursor/" + Crypto.hash(base.toByteArray()).hex() + "/"
                val entries =
                    keys.map { key ->
                        mapOf(
                            0 to key.substringBefore('.').unhex(),
                            1 to key.substringAfter('.').unhex(),
                            2 to (repo.store.secret(cursorName + key) ?: ByteArray(0)),
                        )
                    }
                val result = try {
                    post(base, "updates", Cbor.encode(mapOf(0 to entries)))
                } catch (e: Rejected) {
                    // Restoring the server or rotating its cursor key can invalidate saved tokens.
                    if (e.status == 422 && entries.any { (it[2] as ByteArray).isNotEmpty() }) {
                        for (key in keys) repo.store.removeSecret(cursorName + key)
                    }
                    throw e
                }
                result.exact(0, 1)
                val updates = result.items(0)
                require(updates.size <= 32)
                for (raw in updates) {
                    val e = Event.verify(raw as ByteArray, repo.trust(), nowSeconds())
                    require(!e.source && e.incidentKey in keys)
                    repo.receive(raw, e.hops)
                    repo.store.uploaded(e.id)
                }
                for (entry in result.items(1)) {
                    val r = entry.fields()
                    r.exact(0, 1, 2)
                    val key = r.bytes(0, 32).hex() + "." + r.bytes(1, 16).hex()
                    require(key in keys && r.bytes(2).size <= 64)
                    repo.store.secret(Secret(cursorName + key, r.bytes(2)))
                }
            }
            // Only a completed HTTPS call establishes last sync.
            if (keys.isNotEmpty()) {
                val time = nowSeconds()
                repo.prefs.edit().putLong("lastSync", time).apply()
                repo.mesh.update { it.copy(sync = time) }
            }
        }

    private suspend fun defer(packet: Packet, retryAfter: Long?) {
        val ceiling = minOf(300L, 2L shl packet.uploadAttempts.coerceIn(0, 8))
        val delay = kotlin.random.Random.nextLong(ceiling / 2, ceiling + 1)
        repo.store.retryUpload(packet.id, nowSeconds() + maxOf(delay, (retryAfter ?: 0).coerceIn(0, 86400)))
    }

    suspend fun loop() {
        val manager = repo.app.getSystemService(ConnectivityManager::class.java)
        val wake = repo.gatewayWake
        val callback =
            object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: android.net.Network) {
                    wake.trySend(Unit)
                }
            }
        val registered = runCatching { manager.registerDefaultNetworkCallback(callback) }.isSuccess
        var retry = 5000L
        try {
            while (currentCoroutineContext().isActive) {
                val base = repo.gatewayUrl
                var wait = 5000L
                if (
                    base.isNotEmpty() &&
                        manager.activeNetwork != null
                ) {
                    try {
                        sync(base)
                        retry = 5000
                        wait = 20000
                    } catch (e: CancellationException) {
                        throw e
                    } catch (_: Exception) {
                        wait = retry
                        retry = minOf(300000, retry * 2)
                    }
                }
                withTimeoutOrNull(wait) { wake.receive() }
            }
        } finally {
            if (registered) runCatching { manager.unregisterNetworkCallback(callback) }
        }
    }
}

fun java.io.InputStream.bounded(limit: Int): ByteArray {
    val out = java.io.ByteArrayOutputStream()
    val buf = ByteArray(minOf(limit + 1, 4096))
    while (true) {
        val n = read(buf)
        if (n < 0) break
        require(out.size() + n <= limit)
        out.write(buf, 0, n)
    }
    return out.toByteArray()
}
