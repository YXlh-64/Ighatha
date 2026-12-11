package dz.connectedrelief.app

import android.Manifest.permission.ACCESS_COARSE_LOCATION
import android.Manifest.permission.ACCESS_FINE_LOCATION
import android.Manifest.permission.NEARBY_WIFI_DEVICES
import android.content.Context
import android.content.Intent
import android.net.wifi.WifiManager
import android.net.wifi.p2p.WifiP2pDevice
import android.net.wifi.p2p.WifiP2pConfig
import android.net.wifi.p2p.WifiP2pInfo
import android.net.wifi.p2p.WifiP2pManager
import androidx.test.core.app.ApplicationProvider
import dz.connectedrelief.protocol.Frame
import dz.connectedrelief.protocol.newId
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowWifiP2pManager

@Implements(WifiP2pManager::class)
class RecordingP2pManager : ShadowWifiP2pManager() {
    val invitations = mutableListOf<String>()

    @Implementation
    protected fun connect(channel: WifiP2pManager.Channel, config: WifiP2pConfig, listener: WifiP2pManager.ActionListener) {
        invitations += config.deviceAddress
        listener.onSuccess()
    }
}

@RunWith(RobolectricTestRunner::class)
class WifiDirectTransportTest {
    private fun freePort(): Int = ServerSocket(0).use { it.localPort }

    private fun device(address: String, name: String, status: Int = WifiP2pDevice.AVAILABLE) =
        WifiP2pDevice().apply {
            deviceAddress = address
            deviceName = name
            this.status = status
        }

    @Test
    @Config(sdk = [28])
    fun radioPermissionsForApi28UseLocationWithoutBluetooth() {
        val perms = radioPermissions().toSet()
        assertEquals(setOf(ACCESS_COARSE_LOCATION, ACCESS_FINE_LOCATION), perms)
    }

    @Test
    @Config(sdk = [35])
    fun radioPermissionsForApi33PlusUseNearbyWifiDevicesWithoutBluetooth() {
        val perms = radioPermissions().toSet()
        assertEquals(setOf(NEARBY_WIFI_DEVICES), perms)
    }

    @Test
    @Config(sdk = [28])
    fun tracksCompatiblePeerDiscoveryAndDisappearance() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val wifi = context.getSystemService(WifiManager::class.java)
        @Suppress("DEPRECATION")
        wifi.isWifiEnabled = true
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val transport =
            WifiDirectTransport(
                context = context,
                scope = scope,
                localNodeId = "00000000000000000000000000000001",
                tcpPort = freePort(),
                ioDispatcher = Dispatchers.IO,
                callbackDispatcher = Dispatchers.Unconfined,
            )
        val observedLists = mutableListOf<List<TransportPeer>>()
        val listener =
            object : MeshTransportListener {
                override fun onPeersChanged(peers: List<TransportPeer>) {
                    observedLists += peers
                }

                override fun onPeerConnected(peerId: String) = Unit

                override fun onPeerDisconnected(peerId: String) = Unit

                override fun onBytesReceived(peerId: String, bytes: ByteArray) = Unit

                override fun onStateChanged(active: Boolean, fault: String) = Unit
            }
        try {
            transport.start(listener)
            val peerA = device("aa:bb:cc:dd:ee:01", "Phone A")
            val tv = device("aa:bb:cc:dd:ee:02", "Living Room TV")
            transport.handlePeersList(listOf(peerA, tv))
            assertEquals(2, transport.discoveredPeers.value.size)
            assertTrue(transport.discoveredPeers.value.none { it.compatible })

            // DNS-SD TXT record marks Phone A as compatible Connected Relief node.
            val remoteId = "00000000000000000000000000000002"
            transport.handleDnsSdTxtRecord(
                "cr-$remoteId._connectedrelief._tcp.local.",
                mapOf("v" to "1", "id" to remoteId, "p" to DEFAULT_TCP_PORT.toString()),
                peerA,
            )
            val afterCompat = transport.discoveredPeers.value
            assertTrue(afterCompat.first { it.id == peerA.deviceAddress }.compatible)
            assertFalse(afterCompat.first { it.id == tv.deviceAddress }.compatible)

            // Peer A disappears during discovery.
            transport.handlePeersList(listOf(tv))
            assertEquals(1, transport.discoveredPeers.value.size)
            assertEquals(tv.deviceAddress, transport.discoveredPeers.value.single().id)
        } finally {
            transport.stop()
            scope.cancel()
        }
    }

    @Test
    @Config(sdk = [28], shadows = [RecordingP2pManager::class])
    fun freshServiceAdvertisementTriggersAutomaticInvitationBeforePeerListCatchesUp() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        @Suppress("DEPRECATION")
        context.getSystemService(WifiManager::class.java).isWifiEnabled = true
        val manager = context.getSystemService(Context.WIFI_P2P_SERVICE) as WifiP2pManager
        val radio = Shadow.extract<RecordingP2pManager>(manager)
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        var now = 100_000L
        val transport = WifiDirectTransport(context, scope, "0".repeat(32), clock = { now })
        val peer = device("aa:bb:cc:dd:ee:01", "Sender", WifiP2pDevice.UNAVAILABLE)
        try {
            transport.start(object : MeshTransportListener {
                override fun onPeerConnected(peerId: String) = Unit
                override fun onPeerDisconnected(peerId: String) = Unit
                override fun onBytesReceived(peerId: String, bytes: ByteArray) = Unit
                override fun onStateChanged(active: Boolean, fault: String) = Unit
            })
            transport.handlePeersList(listOf(peer))
            transport.tick()
            assertTrue(radio.invitations.isEmpty())
            val instance = "cr-" + "1".repeat(32)
            transport.handleDnsSdServiceResponse(instance, "_connectedrelief._tcp.local.", peer)
            transport.handlePeersList(emptyList())
            now += 91_000L
            transport.tick()
            assertTrue(radio.invitations.isEmpty())
            transport.handleDnsSdServiceResponse(instance, "_connectedrelief._tcp.local.", peer)
            transport.handlePeersList(emptyList())
            transport.tick()
            transport.tick()
            assertEquals(listOf(peer.deviceAddress), radio.invitations)
        } finally {
            transport.stop()
            scope.cancel()
        }
    }

    @Test
    @Config(sdk = [28])
    fun groupOwnerRoleStartsTcpServerAndExchangesBytes() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val wifi = context.getSystemService(WifiManager::class.java)
        @Suppress("DEPRECATION")
        wifi.isWifiEnabled = true
        val port = freePort()
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val transport =
            WifiDirectTransport(
                context = context,
                scope = scope,
                tcpPort = port,
                ioDispatcher = Dispatchers.IO,
                callbackDispatcher = Dispatchers.IO,
            )
        val connected = CountDownLatch(1)
        val received = CountDownLatch(1)
        val disconnected = CountDownLatch(1)
        var connectedPeerId = ""
        var receivedBytes = ByteArray(0)
        val listener =
            object : MeshTransportListener {
                override fun onPeerConnected(peerId: String) {
                    connectedPeerId = peerId
                    connected.countDown()
                }

                override fun onPeerDisconnected(peerId: String) {
                    disconnected.countDown()
                }

                override fun onBytesReceived(peerId: String, bytes: ByteArray) {
                    receivedBytes = bytes
                    received.countDown()
                }

                override fun onStateChanged(active: Boolean, fault: String) = Unit
            }
        try {
            transport.start(listener)
            val ownerAddress = InetAddress.getByName("127.0.0.2")
            val goInfo =
                WifiP2pInfo().apply {
                    groupFormed = true
                    isGroupOwner = true
                    groupOwnerAddress = ownerAddress
                }
            transport.handleConnectionInfo(goInfo)

            // The same port remains available outside the group owner interface.
            ServerSocket(port, 1, InetAddress.getByName("127.0.0.1")).use { assertTrue(it.isBound) }
            val clientSocket = Socket()
            clientSocket.connect(InetSocketAddress(ownerAddress, port), 3_000)
            assertTrue(connected.await(3, TimeUnit.SECONDS))

            val hello = Frame.pack(1, mapOf(0 to 1, 1 to newId(), 2 to 1, 3 to 4096))
            TcpFrameCodec.writeFrame(clientSocket.getOutputStream(), hello)
            assertTrue(received.await(3, TimeUnit.SECONDS))
            assertArrayEquals(hello, receivedBytes)

            val reply = Frame.pack(2, mapOf(0 to 0, 1 to emptyList<Any>(), 2 to 0))
            assertTrue(transport.send(connectedPeerId, reply))
            assertArrayEquals(reply, TcpFrameCodec.readFrame(clientSocket.getInputStream()))

            clientSocket.close()
            assertTrue(disconnected.await(3, TimeUnit.SECONDS))
        } finally {
            transport.stop()
            scope.cancel()
        }
    }

    @Test
    @Config(sdk = [28])
    fun groupClientRoleConnectsToGroupOwnerAndCleansUpOnDisconnect() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val wifi = context.getSystemService(WifiManager::class.java)
        @Suppress("DEPRECATION")
        wifi.isWifiEnabled = true
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val serverGot = CountDownLatch(1)
        var serverReceived = ByteArray(0)
        var serverConn: TcpPeerConnection? = null
        val server =
            TcpPeerServer(
                port = 0,
                parentScope = scope,
                onAccepted = { sock ->
                    val conn =
                        TcpPeerConnection(
                            peerId = "gc",
                            socket = sock,
                            parentScope = scope,
                            onFrame = { _, bytes ->
                                serverReceived = bytes
                                serverGot.countDown()
                            },
                            onClosed = {},
                            ioDispatcher = Dispatchers.IO,
                            callbackDispatcher = Dispatchers.IO,
                        )
                    serverConn = conn
                    conn.start()
                },
                ioDispatcher = Dispatchers.IO,
                callbackDispatcher = Dispatchers.IO,
            )
        server.start()

        val transport =
            WifiDirectTransport(
                context = context,
                scope = scope,
                tcpPort = server.localPort,
                ioDispatcher = Dispatchers.IO,
                callbackDispatcher = Dispatchers.IO,
            )
        val connected = CountDownLatch(1)
        val disconnected = CountDownLatch(1)
        var peerId = ""
        val listener =
            object : MeshTransportListener {
                override fun onPeerConnected(id: String) {
                    peerId = id
                    connected.countDown()
                }

                override fun onPeerDisconnected(id: String) {
                    disconnected.countDown()
                }

                override fun onBytesReceived(id: String, bytes: ByteArray) = Unit

                override fun onStateChanged(active: Boolean, fault: String) = Unit
            }
        try {
            transport.start(listener)
            val clientInfo =
                WifiP2pInfo().apply {
                    groupFormed = true
                    isGroupOwner = false
                    groupOwnerAddress = InetAddress.getLoopbackAddress()
                }
            transport.handleConnectionInfo(clientInfo)
            assertTrue(connected.await(5, TimeUnit.SECONDS))

            val hello = Frame.pack(1, mapOf(0 to 1, 1 to newId(), 2 to 1, 3 to 4096))
            assertTrue(transport.send(peerId, hello))
            assertTrue(serverGot.await(3, TimeUnit.SECONDS))
            assertArrayEquals(hello, serverReceived)

            // Group dissolved triggers disconnect and cleanup.
            transport.handleConnectionInfo(WifiP2pInfo().apply { groupFormed = false })
            assertTrue(disconnected.await(3, TimeUnit.SECONDS))
            assertFalse(transport.send(peerId, hello))
        } finally {
            transport.stop()
            serverConn?.close()
            server.close()
            scope.cancel()
        }
    }

    @Test
    @Config(sdk = [28])
    fun wifiDisabledReportsRadioFaultAndRecoversAfterRestart() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val wifi = context.getSystemService(WifiManager::class.java)
        @Suppress("DEPRECATION")
        wifi.isWifiEnabled = true
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val transport =
            WifiDirectTransport(
                context = context,
                scope = scope,
                tcpPort = freePort(),
                ioDispatcher = Dispatchers.IO,
                callbackDispatcher = Dispatchers.Unconfined,
            )
        var lastFault = ""
        val listener =
            object : MeshTransportListener {
                override fun onPeerConnected(peerId: String) = Unit

                override fun onPeerDisconnected(peerId: String) = Unit

                override fun onBytesReceived(peerId: String, bytes: ByteArray) = Unit

                override fun onStateChanged(active: Boolean, fault: String) {
                    lastFault = fault
                }
            }
        try {
            transport.start(listener)
            assertTrue(transport.isRadioAvailable())

            context.sendBroadcast(
                Intent(WifiP2pManager.WIFI_P2P_STATE_CHANGED_ACTION)
                    .putExtra(
                        WifiP2pManager.EXTRA_WIFI_STATE,
                        WifiP2pManager.WIFI_P2P_STATE_DISABLED,
                    )
            )
            Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()
            assertFalse(transport.isRadioAvailable())
            assertEquals("radio", lastFault)

            // Stopping and checking again with Wi-Fi enabled must recover cleanly.
            transport.stop()
            assertTrue(transport.isRadioAvailable())
        } finally {
            transport.stop()
            scope.cancel()
        }
    }
}
