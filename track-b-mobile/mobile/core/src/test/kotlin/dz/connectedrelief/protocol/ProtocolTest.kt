package dz.connectedrelief.protocol

import java.io.File
import java.util.ArrayDeque
import kotlin.coroutines.*
import org.junit.Assert.*
import org.junit.Test

class ProtocolTest {
    private val time = 1800000000L
    private val source = Identity.new()
    private val responder = Identity.new()
    private val backend = Identity.new()
    private val dir =
        Directory(
            time - 100,
            time + 86400,
            listOf(
                Recipient(backend.signer, backend.encryption, 0),
                Recipient(responder.signer, responder.encryption, 1),
            ),
            1,
        )
    private val request = newId()
    private val snap =
        Snapshot(needs = 5, description = "Synthetic exercise", landmark = "Training tent")

    private fun make(revision: Long = 1, kind: Kind = Kind.CREATE) =
        Event.source(source, dir, request, revision, kind, Incident.SOS, snap, time)

    private fun rejected(block: () -> Unit) {
        assertTrue("Input should be rejected", runCatching(block).isFailure)
    }

    @Test
    fun privateAndAddressed() {
        val e = make()
        assertFalse(e.raw.toString(Charsets.ISO_8859_1).contains(snap.description))
        assertEquals(snap, Snapshot.read(e.open(responder.box), time).first)
        assertEquals(snap, Snapshot.read(e.open(backend.box), time).first)
        rejected { e.open(Identity.new().box) }
        assertTrue(e.raw.size <= 2048)
    }

    @Test
    fun tamperingRejected() {
        val raw = make().raw
        raw[raw.lastIndex] = (raw.last().toInt() xor 4).toByte()
        rejected { Event.verify(raw, dir, time) }
    }

    @Test
    fun confirmationsBindExactRevisionAndRecipient() {
        val e = make()
        val r = Event.response(responder, dir, e, source.encryption, Action.ACCEPTED, 2, "", time)
        assertTrue(r.matches(e))
        assertFalse(r.matches(make(2, Kind.UPDATE)))
        rejected { Event.response(Identity.new(), dir, e, null, Action.RECEIVED, 1, "", time) }
        rejected { Event.response(responder, dir, e, null, Action.CANCEL_CONFIRMED, 1, "", time) }
        rejected { Event.verify(r.raw, dir, time + 86400) }
        rejected {
            Event.response(responder, dir, e, source.encryption, Action.RESOLVED, 2, "", time)
        }
        val status =
            Event.response(
                responder,
                dir,
                e,
                source.encryption,
                Action.RESOLVED,
                3,
                "Training exercise completed",
                time,
            )
        assertEquals("Training exercise completed", Cbor.decode(status.open(source.box)).str(0))
    }

    @Test
    fun rejectMalformedAndInvalidSnapshots() {
        listOf(
                "a200010002",
                "a1011817",
                "a10080ff",
                "a1009f01ff",
                "a1007b7fffffffffffffff",
                "a1008181818181818181a0",
                "a10062c0af",
            )
            .forEach { rejected { Cbor.decode(it.unhex()) } }
        rejected { Frame.read(byteArrayOf(1, 2, 0, 5, 1)) }
        rejected { Frame.read(ByteArray(4097)) }
        rejected { snap.copy(description = "غ".repeat(121)).validate(time) }
        rejected { snap.copy(fix = Fix(91000000, 1, 1, time)).validate(time) }
        rejected { snap.copy(people = 0).validate(time) }
        snap.copy(description = "غ".repeat(120)).validate(time)
    }

    @Test
    fun independentIncidentsAndRevisions() {
        val first = make()
        val update = make(2, Kind.UPDATE)
        val cancel = make(3, Kind.CANCEL)
        assertEquals(first.incidentKey, update.incidentKey)
        assertEquals(update.incidentKey, cancel.incidentKey)
        assertEquals(3, setOf(first.id, update.id, cancel.id).size)
        assertTrue(cancel.priority > first.priority)
        val independent =
            Event.source(Identity.new(), dir, request, 1, Kind.CREATE, Incident.SOS, snap, time)
        assertNotEquals(first.incidentKey, independent.incidentKey)
        rejected { make(1, Kind.UPDATE) }
    }

    @Test
    fun publicGoldenPacket() {
        val fixtures = File(System.getProperty("relief.golden", "../../protocol/fixtures"))
        val testTime = File(fixtures, "time.txt").readText().trim().toLong()
        val group =
            Directory.verify(
                File(fixtures, "root.pub").readBytes(),
                File(fixtures, "directory.cbor").readBytes(),
            )
        val e = Event.verify(File(fixtures, "source.cbor").readBytes(), group, testTime)
        val receipt = Event.verify(File(fixtures, "receipt.cbor").readBytes(), group, testTime)
        assertTrue(receipt.matches(e))
        assertEquals(Kind.CREATE, e.kind)
        assertEquals(Incident.SOS, e.incident)
    }

    private inner class Disk(val folder: File) : Spool {
        val reports = mutableListOf<String>()

        fun add(e: Event, hops: Int) {
            File(folder, e.id).writeBytes(byteArrayOf(hops.toByte()) + e.raw)
        }

        fun events() =
            folder.listFiles()!!.map { f ->
                val b = f.readBytes()
                Event.verify(b.copyOfRange(1, b.size), dir, time) to b[0].toInt()
            }

        override suspend fun page(offset: Int) =
            events()
                .filter { it.second > 0 }
                .drop(offset)
                .take(32)
                .map { (e, _) -> Offer(e.id, e.digest.hex(), e.priority) }

        override suspend fun known(id: String) =
            events().find { it.first.id == id }?.first?.digest?.hex()

        override suspend fun load(id: String) =
            events()
                .find { it.first.id == id }
                ?.let { (e, h) -> Transfer(e.raw, h, e.digest.hex()) }

        override suspend fun commit(raw: ByteArray, hops: Int): Pair<Event, Boolean> {
            val e = Event.verify(raw, dir, time)
            val new = known(e.id) == null
            if (new) add(e, hops)
            return e to new
        }

        override suspend fun reported(id: String) {
            reports += id
        }
    }

    private fun blocking(block: suspend () -> Unit) {
        var result: Result<Unit>? = null
        block.startCoroutine(
            object : Continuation<Unit> {
                override val context = EmptyCoroutineContext

                override fun resumeWith(r: Result<Unit>) {
                    result = r
                }
            }
        )
        requireNotNull(result).getOrThrow()
    }

    private suspend fun encounter(a: Disk, b: Disk, loseAck: Boolean = false) {
        var timer = 0L
        var drop = loseAck
        val toA = ArrayDeque<ByteArray>()
        val toB = ArrayDeque<ByteArray>()
        val left = Exchange(a, { timer }, { toB.add(it) })
        val right =
            Exchange(
                b,
                { timer },
                { if (drop && it[1].toInt() == 5) drop = false else toA.add(it) },
            )
        left.start()
        right.start()
        repeat(30) {
            while (toA.isNotEmpty()) left.receive(toA.removeFirst())
            while (toB.isNotEmpty()) right.receive(toB.removeFirst())
            timer += 500
            left.tick()
            right.tick()
        }
    }

    @Test
    fun receiptQueuedDuringInventoryThrottleIsOfferedOnTheSameContact() = blocking {
        val folder = java.nio.file.Files.createTempDirectory("receipt-offer").toFile()
        try {
            val disk = Disk(folder)
            val frames = mutableListOf<ByteArray>()
            var clock = 0L
            val session = Exchange(disk, { clock }, { frames.add(it) })
            session.start()
            session.receive(frames.removeAt(0))
            val target = make()
            disk.add(target, 11)
            clock = 100
            session.tick(changed = true)
            frames.clear()
            val receipt = Event.response(backend, dir, target, source.encryption, Action.RECEIVED, 1, "", time)
            disk.add(receipt, 12)
            clock = 200
            session.tick(changed = true)
            assertTrue(frames.isEmpty())
            clock = 1100
            session.tick()
            val rows = Frame.read(frames.single()).second.items(1)
            assertTrue(rows.any { ((it as List<*>)[0] as ByteArray).contentEquals(receipt.header.bytes(1)) })
        } finally {
            folder.deleteRecursively()
        }
    }

    @Test
    fun threeNodeDelayedDeliveryAndReturnAfterRestart() = blocking {
        val root = java.nio.file.Files.createTempDirectory("relief-test").toFile()
        try {
            val a = Disk(File(root, "a").apply { mkdir() })
            val b = Disk(File(root, "b").apply { mkdir() })
            val c = Disk(File(root, "c").apply { mkdir() })
            val e = make()
            a.add(e, 12)
            encounter(a, b, loseAck = true)
            assertEquals(listOf(e.id), a.reports)
            assertEquals(1, b.events().size)
            val rebooted = Disk(b.folder)
            encounter(rebooted, c)
            val (arrived, hops) = c.events().single()
            assertEquals(10, hops)
            assertArrayEquals(e.raw, arrived.raw)
            val snapshot = Snapshot.read(arrived.open(responder.box), time)
            val receipt =
                Event.response(
                    responder,
                    dir,
                    arrived,
                    snapshot.second,
                    Action.RECEIVED,
                    1,
                    "",
                    time,
                )
            c.add(receipt, 12)
            encounter(c, rebooted)
            encounter(rebooted, a)
            assertTrue(a.events().single { !it.first.source }.first.matches(e))
        } finally {
            root.deleteRecursively()
        }
    }

    @Test
    fun quotaRefillsAndHandshakeTimesOut() = blocking {
        val bucket = Bucket(8.0, 30.0, 0)
        repeat(8) { assertTrue(bucket.take(0)) }
        assertFalse(bucket.take(0))
        assertTrue(bucket.take(2000))
        var clock = 0L
        val session = Exchange(Disk(File(".")), { clock }, {})
        session.start()
        clock = 10001
        assertTrue(runCatching { session.tick() }.isFailure)
    }
}
