package dz.connectedrelief.app

import dz.connectedrelief.protocol.Frame
import dz.connectedrelief.protocol.newId
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TcpFrameCodecTest {
    private class ChunkedInputStream(
        private val data: ByteArray,
        private val maxChunk: Int,
    ) : InputStream() {
        private var pos = 0

        override fun read(): Int = if (pos >= data.size) -1 else data[pos++].toInt() and 0xFF

        override fun read(b: ByteArray, off: Int, len: Int): Int {
            if (pos >= data.size) return -1
            val n = minOf(len, maxChunk, data.size - pos)
            System.arraycopy(data, pos, b, off, n)
            pos += n
            return n
        }
    }

    @Test
    fun roundTripsMultipleFramesAndPartialReads() {
        val hello = Frame.pack(1, mapOf(0 to 1, 1 to newId(), 2 to 1, 3 to 4096))
        val minFrame = ByteArray(MIN_FRAME_SIZE) { (it + 1).toByte() }
        val maxFrame = ByteArray(MAX_FRAME_SIZE) { (it % 251).toByte() }
        val out = ByteArrayOutputStream()
        TcpFrameCodec.writeFrame(out, hello)
        TcpFrameCodec.writeFrame(out, minFrame)
        TcpFrameCodec.writeFrame(out, maxFrame)

        for (chunk in listOf(1, 2, 3, 7, 64)) {
            val input = ChunkedInputStream(out.toByteArray(), chunk)
            assertArrayEquals(hello, TcpFrameCodec.readFrame(input))
            assertArrayEquals(minFrame, TcpFrameCodec.readFrame(input))
            assertArrayEquals(maxFrame, TcpFrameCodec.readFrame(input))
            assertNull(TcpFrameCodec.readFrame(input))
        }
    }

    @Test
    fun rejectsOutOfBoundsFrameLengthsBeforeAllocation() {
        val invalidLengths = listOf(0, 1, 4, 4097, 1_000_000, Int.MAX_VALUE, -1)
        for (len in invalidLengths) {
            val header =
                byteArrayOf(
                    (len ushr 24).toByte(),
                    (len ushr 16).toByte(),
                    (len ushr 8).toByte(),
                    len.toByte(),
                )
            val result = runCatching { TcpFrameCodec.readFrame(ByteArrayInputStream(header)) }
            assertTrue("Expected failure for length $len", result.exceptionOrNull() is IOException)
        }
        assertTrue(
            runCatching { TcpFrameCodec.writeFrame(ByteArrayOutputStream(), ByteArray(4)) }
                .exceptionOrNull() is IllegalArgumentException
        )
        assertTrue(
            runCatching { TcpFrameCodec.writeFrame(ByteArrayOutputStream(), ByteArray(4097)) }
                .exceptionOrNull() is IllegalArgumentException
        )
    }

    @Test
    fun rejectsTruncatedHeaderAndTruncatedBody() {
        assertTrue(
            runCatching { TcpFrameCodec.readFrame(ByteArrayInputStream(byteArrayOf(0, 0))) }
                .exceptionOrNull() is EOFException
        )
        val truncatedBody = byteArrayOf(0, 0, 0, 10, 1, 2, 3)
        assertTrue(
            runCatching { TcpFrameCodec.readFrame(ByteArrayInputStream(truncatedBody)) }
                .exceptionOrNull() is EOFException
        )
    }

    @Test
    fun tcpPeerServerAndClientExchangeFramesAndHandleInterruption() = runBlocking {
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
        val receivedByServer = mutableListOf<ByteArray>()
        val receivedByClient = mutableListOf<ByteArray>()
        val serverGot = CountDownLatch(2)
        val clientGot = CountDownLatch(1)
        val serverClosedCount = AtomicInteger(0)
        val serverClosedLatch = CountDownLatch(1)
        val clientClosedLatch = CountDownLatch(1)
        var serverConn: TcpPeerConnection? = null

        val server =
            TcpPeerServer(
                port = 0,
                parentScope = scope,
                onAccepted = { socket ->
                    val conn =
                        TcpPeerConnection(
                            peerId = "client-1",
                            socket = socket,
                            parentScope = scope,
                            onFrame = { _, bytes ->
                                synchronized(receivedByServer) { receivedByServer += bytes }
                                serverGot.countDown()
                            },
                            onClosed = {
                                serverClosedCount.incrementAndGet()
                                serverClosedLatch.countDown()
                            },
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
        try {
            val clientSocket = Socket()
            clientSocket.connect(
                InetSocketAddress(InetAddress.getLoopbackAddress(), server.localPort),
                3_000,
            )
            val clientConn =
                TcpPeerConnection(
                    peerId = "go",
                    socket = clientSocket,
                    parentScope = scope,
                    onFrame = { _, bytes ->
                        synchronized(receivedByClient) { receivedByClient += bytes }
                        clientGot.countDown()
                    },
                    onClosed = { clientClosedLatch.countDown() },
                    ioDispatcher = Dispatchers.IO,
                    callbackDispatcher = Dispatchers.IO,
                )
            clientConn.start()

            val f1 = Frame.pack(1, mapOf(0 to 1, 1 to newId(), 2 to 1, 3 to 4096))
            val f2 = Frame.pack(2, mapOf(0 to 0, 1 to emptyList<Any>(), 2 to 0))
            assertTrue(clientConn.send(f1))
            assertTrue(clientConn.send(f2))
            assertTrue(serverGot.await(5, TimeUnit.SECONDS))
            assertArrayEquals(f1, receivedByServer[0])
            assertArrayEquals(f2, receivedByServer[1])

            val reply = Frame.pack(1, mapOf(0 to 1, 1 to newId(), 2 to 1, 3 to 4096))
            assertTrue(serverConn!!.send(reply))
            assertTrue(clientGot.await(5, TimeUnit.SECONDS))
            assertArrayEquals(reply, receivedByClient.single())

            // Abruptly close server side; client detects interruption and cleans up once.
            serverConn!!.close()
            serverConn!!.close()
            assertTrue(serverClosedLatch.await(5, TimeUnit.SECONDS))
            assertTrue(clientClosedLatch.await(5, TimeUnit.SECONDS))
            assertFalse(clientConn.send(f1))
            assertEquals(1, serverClosedCount.get())
        } finally {
            server.close()
            scope.cancel()
        }
    }
}
