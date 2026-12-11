package dz.connectedrelief.app

import android.Manifest.permission.*
import android.annotation.SuppressLint
import android.app.*
import android.content.*
import android.content.pm.PackageManager
import android.os.*
import dz.connectedrelief.protocol.*
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.update

fun radioPermissions(): Array<String> =
    buildList {
            if (Build.VERSION.SDK_INT >= 33) add(NEARBY_WIFI_DEVICES)
            else {
                add(ACCESS_COARSE_LOCATION)
                add(ACCESS_FINE_LOCATION)
            }
        }
        .toTypedArray()

@SuppressLint("MissingPermission")
class RelayService : Service() {
    private val repo
        get() = (application as ReliefApp).repo

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val transport: MeshTransport by lazy { WifiDirectTransport(this, scope) }
    private val now
        get() = SystemClock.elapsedRealtime()

    private val peers = mutableMapOf<String, Link>()
    private val global = Bucket(32.0, 120.0, SystemClock.elapsedRealtime())
    private var transportStarted = false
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

    private val transportListener =
        object : MeshTransportListener {
            override fun onPeerConnected(peerId: String) {
                if (closed) return
                if (peerId in peers || peers.size >= WifiDirectTransport.MAX_PEERS) {
                    drop(peerId)
                    return
                }
                val frames = Channel<ByteArray>(32)
                val job =
                    scope.launch(start = CoroutineStart.LAZY) {
                        val exchange =
                            Exchange(
                                spool,
                                { now },
                                { bytes ->
                                    if (!transport.send(peerId, bytes) && peerId in peers) {
                                        drop(peerId)
                                    }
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
                            drop(peerId)
                        }
                    }
                peers[peerId] = Link(frames, job)
                job.start()
                repo.mesh.update { it.copy(peers = peers.size) }
            }

            override fun onPeerDisconnected(peerId: String) {
                release(peerId)
            }

            override fun onBytesReceived(peerId: String, bytes: ByteArray) {
                val link = peers[peerId] ?: return
                if (
                    bytes.size !in MIN_FRAME_SIZE..MAX_FRAME_SIZE ||
                        !link.inbox.trySend(bytes).isSuccess
                ) {
                    drop(peerId)
                }
            }

            override fun onStateChanged(active: Boolean, fault: String) {
                repo.mesh.update { it.copy(active = active, peers = peers.size, fault = fault) }
            }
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
        if (!transport.isRadioAvailable()) {
            if (transportStarted || peers.isNotEmpty()) stopRadio()
            fault("radio")
            return
        }
        val battery =
            getSystemService(BatteryManager::class.java)
                .getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY)
        val scanWindow = if (battery in 0..15) now % 60000 < 20000 else true
        transport.setDiscoveryEnabled(scanWindow)
        if (!transportStarted) {
            transportStarted = true
            transport.start(transportListener)
        } else {
            transport.tick()
        }
    }

    private fun release(id: String) {
        peers.remove(id)?.let {
            it.job.cancel()
            it.inbox.close()
        }
        repo.mesh.update { it.copy(peers = peers.size) }
    }

    private fun drop(id: String) {
        release(id)
        transport.disconnect(id)
    }

    private fun stopRadio() {
        peers.keys.toList().forEach(::release)
        if (transportStarted) {
            transportStarted = false
            runCatching { transport.stop() }
        }
        repo.mesh.update { it.copy(active = false, peers = 0) }
    }

    override fun onDestroy() {
        closed = true
        stopRadio()
        scope.cancel()
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }
}
