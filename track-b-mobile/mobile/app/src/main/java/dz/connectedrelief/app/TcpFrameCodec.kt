package dz.connectedrelief.app

import java.io.EOFException
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

const val MIN_FRAME_SIZE = 5
const val MAX_FRAME_SIZE = 4096
const val DEFAULT_TCP_PORT = 41957
const val SOCKET_CONNECT_TIMEOUT_MS = 5_000
const val SOCKET_READ_TIMEOUT_MS = 25_000
private const val OUTBOUND_QUEUE_CAPACITY = 64

/**
 * Length-prefixed binary framing over a TCP stream.
 *
 * Each frame is encoded as a 4-byte unsigned big-endian payload length followed by the exact
 * protocol bytes exchanged with [dz.connectedrelief.protocol.Exchange]. Length bounds are strictly
 * validated before allocating payload memory.
 */
object TcpFrameCodec {
    fun writeFrame(output: OutputStream, payload: ByteArray) {
        val len = payload.size
        require(len in MIN_FRAME_SIZE..MAX_FRAME_SIZE) { "Frame length out of bounds: $len" }
        val packet = ByteArray(4 + len)
        packet[0] = (len ushr 24).toByte()
        packet[1] = (len ushr 16).toByte()
        packet[2] = (len ushr 8).toByte()
        packet[3] = len.toByte()
        System.arraycopy(payload, 0, packet, 4, len)
        output.write(packet)
        output.flush()
    }

    /**
     * Reads one complete frame from [input].
     *
     * Returns `null` on a clean EOF at a frame boundary. Throws [IOException] on truncated headers
     * or payloads, or when the declared frame length is outside [MIN_FRAME_SIZE]..[MAX_FRAME_SIZE].
     */
    fun readFrame(input: InputStream): ByteArray? {
        val header = ByteArray(4)
        val headerRead = readExact(input, header, allowCleanEofAtStart = true)
        if (!headerRead) return null
        val len =
            ((header[0].toInt() and 0xFF) shl 24) or
                ((header[1].toInt() and 0xFF) shl 16) or
                ((header[2].toInt() and 0xFF) shl 8) or
                (header[3].toInt() and 0xFF)
        if (len !in MIN_FRAME_SIZE..MAX_FRAME_SIZE) {
            throw IOException("Invalid frame length: $len")
        }
        val payload = ByteArray(len)
        readExact(input, payload, allowCleanEofAtStart = false)
        return payload
    }

    private fun readExact(
        input: InputStream,
        buffer: ByteArray,
        allowCleanEofAtStart: Boolean,
    ): Boolean {
        var offset = 0
        while (offset < buffer.size) {
            val count = input.read(buffer, offset, buffer.size - offset)
            if (count < 0) {
                if (offset == 0 && allowCleanEofAtStart) return false
                throw EOFException("Unexpected end of stream after $offset/${buffer.size} bytes")
            }
            offset += count
        }
        return true
    }
}

/**
 * Manages full-duplex length-framed byte exchange over an established TCP [Socket].
 */
class TcpPeerConnection(
    val peerId: String,
    private val socket: Socket,
    private val parentScope: CoroutineScope,
    private val onFrame: (String, ByteArray) -> Unit,
    private val onClosed: (String) -> Unit,
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val callbackDispatcher: CoroutineDispatcher = Dispatchers.Main.immediate,
    private val readTimeoutMs: Int = SOCKET_READ_TIMEOUT_MS,
) {
    private val closed = AtomicBoolean(false)
    private val job = SupervisorJob(parentScope.coroutineContext[Job])
    private val scope = CoroutineScope(parentScope.coroutineContext + job)
    private val outbound = Channel<ByteArray>(OUTBOUND_QUEUE_CAPACITY)

    fun start() {
        runCatching {
            socket.tcpNoDelay = true
            socket.keepAlive = true
            if (readTimeoutMs > 0) socket.soTimeout = readTimeoutMs
        }
        scope.launch(ioDispatcher) { writeLoop() }
        scope.launch(ioDispatcher) { readLoop() }
    }

    fun send(data: ByteArray): Boolean {
        if (closed.get() || data.size !in MIN_FRAME_SIZE..MAX_FRAME_SIZE) return false
        val ok = outbound.trySend(data).isSuccess
        if (!ok) close()
        return ok
    }

    fun isClosed(): Boolean = closed.get()

    fun close() {
        if (!closed.compareAndSet(false, true)) return
        outbound.close()
        runCatching { socket.close() }
        job.cancel()
        if (parentScope.isActive) {
            parentScope.launch(callbackDispatcher) { onClosed(peerId) }
        }
    }

    private suspend fun writeLoop() {
        try {
            val out = socket.getOutputStream()
            for (frame in outbound) {
                TcpFrameCodec.writeFrame(out, frame)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Fall through to cleanup
        } finally {
            close()
        }
    }

    private suspend fun readLoop() {
        try {
            val input = socket.getInputStream()
            while (scope.isActive && !closed.get()) {
                val frame = TcpFrameCodec.readFrame(input) ?: break
                withContext(callbackDispatcher) {
                    if (!closed.get()) onFrame(peerId, frame)
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // Fall through to cleanup
        } finally {
            close()
        }
    }
}

/**
 * TCP [ServerSocket] accept loop used by the Wi-Fi Direct Group Owner.
 */
class TcpPeerServer(
    private val port: Int = DEFAULT_TCP_PORT,
    bindAddress: InetAddress = InetAddress.getLoopbackAddress(),
    private val parentScope: CoroutineScope,
    private val onAccepted: (Socket) -> Unit,
    private val onStopped: () -> Unit = {},
    private val ioDispatcher: CoroutineDispatcher = Dispatchers.IO,
    private val callbackDispatcher: CoroutineDispatcher = Dispatchers.Main.immediate,
) {
    private val closed = AtomicBoolean(false)
    private val serverSocket =
        ServerSocket().apply {
            reuseAddress = true
            bind(InetSocketAddress(bindAddress, port), 8)
        }
    private val job = SupervisorJob(parentScope.coroutineContext[Job])
    private val scope = CoroutineScope(parentScope.coroutineContext + job)

    val localPort: Int
        get() = serverSocket.localPort

    fun start() {
        scope.launch(ioDispatcher) {
            try {
                while (isActive && !closed.get()) {
                    val client = serverSocket.accept()
                    if (closed.get()) {
                        runCatching { client.close() }
                        break
                    }
                    withContext(callbackDispatcher) {
                        if (closed.get()) runCatching { client.close() }
                        else onAccepted(client)
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                // Socket closed or accept error
            } finally {
                close()
            }
        }
    }

    fun close() {
        if (!closed.compareAndSet(false, true)) return
        runCatching { serverSocket.close() }
        job.cancel()
        if (parentScope.isActive) {
            parentScope.launch(callbackDispatcher) { onStopped() }
        }
    }
}
