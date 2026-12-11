package dz.connectedrelief.app

import kotlinx.coroutines.flow.StateFlow

data class TransportPeer(
    val id: String,
    val name: String,
    val nodeId: String?,
    val compatible: Boolean,
    val connected: Boolean,
)

interface MeshTransportListener {
    fun onPeersChanged(peers: List<TransportPeer>) = Unit

    fun onPeerConnected(peerId: String)

    fun onPeerDisconnected(peerId: String)

    fun onBytesReceived(peerId: String, bytes: ByteArray)

    fun onStateChanged(active: Boolean, fault: String)
}

interface MeshTransport {
    val discoveredPeers: StateFlow<List<TransportPeer>>

    fun start(listener: MeshTransportListener)

    fun stop()

    fun setDiscoveryEnabled(enabled: Boolean)

    fun tick()

    fun connect(peerId: String)

    fun send(peerId: String, data: ByteArray): Boolean

    fun disconnect(peerId: String)

    fun isRadioAvailable(): Boolean
}
