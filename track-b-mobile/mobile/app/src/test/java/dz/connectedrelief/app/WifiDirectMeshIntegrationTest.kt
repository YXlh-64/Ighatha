package dz.connectedrelief.app

import android.app.Application
import androidx.test.platform.app.InstrumentationRegistry
import dz.connectedrelief.protocol.Action
import dz.connectedrelief.protocol.Directory
import dz.connectedrelief.protocol.Exchange
import dz.connectedrelief.protocol.Identity
import dz.connectedrelief.protocol.Incident
import dz.connectedrelief.protocol.Offer
import dz.connectedrelief.protocol.Recipient
import dz.connectedrelief.protocol.Snapshot
import dz.connectedrelief.protocol.Spool
import dz.connectedrelief.protocol.Transfer
import dz.connectedrelief.protocol.hex
import dz.connectedrelief.protocol.newId
import dz.connectedrelief.protocol.nowSeconds
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import javax.crypto.KeyGenerator
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeoutOrNull
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode

/**
 * End-to-end integration tests running the existing [Exchange] sync protocol and Room [Repository]
 * over real TCP sockets ([TcpPeerServer] and [TcpPeerConnection]).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class WifiDirectMeshIntegrationTest {
    private val testKey = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()

    private fun repository(app: Application, name: String, dir: Directory) =
        Repository(app, name, dir, Vault { testKey })

    private fun spoolFor(repo: Repository) =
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

    /**
     * Runs one real TCP encounter where [groupOwner] hosts a [TcpPeerServer] and [client] connects
     * a [Socket] to it, both driving the exact [Exchange] loop used by [RelayService], until
     * [untilDone] returns true.
     */
    private suspend fun tcpEncounter(
        groupOwner: Repository,
        client: Repository,
        timeoutMs: Long = 10_000L,
        untilDone: suspend () -> Boolean,
    ) {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val serverInbox = Channel<ByteArray>(64)
        val clientInbox = Channel<ByteArray>(64)
        val accepted = CountDownLatch(1)
        var serverConn: TcpPeerConnection? = null
        var clientConn: TcpPeerConnection? = null

        val server =
            TcpPeerServer(
                port = 0,
                parentScope = scope,
                onAccepted = { socket ->
                    val conn =
                        TcpPeerConnection(
                            peerId = "client",
                            socket = socket,
                            parentScope = scope,
                            onFrame = { _, bytes -> serverInbox.trySend(bytes) },
                            onClosed = { serverInbox.close() },
                            ioDispatcher = Dispatchers.IO,
                            callbackDispatcher = Dispatchers.IO,
                        )
                    serverConn = conn
                    conn.start()
                    accepted.countDown()
                },
                ioDispatcher = Dispatchers.IO,
                callbackDispatcher = Dispatchers.IO,
            )
        server.start()
        try {
            val sock = Socket()
            sock.connect(
                InetSocketAddress(InetAddress.getLoopbackAddress(), server.localPort),
                3_000,
            )
            val cConn =
                TcpPeerConnection(
                    peerId = "go",
                    socket = sock,
                    parentScope = scope,
                    onFrame = { _, bytes -> clientInbox.trySend(bytes) },
                    onClosed = { clientInbox.close() },
                    ioDispatcher = Dispatchers.IO,
                    callbackDispatcher = Dispatchers.IO,
                )
            clientConn = cConn
            cConn.start()
            assertTrue("Server did not accept client TCP socket", accepted.await(3, TimeUnit.SECONDS))

            val goJob =
                scope.launch {
                    val exchange =
                        Exchange(
                            spoolFor(groupOwner),
                            { System.currentTimeMillis() },
                            { bytes -> serverConn?.send(bytes) },
                        )
                    exchange.start()
                    var ver = groupOwner.changed.value
                    while (isActive) {
                        val frame = withTimeoutOrNull(100) { serverInbox.receiveCatching().getOrNull() }
                        if (frame != null) exchange.receive(frame)
                        val cur = groupOwner.changed.value
                        exchange.tick(cur != ver)
                        ver = cur
                    }
                }
            val clientJob =
                scope.launch {
                    val exchange =
                        Exchange(
                            spoolFor(client),
                            { System.currentTimeMillis() },
                            { bytes -> cConn.send(bytes) },
                        )
                    exchange.start()
                    var ver = client.changed.value
                    while (isActive) {
                        val frame = withTimeoutOrNull(100) { clientInbox.receiveCatching().getOrNull() }
                        if (frame != null) exchange.receive(frame)
                        val cur = client.changed.value
                        exchange.tick(cur != ver)
                        ver = cur
                    }
                }

            val deadline = System.currentTimeMillis() + timeoutMs
            while (System.currentTimeMillis() < deadline && !untilDone()) {
                kotlinx.coroutines.delay(50)
            }
            assertTrue("TCP Exchange did not reach expected state within ${timeoutMs}ms", untilDone())
            goJob.cancel()
            clientJob.cancel()
        } catch (e: CancellationException) {
            throw e
        } finally {
            clientConn?.close()
            serverConn?.close()
            server.close()
            scope.cancel()
        }
    }

    @Test
    fun multiHopStoreCarryForwardAcrossRestartAndRoleReversal() = runBlocking {
        val app =
            InstrumentationRegistry.getInstrumentation().targetContext.applicationContext
                as Application
        val responder = Identity.new()
        val gateway = Identity.new()
        val now = nowSeconds()
        val dir =
            Directory(
                now - 60,
                now + 86400,
                listOf(
                    Recipient(responder.signer, responder.encryption, 1),
                    Recipient(gateway.signer, gateway.encryption, 0),
                ),
                1,
            )
        val names = List(3) { "tcp-mesh-" + newId().hex() + ".db" }
        val repos = names.map { repository(app, it, dir) }.toMutableList()
        try {
            val phoneA = repos[0]
            var phoneB = repos[1]
            val phoneC = repos[2]
            phoneC.provision(responder.encode())

            val snapshot = Snapshot(description = "TCP multi-hop drill", landmark = "North gate")
            val incidentId = phoneA.submit(Incident.SOS, snapshot, null, null)
            val eventId = phoneA.store.incident(incidentId)!!.event

            // Hop 1: A (Client) -> B (Group Owner) over real TCP sockets.
            // Exercises HELLO, INVENTORY, REQUEST, DATA, STORED_ACK.
            tcpEncounter(groupOwner = phoneB, client = phoneA) {
                phoneB.store.packet(eventId) != null && phoneA.store.incident(incidentId)?.reported == true
            }
            assertEquals(11, phoneB.store.packet(eventId)!!.hops)
            assertNull(phoneB.store.incident(incidentId)!!.snapshot)

            // Simulate application restart on Phone B after persisting the message.
            phoneB.db.close()
            phoneB = repository(app, names[1], dir)
            repos[1] = phoneB
            assertEquals(1, phoneB.store.relayCount())

            // Hop 2: B (Client) -> C (Group Owner) with reversed GO/Client roles.
            tcpEncounter(groupOwner = phoneC, client = phoneB) {
                phoneC.store.packet(eventId) != null && phoneC.store.incident(incidentId)?.readable == true
            }
            assertEquals(10, phoneC.store.packet(eventId)!!.hops)
            assertEquals(snapshot, phoneC.snapshot(phoneC.store.incident(incidentId)!!))

            // Responder on C accepts the SOS, then returns signed responses B -> A.
            phoneC.act(incidentId, 1, Action.ACCEPTED, "")
            val expectedResponses = phoneC.store.controls(incidentId, nowSeconds()).size
            assertEquals(2, expectedResponses)

            // Return hop 1: C (Group Owner) -> B (Client)
            tcpEncounter(groupOwner = phoneC, client = phoneB) {
                phoneB.store.controls(incidentId, nowSeconds()).size == expectedResponses
            }

            // Return hop 2: A (Group Owner) -> B (Client) (A as GO this time!)
            tcpEncounter(groupOwner = phoneA, client = phoneB) {
                phoneA.store.incident(incidentId)?.confirmed == true &&
                    phoneA.store.controls(incidentId, nowSeconds()).size == expectedResponses
            }

            // Re-encounter A <-> B: verify deduplication (no duplicate packets or incidents).
            val countBefore = phoneB.store.relayCount()
            tcpEncounter(groupOwner = phoneA, client = phoneB) { true }
            assertEquals(countBefore, phoneB.store.relayCount())
            assertFalse(phoneA.store.packet(eventId)!!.forward)
        } finally {
            repos.forEach { it.db.close() }
            names.forEach { app.deleteDatabase(it) }
        }
    }
}
