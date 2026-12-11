package dz.connectedrelief.app

import android.Manifest.permission.*
import android.annotation.SuppressLint
import android.app.*
import android.bluetooth.BluetoothManager
import android.content.*
import android.content.pm.PackageManager
import android.os.*
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailability
import com.google.android.gms.nearby.Nearby
import com.google.android.gms.nearby.connection.*
import dz.connectedrelief.protocol.*
import kotlin.random.Random
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.update

fun radioPermissions(): Array<String> =
    buildList {
            if (Build.VERSION.SDK_INT >= 31)
                addAll(listOf(BLUETOOTH_SCAN, BLUETOOTH_CONNECT, BLUETOOTH_ADVERTISE))
            if (Build.VERSION.SDK_INT >= 33) add(NEARBY_WIFI_DEVICES)
            else {
                add(ACCESS_COARSE_LOCATION)
                if (Build.VERSION.SDK_INT >= 29) add(ACCESS_FINE_LOCATION)
            }
        }
        .toTypedArray()

@SuppressLint("MissingPermission")
class RelayService : Service() {
    private val repo
        get() = (application as ReliefApp).repo

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val client by lazy { Nearby.getConnectionsClient(this) }
    private val local = newId().hex()
    private val strategy = Strategy.P2P_CLUSTER
    private val serviceId = "dz.connectedrelief.mesh.v1"
    private val now
        get() = SystemClock.elapsedRealtime()

    private val peers = mutableMapOf<String, Link>()
    private val found = mutableMapOf<String, String>()
    private val connecting = mutableMapOf<String, Long>()
    private val retries = mutableMapOf<String, Pair<Int, Long>>()
    private val global = Bucket(32.0, 120.0, SystemClock.elapsedRealtime())
    private val attempts = Bucket(8.0, 30.0, SystemClock.elapsedRealtime())
    private var advertising = false
    private var discovering = false
    private var advRetry = 0L
    private var scanRetry = 0L
    private var started = false
    private var closed = false
    private var sweep = 0L

    private class Link(val inbox: Channel<ByteArray>, val job: Job)

    private val spool =
        object : Spool {
            override suspend fun page(offset: Int) =
                repo.store.inventory(nowSeconds(), offset).map {
                    Offer(it.id, it.digest, it.priority)
                }

            override suspend fun known(id: String) = repo.store.digest(id)

            override suspend fun load(id: String) =
                repo.store.offer(id, nowSeconds())?.let { Transfer(it.raw, it.hops, it.digest) }

            override suspend fun commit(raw: ByteArray, hops: Int) = repo.receive(raw, hops)

            override suspend fun reported(id: String) = repo.report(id)
        }

    override fun attachBaseContext(base: Context) = super.attachBaseContext(localizedContext(base))

    override fun onBind(intent: Intent?) = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == "stop") {
            repo.prefs.edit().putBoolean("relay", false).apply()
            stopSelf()
            return START_NOT_STICKY
        }
        if (!repo.prefs.getBoolean("relay", false)) {
            stopSelf()
            return START_NOT_STICKY
        }
        try {
            val manager = getSystemService(NotificationManager::class.java)
            manager.createNotificationChannel(
                NotificationChannel(
                    "relay",
                    getString(R.string.channel),
                    NotificationManager.IMPORTANCE_LOW,
                )
            )
            val stop =
                PendingIntent.getService(
                    this,
                    1,
                    Intent(this, RelayService::class.java).setAction("stop"),
                    PendingIntent.FLAG_IMMUTABLE,
                )
            val open =
                PendingIntent.getActivity(
                    this,
                    2,
                    Intent(this, MainActivity::class.java),
                    PendingIntent.FLAG_IMMUTABLE,
                )
            startForeground(
                41,
                Notification.Builder(this, "relay")
                    .setSmallIcon(R.drawable.radio_notification)
                    .setContentTitle(getString(R.string.app_name))
                    .setContentText(getString(R.string.relaying))
                    .setOngoing(true)
                    .setContentIntent(open)
                    .addAction(
                        Notification.Action.Builder(null, getString(R.string.stop), stop).build()
                    )
                    .build(),
            )
        } catch (_: RuntimeException) {
            fault("permission")
            stopSelf()
            return START_NOT_STICKY
        }
        if (!started) {
            started = true
            scope.launch { Gateway(repo).loop() }
            scope.launch {
                while (isActive) {
                    try {
                        radioTick()
                    } catch (e: CancellationException) {
                        throw e
                    } catch (_: SecurityException) {
                        fault("permission")
                        stopSelf()
                        break
                    } catch (_: Exception) {
                        fault("retry")
                    }
                    delay(1500)
                }
            }
        }
        return START_STICKY
    }

    private fun fault(code: String) {
        repo.mesh.update { it.copy(fault = code) }
    }

    private suspend fun radioTick() {
        if (
            radioPermissions().any { checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED }
        ) {
            fault("permission")
            stopSelf()
            return
        }
        if (now >= sweep) {
            repo.prune()
            sweep = now + 300000
        }
        if (
            GoogleApiAvailability.getInstance().isGooglePlayServicesAvailable(this) !=
                ConnectionResult.SUCCESS
        ) {
            fault("gms")
            return
        }
        if (getSystemService(BluetoothManager::class.java)?.adapter?.isEnabled != true) {
            if (advertising || discovering || peers.isNotEmpty()) stopRadio()
            fault("radio")
            return
        }
        val options = AdvertisingOptions.Builder().setStrategy(strategy).build()
        if (!advertising && now >= advRetry) {
            advertising = true
            client.startAdvertising(local, serviceId, lifecycle, options).addOnFailureListener {
                advertising = false
                advRetry = now + 8000
                fault("retry")
            }
        }
        val battery =
            getSystemService(BatteryManager::class.java)
                .getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        val scanWindow = if (battery in 0..15) now % 60000 < 20000 else true
        if (!scanWindow && discovering) {
            client.stopDiscovery()
            discovering = false
        }
        if (scanWindow && !discovering && now >= scanRetry) {
            discovering = true
            client
                .startDiscovery(
                    serviceId,
                    discovery,
                    DiscoveryOptions.Builder().setStrategy(strategy).build(),
                )
                .addOnFailureListener {
                    discovering = false
                    scanRetry = now + 8000
                    fault("retry")
                }
        }
        val timeout = connecting.filterValues { now - it > 10000 }.keys.toList()
        timeout.forEach { drop(it) }
        for ((id, name) in found.toMap()) {
            if (
                local >= name ||
                    id in peers ||
                    id in connecting ||
                    peers.size + connecting.size >= 3
            )
                continue
            if ((retries[id]?.second ?: 0) > now) continue
            if (!attempts.take(now)) break
            connecting[id] = now
            client.requestConnection(local, id, lifecycle).addOnFailureListener {
                if (id !in peers) backoff(id)
            }
        }
        repo.mesh.update {
            it.copy(
                active = advertising,
                peers = peers.size,
                fault = if (advertising && (discovering || !scanWindow)) "" else "retry",
            )
        }
    }

    private val discovery =
        object : EndpointDiscoveryCallback() {
            override fun onEndpointFound(id: String, info: DiscoveredEndpointInfo) {
                if (!closed && info.endpointName.matches(Regex("[0-9a-f]{32}")) && found.size < 48)
                    found[id] = info.endpointName
            }

            override fun onEndpointLost(id: String) {
                found.remove(id)
                retries.remove(id)
            }
        }
    private val lifecycle =
        object : ConnectionLifecycleCallback() {
            override fun onConnectionInitiated(id: String, info: ConnectionInfo) {
                val valid =
                    info.endpointName.matches(Regex("[0-9a-f]{32}")) &&
                        (if (info.isIncomingConnection) info.endpointName < local
                        else local < info.endpointName)
                if (
                    closed ||
                        !valid ||
                        (info.isIncomingConnection && !attempts.take(now)) ||
                        id in peers ||
                        (id !in connecting && peers.size + connecting.size >= 3)
                ) {
                    client.rejectConnection(id)
                    return
                }
                connecting[id] = now
                client.acceptConnection(id, payloads).addOnFailureListener { backoff(id) }
            }

            override fun onConnectionResult(id: String, res: ConnectionResolution) {
                if (closed) return
                if (!res.status.isSuccess) {
                    backoff(id)
                    return
                }
                if (id !in connecting || peers.size >= 3 || id in peers) {
                    drop(id)
                    return
                }
                connecting.remove(id)
                retries.remove(id)
                val frames = Channel<ByteArray>(32)
                val job =
                    scope.launch(start = CoroutineStart.LAZY) {
                        val exchange =
                            Exchange(
                                spool,
                                { now },
                                { bytes ->
                                    client
                                        .sendPayload(id, Payload.fromBytes(bytes))
                                        .addOnFailureListener { if (id in peers) drop(id) }
                                },
                                { global.take(now) },
                            )
                        try {
                            exchange.start()
                            var version = repo.changed.value
                            while (isActive) {
                                val data = withTimeoutOrNull(400) { frames.receive() }
                                if (data != null) exchange.receive(data)
                                val current = repo.changed.value
                                exchange.tick(current != version)
                                version = current
                            }
                        } catch (cancel: CancellationException) {
                            throw cancel
                        } catch (_: Exception) {
                            drop(id)
                        }
                    }
                peers[id] = Link(frames, job)
                job.start()
                repo.mesh.update { it.copy(peers = peers.size) }
            }

            override fun onDisconnected(id: String) {
                release(id)
                backoff(id)
            }
        }
    private val payloads =
        object : PayloadCallback() {
            override fun onPayloadReceived(id: String, payload: Payload) {
                val link = peers[id] ?: return
                if (payload.type != Payload.Type.BYTES) {
                    drop(id)
                    return
                }
                val b = payload.asBytes()
                if (b == null || b.size !in 5..4096 || !link.inbox.trySend(b).isSuccess) drop(id)
            }

            override fun onPayloadTransferUpdate(id: String, update: PayloadTransferUpdate) = Unit
        }

    private fun release(id: String) {
        peers.remove(id)?.let {
            it.job.cancel()
            it.inbox.close()
        }
        connecting.remove(id)
        repo.mesh.update { it.copy(peers = peers.size) }
    }

    private fun backoff(id: String) {
        connecting.remove(id)
        if (id !in found) return
        val count = minOf(5, (retries[id]?.first ?: 0) + 1)
        retries[id] = count to (now + minOf(60000, (1000L shl count) + Random.nextLong(1500)))
    }

    private fun drop(id: String) {
        release(id)
        backoff(id)
        runCatching { client.disconnectFromEndpoint(id) }
    }

    private fun stopRadio() {
        peers.keys.toList().forEach(::release)
        connecting.clear()
        found.clear()
        retries.clear()
        runCatching {
            client.stopDiscovery()
            client.stopAdvertising()
            client.stopAllEndpoints()
        }
        discovering = false
        advertising = false
        repo.mesh.update { it.copy(active = false, peers = 0) }
    }

    override fun onDestroy() {
        closed = true
        scope.cancel()
        stopRadio()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }
}
