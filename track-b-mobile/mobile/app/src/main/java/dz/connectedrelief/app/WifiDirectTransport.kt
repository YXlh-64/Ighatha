package dz.connectedrelief.app

import android.annotation.SuppressLint
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.wifi.WifiManager
import android.net.wifi.WpsInfo
import android.net.wifi.p2p.WifiP2pConfig
import android.net.wifi.p2p.WifiP2pDevice
import android.net.wifi.p2p.WifiP2pDeviceList
import android.net.wifi.p2p.WifiP2pGroup
import android.net.wifi.p2p.WifiP2pInfo
import android.net.wifi.p2p.WifiP2pManager
import android.net.wifi.p2p.nsd.WifiP2pDnsSdServiceInfo
import android.net.wifi.p2p.nsd.WifiP2pDnsSdServiceRequest
import android.os.Build
import android.os.Looper
import android.os.SystemClock
import dz.connectedrelief.protocol.Bucket
import dz.connectedrelief.protocol.hex
import dz.connectedrelief.protocol.newId
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.random.Random
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * Native Android Wi-Fi Direct (Wi-Fi P2P) + TCP socket implementation of [MeshTransport].
 *
 * Uses [WifiP2pManager] DNS-SD service discovery (`_connectedrelief._tcp`) alongside standard
 * `discoverPeers()` / `requestPeers()` to find compatible nearby phones, negotiates Wi-Fi Direct
 * groups without fixing the Group Owner role, and transfers length-framed CBOR protocol frames
 * over TCP sockets.
 */
@SuppressLint("MissingPermission")
class WifiDirectTransport(
    private val context: Context,
    private val scope: CoroutineScope,
    private val localNodeId: String = newId().hex(),
    private val tcpPort: Int = DEFAULT_TCP_PORT,
    private val maxPeers: Int = MAX_PEERS,
    private val clock: () -> Long = { SystemClock.elapsedRealtime() },
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val callbackDispatcher: CoroutineDispatcher = Dispatchers.Main.immediate,
) : MeshTransport {

    companion object {
        const val SERVICE_TYPE = "_connectedrelief._tcp"
        const val SERVICE_INSTANCE_PREFIX = "cr-"
        const val SERVICE_VERSION = "1"
        const val MAX_PEERS = 3
        private const val MAX_FOUND_PEERS = 48
        private const val CONNECT_TIMEOUT_MS = 25_000L
        private const val DISCOVERY_REFRESH_MS = 30_000L
        private const val SERVICE_DISCOVERY_INTERVAL_MS = 15_000L
        private const val RETRY_BACKOFF_MS = 8_000L
        private const val PASSIVE_CONNECT_FALLBACK_MS = 12_000L
        private const val EMPTY_GROUP_INITIAL_GRACE_MS = 15_000L
        private const val EMPTY_GROUP_AFTER_DISCONNECT_GRACE_MS = 4_000L
        private const val COMPATIBLE_STALE_MS = 90_000L
        private val NODE_ID_REGEX = Regex("[0-9a-f]{32}")
        private val CLIENT_CONNECT_RETRY_DELAYS_MS = longArrayOf(0L, 400L, 1_000L, 2_000L)
    }

    private data class CompatiblePeer(
        val nodeId: String,
        val port: Int,
        val firstSeen: Long,
        var lastSeen: Long,
    )

    private val appContext = context.applicationContext
    private val wifiManager = appContext.getSystemService(WifiManager::class.java)
    private val p2pManager =
        appContext.getSystemService(Context.WIFI_P2P_SERVICE) as? WifiP2pManager

    private var channel: WifiP2pManager.Channel? = null
    private var listener: MeshTransportListener? = null
    private var started = false
    private var receiverRegistered = false
    private var p2pEnabled = true
    private var discoveryEnabled = true

    private var localServiceRegistered = false
    private var serviceRequestAdded = false
    private var dnsSdListenersSet = false
    private var p2pDiscovering = false
    private var lastPeerDiscoveryAt = 0L
    private var lastServiceDiscoveryAt = 0L
    private var scanRetryAt = 0L
    private var serviceRetryAt = 0L
    private var localServiceRetryAt = 0L
    private var channelRetryAt = 0L

    private var groupFormed = false
    private var isGroupOwner = false
    private var groupOwnerAddress: InetAddress? = null
    private var groupOwnerDeviceAddress: String? = null
    private var groupFormedAt = 0L
    private var hadTcpClientInGroup = false
    private var lastClientDisconnectedAt = 0L
    private var groupClientCount = 0

    private var connectingAddress: String? = null
    private var lastConnectingAddress: String? = null
    private var connectingStartedAt = 0L

    private var clientConnectJob: Job? = null
    private var tcpServer: TcpPeerServer? = null

    private val p2pDevices = linkedMapOf<String, WifiP2pDevice>()
    private val compatiblePeers = linkedMapOf<String, CompatiblePeer>()
    private val activeLinks = linkedMapOf<String, TcpPeerConnection>()
    private val retries = mutableMapOf<String, Pair<Int, Long>>()
    private val attempts = Bucket(8.0, 30.0, clock())

    private val _discoveredPeers = MutableStateFlow<List<TransportPeer>>(emptyList())
    override val discoveredPeers: StateFlow<List<TransportPeer>> = _discoveredPeers.asStateFlow()

    private val receiver =
        object : BroadcastReceiver() {
            override fun onReceive(context: Context, intent: Intent) {
                if (!started) return
                when (intent.action) {
                    WifiP2pManager.WIFI_P2P_STATE_CHANGED_ACTION -> {
                        val state =
                            intent.getIntExtra(
                                WifiP2pManager.EXTRA_WIFI_STATE,
                                WifiP2pManager.WIFI_P2P_STATE_DISABLED,
                            )
                        p2pEnabled = (state == WifiP2pManager.WIFI_P2P_STATE_ENABLED)
                        if (!p2pEnabled) {
                            teardownActiveRadio()
                            listener?.onStateChanged(false, "radio")
                        } else {
                            tick()
                        }
                    }
                    WifiManager.WIFI_STATE_CHANGED_ACTION -> {
                        val state =
                            intent.getIntExtra(
                                WifiManager.EXTRA_WIFI_STATE,
                                WifiManager.WIFI_STATE_UNKNOWN,
                            )
                        if (
                            state == WifiManager.WIFI_STATE_DISABLED ||
                                state == WifiManager.WIFI_STATE_DISABLING
                        ) {
                            teardownActiveRadio()
                            listener?.onStateChanged(false, "radio")
                        } else if (state == WifiManager.WIFI_STATE_ENABLED) {
                            tick()
                        }
                    }
                    WifiP2pManager.WIFI_P2P_DISCOVERY_CHANGED_ACTION -> {
                        val state =
                            intent.getIntExtra(
                                WifiP2pManager.EXTRA_DISCOVERY_STATE,
                                WifiP2pManager.WIFI_P2P_DISCOVERY_STOPPED,
                            )
                        p2pDiscovering = (state == WifiP2pManager.WIFI_P2P_DISCOVERY_STARTED)
                    }
                    WifiP2pManager.WIFI_P2P_PEERS_CHANGED_ACTION -> {
                        val mgr = p2pManager ?: return
                        val ch = channel ?: return
                        runCatching {
                            mgr.requestPeers(ch) { list: WifiP2pDeviceList? ->
                                handlePeersList(list?.deviceList ?: emptyList())
                            }
                        }
                    }
                    WifiP2pManager.WIFI_P2P_CONNECTION_CHANGED_ACTION -> {
                        val mgr = p2pManager ?: return
                        val ch = channel ?: return
                        runCatching {
                            mgr.requestConnectionInfo(ch) { info -> handleConnectionInfo(info) }
                            mgr.requestGroupInfo(ch) { group -> handleGroupInfo(group) }
                        }
                    }
                    WifiP2pManager.WIFI_P2P_THIS_DEVICE_CHANGED_ACTION -> Unit
                }
            }
        }

    override fun isRadioAvailable(): Boolean =
        p2pManager != null && wifiManager?.isWifiEnabled == true && (!started || p2pEnabled)

    override fun start(listener: MeshTransportListener) {
        this.listener = listener
        if (started) return
        started = true
        p2pEnabled = wifiManager?.isWifiEnabled == true
        registerP2pReceiver()
        if (!isRadioAvailable()) {
            listener.onStateChanged(false, "radio")
            return
        }
        ensureChannel()
        tick()
    }

    override fun stop() {
        if (!started && channel == null && !receiverRegistered) return
        started = false
        teardownActiveRadio()
        unregisterP2pReceiver()
        val mgr = p2pManager
        val ch = channel
        if (mgr != null && ch != null) {
            runCatching { mgr.clearServiceRequests(ch, null) }
            runCatching { mgr.clearLocalServices(ch, null) }
            if (Build.VERSION.SDK_INT >= 27) {
                runCatching { ch.close() }
            }
        }
        channel = null
        localServiceRegistered = false
        serviceRequestAdded = false
        dnsSdListenersSet = false
        p2pEnabled = true
        p2pDevices.clear()
        compatiblePeers.clear()
        retries.clear()
        _discoveredPeers.value = emptyList()
        listener?.onPeersChanged(emptyList())
        listener?.onStateChanged(false, "")
        listener = null
    }

    override fun setDiscoveryEnabled(enabled: Boolean) {
        if (discoveryEnabled == enabled) return
        discoveryEnabled = enabled
        if (!enabled && p2pDiscovering) {
            val mgr = p2pManager
            val ch = channel
            if (mgr != null && ch != null) {
                runCatching { mgr.stopPeerDiscovery(ch, null) }
            }
            p2pDiscovering = false
        }
    }

    override fun tick() {
        if (!started) return
        val now = clock()
        if (!isRadioAvailable()) {
            teardownActiveRadio()
            listener?.onStateChanged(false, "radio")
            return
        }
        val mgr = p2pManager ?: return
        val ch = ensureChannel() ?: run {
            listener?.onStateChanged(false, "retry")
            return
        }

        ensureLocalServiceAndRequest(mgr, ch, now)

        val currentConnecting = connectingAddress
        if (currentConnecting != null && now - connectingStartedAt > CONNECT_TIMEOUT_MS) {
            runCatching { mgr.cancelConnect(ch, null) }
            connectingAddress = null
            backoff(currentConnecting)
        }

        // Tear down an empty Group Owner group so this relay can cleanly connect to the next hop.
        if (groupFormed && isGroupOwner && activeLinks.isEmpty() && groupClientCount == 0) {
            val emptyTooLong =
                if (hadTcpClientInGroup) {
                    lastClientDisconnectedAt > 0L &&
                        now - lastClientDisconnectedAt >= EMPTY_GROUP_AFTER_DISCONNECT_GRACE_MS
                } else {
                    now - groupFormedAt >= EMPTY_GROUP_INITIAL_GRACE_MS
                }
            if (emptyTooLong) {
                handleGroupDissolved(requestRemoveGroup = true)
            }
        }

        pruneStaleCompatiblePeers(now)

        val isConnectedClient = groupFormed && !isGroupOwner && activeLinks.isNotEmpty()
        val canDiscover =
            discoveryEnabled &&
                connectingAddress == null &&
                !isConnectedClient &&
                activeLinks.size < maxPeers

        if (!discoveryEnabled && p2pDiscovering) {
            runCatching { mgr.stopPeerDiscovery(ch, null) }
            p2pDiscovering = false
        } else if (canDiscover) {
            if (
                (!p2pDiscovering || now - lastPeerDiscoveryAt >= DISCOVERY_REFRESH_MS) &&
                    now >= scanRetryAt
            ) {
                lastPeerDiscoveryAt = now
                runCatching {
                    mgr.discoverPeers(
                        ch,
                        object : WifiP2pManager.ActionListener {
                            override fun onSuccess() {
                                p2pDiscovering = true
                                emitState()
                            }

                            override fun onFailure(reason: Int) {
                                p2pDiscovering = false
                                scanRetryAt = clock() + RETRY_BACKOFF_MS
                                if (reason == WifiP2pManager.P2P_UNSUPPORTED) {
                                    listener?.onStateChanged(false, "radio")
                                }
                            }
                        },
                    )
                }
            }
            if (
                localServiceRegistered &&
                    serviceRequestAdded &&
                    now - lastServiceDiscoveryAt >= SERVICE_DISCOVERY_INTERVAL_MS &&
                    now >= serviceRetryAt
            ) {
                lastServiceDiscoveryAt = now
                runCatching {
                    mgr.discoverServices(
                        ch,
                        object : WifiP2pManager.ActionListener {
                            override fun onSuccess() = Unit

                            override fun onFailure(reason: Int) {
                                serviceRetryAt = clock() + RETRY_BACKOFF_MS
                            }
                        },
                    )
                }
            }
        }

        // Initiate Wi-Fi Direct connection to an eligible compatible peer when capacity allows.
        if (
            connectingAddress == null &&
                activeLinks.size < maxPeers &&
                (!groupFormed || isGroupOwner)
        ) {
            for ((address, compat) in compatiblePeers.toMap()) {
                val device = p2pDevices[address] ?: continue
                if (device.status != WifiP2pDevice.AVAILABLE) continue
                if (address in activeLinks || address == groupOwnerDeviceAddress) continue
                if ((retries[address]?.second ?: 0L) > now) continue
                val initiate =
                    localNodeId < compat.nodeId ||
                        now - compat.firstSeen >= PASSIVE_CONNECT_FALLBACK_MS
                if (!initiate) continue
                if (!attempts.take(now)) break
                connect(address)
                break
            }
        }

        emitState()
    }

    private fun emitState() {
        if (!started) return
        val now = clock()
        if (!isRadioAvailable()) {
            listener?.onStateChanged(false, "radio")
            return
        }
        val active = channel != null && localServiceRegistered
        val healthy =
            active &&
                (p2pDiscovering ||
                    groupFormed ||
                    !discoveryEnabled ||
                    (lastPeerDiscoveryAt > 0L && now >= scanRetryAt))
        listener?.onStateChanged(active, if (healthy) "" else "retry")
    }

    override fun connect(peerId: String) {
        if (!started) return
        val mgr = p2pManager ?: return
        val ch = channel ?: return
        if (connectingAddress != null || activeLinks.size >= maxPeers) return
        if (groupFormed && !isGroupOwner) return
        val config =
            WifiP2pConfig().apply {
                deviceAddress = peerId
                wps.setup = WpsInfo.PBC
            }
        connectingAddress = peerId
        lastConnectingAddress = peerId
        connectingStartedAt = clock()
        runCatching {
            mgr.connect(
                ch,
                config,
                object : WifiP2pManager.ActionListener {
                    override fun onSuccess() = Unit

                    override fun onFailure(reason: Int) {
                        if (connectingAddress == peerId) connectingAddress = null
                        backoff(peerId)
                    }
                },
            )
        }.onFailure {
            if (connectingAddress == peerId) connectingAddress = null
            backoff(peerId)
        }
    }

    override fun send(peerId: String, data: ByteArray): Boolean {
        val link = activeLinks[peerId] ?: return false
        val ok = link.send(data)
        if (!ok) disconnect(peerId)
        return ok
    }

    override fun disconnect(peerId: String) {
        val removed = activeLinks.remove(peerId)
        if (removed != null) {
            removed.close()
            backoff(peerId)
            listener?.onPeerDisconnected(peerId)
        }
        if (groupFormed && !isGroupOwner && activeLinks.isEmpty()) {
            handleGroupDissolved(requestRemoveGroup = true)
        } else if (groupFormed && isGroupOwner && activeLinks.isEmpty()) {
            lastClientDisconnectedAt = clock()
        }
        publishPeers()
    }

    internal fun handlePeersList(devices: Collection<WifiP2pDevice>) {
        val currentAddresses = HashSet<String>(devices.size)
        for (device in devices) {
            val addr = device.deviceAddress ?: continue
            if (p2pDevices.size >= MAX_FOUND_PEERS && addr !in p2pDevices) continue
            currentAddresses += addr
            p2pDevices[addr] = device
        }
        val vanished = p2pDevices.keys.filter { it !in currentAddresses }
        for (addr in vanished) {
            p2pDevices.remove(addr)
            retries.remove(addr)
            if (addr != groupOwnerDeviceAddress && addr !in activeLinks) {
                compatiblePeers.remove(addr)
            }
            if (connectingAddress == addr) {
                connectingAddress = null
                p2pManager?.let { mgr ->
                    channel?.let { ch -> runCatching { mgr.cancelConnect(ch, null) } }
                }
            }
        }
        publishPeers()
    }

    internal fun handleDnsSdTxtRecord(
        fullDomainName: String,
        txtRecord: Map<String, String>,
        srcDevice: WifiP2pDevice,
    ) {
        if (!started) return
        if (!fullDomainName.contains(SERVICE_TYPE, ignoreCase = true)) return
        if (txtRecord["v"] != SERVICE_VERSION) return
        val nodeId = txtRecord["id"] ?: return
        if (!NODE_ID_REGEX.matches(nodeId) || nodeId == localNodeId) return
        val port = txtRecord["p"]?.toIntOrNull()?.takeIf { it in 1024..65535 } ?: tcpPort
        recordCompatiblePeer(srcDevice, nodeId, port)
    }

    internal fun handleDnsSdServiceResponse(
        instanceName: String,
        registrationType: String,
        srcDevice: WifiP2pDevice,
    ) {
        if (!started) return
        if (!registrationType.contains(SERVICE_TYPE, ignoreCase = true)) return
        if (!instanceName.startsWith(SERVICE_INSTANCE_PREFIX)) return
        val nodeId = instanceName.removePrefix(SERVICE_INSTANCE_PREFIX)
        if (!NODE_ID_REGEX.matches(nodeId) || nodeId == localNodeId) return
        val existingPort = compatiblePeers[srcDevice.deviceAddress]?.port ?: tcpPort
        recordCompatiblePeer(srcDevice, nodeId, existingPort)
    }

    internal fun handleConnectionInfo(info: WifiP2pInfo?) {
        if (!started || info == null) return
        if (info.groupFormed) {
            val wasFormed = groupFormed
            groupFormed = true
            isGroupOwner = info.isGroupOwner
            groupOwnerAddress = info.groupOwnerAddress
            if (!wasFormed) {
                groupFormedAt = clock()
                hadTcpClientInGroup = false
                lastClientDisconnectedAt = 0L
            }
            connectingAddress = null
            if (info.isGroupOwner) {
                startTcpServerIfNeeded()
            } else {
                val goAddress = info.groupOwnerAddress
                if (goAddress != null) {
                    connectToGroupOwner(goAddress)
                }
            }
            publishPeers()
        } else {
            if (
                groupFormed ||
                    activeLinks.isNotEmpty() ||
                    tcpServer != null ||
                    clientConnectJob != null
            ) {
                handleGroupDissolved(requestRemoveGroup = false)
            }
        }
    }

    internal fun handleGroupInfo(group: WifiP2pGroup?) {
        if (!started) return
        if (group == null) {
            groupClientCount = 0
            return
        }
        groupOwnerDeviceAddress = group.owner?.deviceAddress
        groupClientCount = group.clientList?.size ?: 0
        if (isGroupOwner && groupClientCount == 0 && activeLinks.isEmpty() && hadTcpClientInGroup) {
            if (lastClientDisconnectedAt == 0L) lastClientDisconnectedAt = clock()
        }
        publishPeers()
    }

    private fun recordCompatiblePeer(device: WifiP2pDevice, nodeId: String, port: Int) {
        val addr = device.deviceAddress ?: return
        if (compatiblePeers.size >= MAX_FOUND_PEERS && addr !in compatiblePeers) return
        val now = clock()
        val existing = compatiblePeers[addr]
        compatiblePeers[addr] =
            if (existing != null) existing.copy(nodeId = nodeId, port = port, lastSeen = now)
            else CompatiblePeer(nodeId = nodeId, port = port, firstSeen = now, lastSeen = now)
        if (addr !in p2pDevices && p2pDevices.size < MAX_FOUND_PEERS) {
            p2pDevices[addr] = device
        }
        publishPeers()
    }

    private fun pruneStaleCompatiblePeers(now: Long) {
        val stale =
            compatiblePeers.entries
                .filter { (addr, info) ->
                    addr !in p2pDevices &&
                        addr !in activeLinks &&
                        addr != groupOwnerDeviceAddress &&
                        now - info.lastSeen > COMPATIBLE_STALE_MS
                }
                .map { it.key }
        if (stale.isNotEmpty()) {
            stale.forEach { compatiblePeers.remove(it) }
            publishPeers()
        }
    }

    private fun startTcpServerIfNeeded() {
        if (tcpServer != null) return
        val address = groupOwnerAddress?.takeUnless { it.isAnyLocalAddress } ?: return
        val server =
            runCatching {
                TcpPeerServer(
                    port = tcpPort,
                    bindAddress = address,
                    parentScope = scope,
                    onAccepted = { socket -> onServerAcceptedSocket(socket) },
                    onStopped = { tcpServer = null },
                    ioDispatcher = ioDispatcher,
                    callbackDispatcher = callbackDispatcher,
                )
            }.getOrNull()
        if (server == null) {
            listener?.onStateChanged(false, "retry")
            return
        }
        tcpServer = server
        server.start()
    }

    private fun onServerAcceptedSocket(socket: Socket) {
        if (!started || !groupFormed || !isGroupOwner || activeLinks.size >= maxPeers) {
            runCatching { socket.close() }
            return
        }
        val remoteIp = socket.inetAddress?.hostAddress ?: "client"
        val peerId = "p2p-$remoteIp:${socket.port}"
        attachTcpSocket(peerId, socket)
        hadTcpClientInGroup = true
        lastClientDisconnectedAt = 0L
    }

    private fun connectToGroupOwner(goAddress: InetAddress) {
        if (activeLinks.isNotEmpty() || clientConnectJob?.isActive == true) return
        val peerId =
            groupOwnerDeviceAddress?.takeIf { it.isNotBlank() }
                ?: lastConnectingAddress?.takeIf { it.isNotBlank() }
                ?: goAddress.hostAddress
                ?: "group-owner"
        val targetPort =
            compatiblePeers[groupOwnerDeviceAddress]?.port
                ?: compatiblePeers[lastConnectingAddress]?.port
                ?: tcpPort
        clientConnectJob =
            scope.launch(ioDispatcher) {
                var connected: Socket? = null
                for (delayMs in CLIENT_CONNECT_RETRY_DELAYS_MS) {
                    if (!isActive || !started || !groupFormed || isGroupOwner) break
                    if (delayMs > 0L) delay(delayMs)
                    val attempt =
                        runCatching {
                            Socket().apply {
                                connect(
                                    InetSocketAddress(goAddress, targetPort),
                                    SOCKET_CONNECT_TIMEOUT_MS,
                                )
                            }
                        }.getOrNull()
                    if (attempt != null) {
                        connected = attempt
                        break
                    }
                }
                withContext(callbackDispatcher) {
                    clientConnectJob = null
                    if (connected != null && started && groupFormed && !isGroupOwner) {
                        retries.remove(peerId)
                        attachTcpSocket(peerId, connected)
                    } else {
                        runCatching { connected?.close() }
                        if (started && groupFormed && !isGroupOwner) {
                            backoff(peerId)
                            handleGroupDissolved(requestRemoveGroup = true)
                        }
                    }
                }
            }
    }

    private fun attachTcpSocket(peerId: String, socket: Socket) {
        if (peerId in activeLinks || activeLinks.size >= maxPeers) {
            runCatching { socket.close() }
            return
        }
        val connection =
            TcpPeerConnection(
                peerId = peerId,
                socket = socket,
                parentScope = scope,
                onFrame = { id, bytes ->
                    if (started && id in activeLinks) {
                        listener?.onBytesReceived(id, bytes)
                    }
                },
                onClosed = { id -> onTcpLinkClosed(id) },
                ioDispatcher = ioDispatcher,
                callbackDispatcher = callbackDispatcher,
            )
        activeLinks[peerId] = connection
        listener?.onPeerConnected(peerId)
        // The exchange must have its inbox before the first TCP frame is delivered.
        if (activeLinks[peerId] === connection) connection.start()
        publishPeers()
    }

    private fun onTcpLinkClosed(peerId: String) {
        val removed = activeLinks.remove(peerId) ?: return
        removed.close()
        backoff(peerId)
        listener?.onPeerDisconnected(peerId)
        if (groupFormed && !isGroupOwner && activeLinks.isEmpty()) {
            handleGroupDissolved(requestRemoveGroup = true)
        } else if (groupFormed && isGroupOwner && activeLinks.isEmpty()) {
            lastClientDisconnectedAt = clock()
        }
        publishPeers()
    }

    private fun handleGroupDissolved(requestRemoveGroup: Boolean) {
        clientConnectJob?.cancel()
        clientConnectJob = null
        tcpServer?.close()
        tcpServer = null
        val ids = activeLinks.keys.toList()
        for (id in ids) {
            val link = activeLinks.remove(id)
            link?.close()
            listener?.onPeerDisconnected(id)
        }
        groupFormed = false
        isGroupOwner = false
        groupOwnerAddress = null
        groupOwnerDeviceAddress = null
        groupClientCount = 0
        hadTcpClientInGroup = false
        lastClientDisconnectedAt = 0L
        connectingAddress = null
        if (requestRemoveGroup) {
            removeGroupSafe()
        }
        publishPeers()
    }

    private fun teardownActiveRadio() {
        val mgr = p2pManager
        val ch = channel
        if (mgr != null && ch != null) {
            runCatching { mgr.cancelConnect(ch, null) }
            runCatching { mgr.stopPeerDiscovery(ch, null) }
        }
        p2pDiscovering = false
        handleGroupDissolved(requestRemoveGroup = true)
    }

    private fun removeGroupSafe() {
        val mgr = p2pManager ?: return
        val ch = channel ?: return
        runCatching { mgr.removeGroup(ch, null) }
    }

    private fun ensureChannel(): WifiP2pManager.Channel? {
        if (channel != null) return channel
        val now = clock()
        if (now < channelRetryAt) return null
        val mgr = p2pManager ?: return null
        val initialized =
            runCatching {
                mgr.initialize(appContext, Looper.getMainLooper()) {
                    channel = null
                    localServiceRegistered = false
                    serviceRequestAdded = false
                    dnsSdListenersSet = false
                    p2pDiscovering = false
                    channelRetryAt = clock() + RETRY_BACKOFF_MS
                    handleGroupDissolved(requestRemoveGroup = false)
                    if (started) listener?.onStateChanged(false, "retry")
                }
            }.getOrNull()
        if (initialized == null) {
            channelRetryAt = now + RETRY_BACKOFF_MS
        } else {
            channel = initialized
        }
        return channel
    }

    private fun ensureLocalServiceAndRequest(
        mgr: WifiP2pManager,
        ch: WifiP2pManager.Channel,
        now: Long,
    ) {
        if (!dnsSdListenersSet) {
            runCatching {
                mgr.setDnsSdResponseListeners(
                    ch,
                    { instanceName, registrationType, srcDevice ->
                        handleDnsSdServiceResponse(instanceName, registrationType, srcDevice)
                    },
                    { fullDomainName, txtRecord, srcDevice ->
                        handleDnsSdTxtRecord(fullDomainName, txtRecord, srcDevice)
                    },
                )
                dnsSdListenersSet = true
            }
        }
        if (!localServiceRegistered && now >= localServiceRetryAt) {
            localServiceRetryAt = now + RETRY_BACKOFF_MS
            val record =
                mapOf(
                    "v" to SERVICE_VERSION,
                    "id" to localNodeId,
                    "p" to tcpPort.toString(),
                )
            val serviceInfo =
                WifiP2pDnsSdServiceInfo.newInstance(
                    SERVICE_INSTANCE_PREFIX + localNodeId,
                    SERVICE_TYPE,
                    record,
                )
            runCatching {
                mgr.addLocalService(
                    ch,
                    serviceInfo,
                    object : WifiP2pManager.ActionListener {
                        override fun onSuccess() {
                            localServiceRegistered = true
                            localServiceRetryAt = 0L
                            emitState()
                        }

                        override fun onFailure(reason: Int) {
                            localServiceRegistered = false
                            localServiceRetryAt = clock() + RETRY_BACKOFF_MS
                        }
                    },
                )
            }
        }
        if (!serviceRequestAdded && now >= serviceRetryAt) {
            serviceRetryAt = now + RETRY_BACKOFF_MS
            val request = WifiP2pDnsSdServiceRequest.newInstance(SERVICE_TYPE)
            runCatching {
                mgr.addServiceRequest(
                    ch,
                    request,
                    object : WifiP2pManager.ActionListener {
                        override fun onSuccess() {
                            serviceRequestAdded = true
                            serviceRetryAt = 0L
                        }

                        override fun onFailure(reason: Int) {
                            serviceRequestAdded = false
                            serviceRetryAt = clock() + RETRY_BACKOFF_MS
                        }
                    },
                )
            }
        }
    }

    private fun backoff(address: String) {
        if (address !in p2pDevices && address !in compatiblePeers) return
        val count = minOf(5, (retries[address]?.first ?: 0) + 1)
        retries[address] =
            count to (clock() + minOf(60_000L, (1_000L shl count) + Random.nextLong(1_500L)))
    }

    private fun publishPeers() {
        val snapshot =
            p2pDevices.values.map { device ->
                val addr = device.deviceAddress.orEmpty()
                val compat = compatiblePeers[addr]
                TransportPeer(
                    id = addr,
                    name = device.deviceName.orEmpty(),
                    nodeId = compat?.nodeId,
                    compatible = compat != null,
                    connected =
                        addr in activeLinks ||
                            addr == groupOwnerDeviceAddress ||
                            device.status == WifiP2pDevice.CONNECTED,
                )
            }
        _discoveredPeers.value = snapshot
        listener?.onPeersChanged(snapshot)
    }

    private fun registerP2pReceiver() {
        if (receiverRegistered) return
        val filter =
            IntentFilter().apply {
                addAction(WifiP2pManager.WIFI_P2P_STATE_CHANGED_ACTION)
                addAction(WifiP2pManager.WIFI_P2P_PEERS_CHANGED_ACTION)
                addAction(WifiP2pManager.WIFI_P2P_CONNECTION_CHANGED_ACTION)
                addAction(WifiP2pManager.WIFI_P2P_THIS_DEVICE_CHANGED_ACTION)
                addAction(WifiP2pManager.WIFI_P2P_DISCOVERY_CHANGED_ACTION)
                addAction(WifiManager.WIFI_STATE_CHANGED_ACTION)
            }
        if (Build.VERSION.SDK_INT >= 33) {
            appContext.registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("UnspecifiedRegisterReceiverFlag")
            appContext.registerReceiver(receiver, filter)
        }
        receiverRegistered = true
    }

    private fun unregisterP2pReceiver() {
        if (!receiverRegistered) return
        runCatching { appContext.unregisterReceiver(receiver) }
        receiverRegistered = false
    }
}
