package dz.connectedrelief.protocol

import java.util.ArrayDeque

data class Offer(val id: String, val digest: String, val priority: Int)

data class Transfer(val raw: ByteArray, val hops: Int, val digest: String)

class SupersededEvent : IllegalArgumentException("Superseded revision")

interface Spool {
    suspend fun page(offset: Int): List<Offer>

    suspend fun known(id: String): String?

    suspend fun load(id: String): Transfer?

    suspend fun commit(raw: ByteArray, hops: Int): Pair<Event, Boolean>

    suspend fun reported(id: String)
}

object Frame {
    fun pack(type: Int, body: Fields): ByteArray {
        val data = Cbor.encode(body)
        require(type in 1..6 && data.size <= 4092)
        return byteArrayOf(1, type.toByte(), (data.size ushr 8).toByte(), data.size.toByte()) + data
    }

    fun read(data: ByteArray): Pair<Int, Fields> {
        require(data.size in 5..4096 && data[0].toInt() == 1 && data[1].toInt() in 1..6)
        require(((data[2].toInt() and 255) * 256 + (data[3].toInt() and 255)) == data.size - 4)
        return data[1].toInt() to Cbor.decode(data.copyOfRange(4, data.size))
    }
}

class Bucket(private val burst: Double, private val perMinute: Double, now: Long) {
    private var tokens = burst
    private var last = now

    fun take(now: Long, cost: Int = 1): Boolean {
        tokens = minOf(burst, tokens + maxOf(0, now - last) * perMinute / 60000.0)
        last = now
        if (tokens < cost) return false
        tokens -= cost
        return true
    }
}

/**
 * One serialized instance per transient peer. Repository operations commit before the ACK is
 * constructed.
 */
class Exchange(
    private val spool: Spool,
    private val clock: () -> Long,
    private val send: (ByteArray) -> Unit,
    private val admit: () -> Boolean = { true },
) {
    private val started = clock()
    private val inbound = Bucket(8.0, 30.0, started)
    private val bytes = Bucket(48_000.0, 160_000.0, started)
    private val frames = Bucket(64.0, 360.0, started)
    private var ready = false
    private var offset = 0
    private var nextPage = 0L
    private var lastUrgent = -2000L
    private var inventoryChanged = false
    private val offered = linkedSetOf<String>()
    private val wants = linkedMapOf<String, String>()
    private val outbound = ArrayDeque<String>()
    private val declined = linkedSetOf<String>()
    private var lastStored: Triple<String, String, String>? = null

    private data class Pending(
        val id: String,
        val digest: String,
        val token: ByteArray,
        val frame: ByteArray,
        var tries: Int,
        var deadline: Long,
    )

    private var pending: Pending? = null

    fun start() = send(Frame.pack(1, mapOf(0 to 1, 1 to newId(), 2 to 1, 3 to 4096)))

    suspend fun tick(changed: Boolean = false) {
        val now = clock()
        if (changed) inventoryChanged = true
        if (!ready) {
            require(now - started < 10000)
            return
        }
        val p = pending
        if (p != null && now >= p.deadline) {
            if (p.tries >= 3) pending = null
            else {
                p.tries++
                p.deadline = now + 5000L * p.tries + (0L..1000L).random()
                send(p.frame)
            }
        }
        if (pending == null) nextData()
        val urgent = inventoryChanged && now < nextPage && now - lastUrgent >= 1000
        if (!urgent && now < nextPage) return
        val pageOffset = if (urgent) 0 else offset
        val page = spool.page(pageOffset)
        val more = page.size == 32
        val rows = page.map { listOf(it.id.unhex(), it.digest.unhex(), it.priority) }
        page.forEach {
            offered.remove(it.id)
            offered.add(it.id)
        }
        while (offered.size > 96) offered.remove(offered.first())
        send(Frame.pack(2, mapOf(0 to pageOffset, 1 to rows, 2 to if (more) 1 else 0)))
        if (pageOffset == 0) inventoryChanged = false
        // Urgent re-advertisements do not rewind or delay regular pagination.
        if (urgent) {
            lastUrgent = now
            return
        }
        offset = if (more) offset + page.size else 0
        nextPage = now + if (more) 2000 else 6000
    }

    suspend fun receive(raw: ByteArray) {
        val now = clock()
        require(raw.size <= 4096 && frames.take(now) && bytes.take(now, raw.size))
        val (type, b) = Frame.read(raw)
        if (type == 1) {
            b.exact(0, 1, 2, 3)
            require(!ready && b.num(0) == 1L && b.num(3) == 4096L)
            b.bytes(1, 16)
            b.num(2)
            ready = true
            tick()
            return
        }
        require(ready)
        when (type) {
            2 -> {
                b.exact(0, 1, 2)
                b.int(0, 0..1000000)
                b.int(2, 0..1)
                val items = b.items(1)
                require(items.size <= 32)
                val missing = mutableListOf<ByteArray>()
                for (item in items) {
                    val row = item as List<*>
                    require(row.size == 3)
                    val id = row[0] as ByteArray
                    val digest = row[1] as ByteArray
                    require(id.size == 16 && digest.size == 32 && (row[2] as Long) in 0..7)
                    val key = id.hex()
                    if (missing.size < 8 && key !in declined && spool.known(key) == null) {
                        if (wants.size >= 64) wants.remove(wants.keys.first())
                        wants[key] = digest.hex()
                        missing += id
                    }
                }
                if (missing.isNotEmpty()) send(Frame.pack(3, mapOf(0 to missing)))
            }
            3 -> {
                b.exact(0)
                val ids = b.items(0)
                require(ids.size <= 32)
                for (value in ids) {
                    val id = value as ByteArray
                    require(id.size == 16)
                    val key = id.hex()
                    if (
                        key in offered &&
                            key !in outbound &&
                            key != pending?.id &&
                            outbound.size < 32
                    )
                        outbound.add(key)
                }
                if (pending == null) nextData()
            }
            4 -> {
                b.exact(0, 1, 2)
                val token = b.bytes(2, 16)
                val data = b.bytes(0)
                require(data.size in 1..2048)
                val hops = b.int(1, 0..12)
                val digest = Crypto.hash(data).hex()
                val id = wants.entries.firstOrNull { it.value == digest }?.key
                val last = lastStored
                if (
                    id == null && last != null && last.second == digest && last.third == token.hex()
                ) {
                    ack(last.first, digest, token, false)
                    return
                }
                require(id != null)
                if (!inbound.take(now) || !admit()) {
                    send(Frame.pack(6, mapOf(0 to 1, 1 to token)))
                    return
                }
                val (e, fresh) =
                    try {
                        spool.commit(data, hops)
                    } catch (_: SupersededEvent) {
                        if (declined.size >= 64) declined.remove(declined.first())
                        declined.add(id)
                        wants.remove(id)
                        send(Frame.pack(6, mapOf(0 to 2, 1 to token)))
                        return
                    }
                require(e.id == id && e.digest.hex() == digest)
                wants.remove(id)
                lastStored = Triple(id, digest, token.hex())
                ack(id, digest, token, fresh)
            }
            5 -> {
                b.exact(0, 1, 2, 3)
                b.int(3, 0..1)
                val id = b.bytes(0, 16).hex()
                val d = b.bytes(1, 32).hex()
                val t = b.bytes(2, 16)
                val p = pending ?: return
                if (p.id == id && p.digest == d && p.token.contentEquals(t)) {
                    spool.reported(id)
                    pending = null
                    nextData()
                }
            }
            6 -> {
                require(b.keys == setOf(0) || b.keys == setOf(0, 1))
                b.int(0, 0..7)
                val p = pending
                if (1 in b && p != null && p.token.contentEquals(b.bytes(1, 16))) {
                    pending = null
                    nextData()
                }
            }
        }
    }

    private fun ack(id: String, digest: String, token: ByteArray, fresh: Boolean) =
        send(
            Frame.pack(
                5,
                mapOf(0 to id.unhex(), 1 to digest.unhex(), 2 to token, 3 to if (fresh) 0 else 1),
            )
        )

    private suspend fun nextData() {
        while (outbound.isNotEmpty()) {
            val id = outbound.removeFirst()
            val e = spool.load(id) ?: continue
            if (e.hops <= 0) continue
            val token = newId()
            val frame = Frame.pack(4, mapOf(0 to e.raw, 1 to e.hops - 1, 2 to token))
            pending = Pending(id, e.digest, token, frame, 1, clock() + 5000)
            send(frame)
            return
        }
    }
}
