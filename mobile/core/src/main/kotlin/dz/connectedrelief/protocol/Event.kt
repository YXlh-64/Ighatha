package dz.connectedrelief.protocol

import java.nio.ByteBuffer
import java.util.UUID

enum class Incident {
    SOS,
    AID,
}

enum class Kind {
    CREATE,
    UPDATE,
    CANCEL,
    RECEIPT,
    STATUS,
}

enum class Severity {
    NORMAL,
    HIGH,
    CRITICAL,
}

enum class Action {
    RECEIVED,
    ACCEPTED,
    IN_PROGRESS,
    RESOLVED,
    REASSESS,
    CANCEL_CONFIRMED,
}

/** A fix is always timestamped, whether newly acquired or cached. */
data class Fix(val lat: Int, val lon: Int, val accuracy: Int, val time: Long) {
    fun fields() = mapOf(0 to lat, 1 to lon, 2 to accuracy, 3 to time)
}

data class Snapshot(
    val condition: Int = 2,
    val severity: Severity = Severity.HIGH,
    val people: Int = 1,
    val needs: Int = 1,
    val description: String = "",
    val landmark: String = "",
    val fix: Fix? = null,
) {
    fun validate(now: Long) {
        require(condition in 0..2 && people in 1..999 && needs in 1..63)
        require(description.toByteArray().size <= 240 && landmark.toByteArray().size <= 160)
        fix?.let {
            require(
                it.lat in -90000000..90000000 &&
                    it.lon in -180000000..180000000 &&
                    it.accuracy in 0..100000 &&
                    it.time in 1..now + 300
            )
        }
    }

    fun encode(reply: ByteArray): ByteArray {
        val m =
            mutableMapOf<Int, Any>(
                0 to condition,
                1 to severity.ordinal,
                2 to people,
                3 to needs,
                4 to description,
                5 to landmark,
                6 to reply,
            )
        fix?.let { m[7] = it.fields() }
        return Cbor.encode(m)
    }

    companion object {
        fun read(bytes: ByteArray, now: Long): Pair<Snapshot, ByteArray> {
            val m = Cbor.decode(bytes, 1024)
            require(m.keys == (0..6).toSet() || m.keys == (0..7).toSet())
            val loc =
                m[7]?.fields()?.let {
                    it.exact(0, 1, 2, 3)
                    Fix(
                        it.int(0, -90000000..90000000),
                        it.int(1, -180000000..180000000),
                        it.int(2, 0..100000),
                        it.num(3),
                    )
                }
            val snap =
                Snapshot(
                    m.int(0, 0..2),
                    Severity.entries[m.int(1, 0..2)],
                    m.int(2, 1..999),
                    m.int(3, 1..63),
                    m.str(4),
                    m.str(5),
                    loc,
                )
            snap.validate(now)
            return snap to m.bytes(6, 32)
        }
    }
}

fun newId(): ByteArray =
    UUID.randomUUID().let {
        ByteBuffer.allocate(16)
            .putLong(it.mostSignificantBits)
            .putLong(it.leastSignificantBits)
            .array()
    }

fun nowSeconds() = System.currentTimeMillis() / 1000

private fun wrapContext(header: ByteArray, kid: ByteArray) =
    Crypto.domain("CR-WRAP-v1", header + kid)

class Event internal constructor(val raw: ByteArray, val header: Fields, val envelope: Fields) {
    val id = header.bytes(1).hex()
    val request = header.bytes(2)
    val owner = header.bytes(5)
    val incidentKey = Crypto.hash(owner).hex() + "." + request.hex()
    val kind = Kind.entries[header.num(3).toInt()]
    val incident = Incident.entries[header.num(4).toInt()]
    val revision = header.num(6)
    val author = header.bytes(7)
    val created = header.num(8)
    val expires = header.num(9)
    val priority = header.num(10).toInt()
    val hops = header.num(11).toInt()
    val digest = Crypto.hash(raw)
    val control
        get() = header[13]?.fields()

    val source
        get() = kind.ordinal <= Kind.CANCEL.ordinal

    fun open(seed: ByteArray): ByteArray {
        val headerBytes = Cbor.encode(header)
        val kid = Crypto.hash(Crypto.boxPublic(seed)).copyOf(16)
        val index = header.items(12).indexOfFirst { (it as ByteArray).contentEquals(kid) }
        require(index >= 0)
        val key =
            Crypto.unwrap(
                seed,
                wrapContext(headerBytes, kid),
                envelope.items(2)[index] as ByteArray,
            )
        return Crypto.aes(
            key,
            envelope.bytes(1),
            Crypto.domain("CR-PAYLOAD-v1", headerBytes),
            envelope.bytes(3),
            false,
        )
    }

    fun matches(target: Event): Boolean =
        control?.let {
            val action = Action.entries[it.num(2).toInt()]
            val cancellationAction = action == Action.REASSESS || action == Action.CANCEL_CONFIRMED
            val validAction =
                action == Action.RECEIVED || cancellationAction == (target.kind == Kind.CANCEL)
            validAction &&
                !source &&
                target.source &&
                target.incidentKey == incidentKey &&
                target.revision == revision &&
                target.incident == incident &&
                it.bytes(0).hex() == target.id &&
                it.bytes(1).contentEquals(target.digest) &&
                target.header.items(12).any { kid -> (kid as ByteArray).contentEquals(it.bytes(4)) }
        } == true

    companion object {
        const val MAX_EVENT = 2048

        fun source(
            identity: Identity,
            dir: Directory,
            request: ByteArray,
            revision: Long,
            kind: Kind,
            incident: Incident,
            snapshot: Snapshot,
            now: Long,
            ttl: Long = 86400,
            previous: ByteArray? = null,
        ): Event {
            require(dir.current(now) && kind in listOf(Kind.CREATE, Kind.UPDATE, Kind.CANCEL))
            snapshot.validate(now)
            val priority =
                if (kind == Kind.CANCEL) 7
                else (if (incident == Incident.SOS) 3 else 0) + snapshot.severity.ordinal
            val h =
                base(
                    request,
                    kind,
                    incident,
                    identity.signer,
                    revision,
                    identity.signer,
                    now,
                    if (kind == Kind.CANCEL) 172800 else ttl,
                    priority,
                )
            previous?.let {
                require(it.size == 16)
                h[14] = it
            }
            return build(
                h,
                dir.members.map { it.box },
                if (kind == Kind.CANCEL) ByteArray(0) else snapshot.encode(identity.encryption),
                identity,
                dir,
                now,
            )
        }

        fun response(
            identity: Identity,
            dir: Directory,
            target: Event,
            reply: ByteArray?,
            action: Action,
            sequence: Long,
            outcome: String,
            now: Long,
        ): Event {
            require(target.source)
            val recipient = identity.credential(dir, now)
            require(target.header.items(12).any { (it as ByteArray).contentEquals(recipient.kid) })
            require(
                outcome.toByteArray().size <= 240 &&
                    (action != Action.RESOLVED || outcome.isNotBlank())
            )
            require(action != Action.CANCEL_CONFIRMED || recipient.role == 0)
            require(action != Action.RESOLVED || reply != null)
            require(
                action == Action.RECEIVED ||
                    (action in listOf(Action.REASSESS, Action.CANCEL_CONFIRMED)) ==
                        (target.kind == Kind.CANCEL)
            )
            val kind = if (action == Action.RECEIVED) Kind.RECEIPT else Kind.STATUS
            val h =
                base(
                    target.request,
                    kind,
                    target.incident,
                    target.owner,
                    target.revision,
                    identity.signer,
                    now,
                    172800,
                    6,
                )
            h[13] =
                mapOf(
                    0 to target.id.unhex(),
                    1 to target.digest,
                    2 to action.ordinal,
                    3 to sequence,
                    4 to recipient.kid,
                )
            return build(
                h,
                listOfNotNull(reply),
                if (reply == null) null else Cbor.encode(mapOf(0 to outcome)),
                identity,
                dir,
                now,
            )
        }

        private fun base(
            req: ByteArray,
            kind: Kind,
            incident: Incident,
            owner: ByteArray,
            rev: Long,
            author: ByteArray,
            now: Long,
            ttl: Long,
            priority: Int,
        ): MutableMap<Int, Any> =
            mutableMapOf(
                0 to 1,
                1 to newId(),
                2 to req,
                3 to kind.ordinal,
                4 to incident.ordinal,
                5 to owner,
                6 to rev,
                7 to author,
                8 to now,
                9 to now + ttl,
                10 to priority,
                11 to 12,
            )

        private fun build(
            h: MutableMap<Int, Any>,
            recipients: List<ByteArray>,
            body: ByteArray?,
            signer: Identity,
            dir: Directory,
            now: Long,
        ): Event {
            val kids = recipients.map { Crypto.hash(it).copyOf(16) }
            h[12] = kids
            val header = Cbor.encode(h)
            val key = Crypto.random(32)
            val nonce = if (body == null) ByteArray(0) else Crypto.random(12)
            val wraps =
                recipients.mapIndexed { i, pub ->
                    Crypto.wrap(pub, wrapContext(header, kids[i]), key)
                }
            val env =
                mutableMapOf<Int, Any>(
                    0 to h,
                    1 to nonce,
                    2 to wraps,
                    3 to
                        (body?.let {
                            Crypto.aes(key, nonce, Crypto.domain("CR-PAYLOAD-v1", header), it, true)
                        } ?: ByteArray(0)),
                )
            env[4] = Crypto.sign(signer.signing, Crypto.domain("CR-EVENT-v1", Cbor.encode(env)))
            return verify(Cbor.encode(env), dir, now)
        }

        fun verify(raw: ByteArray, dir: Directory, now: Long): Event {
            val env = Cbor.decode(raw, MAX_EVENT)
            env.exact(0, 1, 2, 3, 4)
            val h = env.getValue(0).fields()
            require(h.keys.containsAll((0..12).toList()) && h.keys.all { it in 0..14 })
            require(h.num(0) == 1L)
            h.bytes(1, 16)
            h.bytes(2, 16)
            h.bytes(5, 32)
            h.bytes(7, 32)
            h.int(3, Kind.entries.indices)
            h.int(4, Incident.entries.indices)
            h.int(6, 1..Int.MAX_VALUE)
            h.int(10, 0..7)
            h.int(11, 1..12)
            require(h.num(8) in 1..now + 300 && h.num(9) - h.num(8) in 1..172800)
            val event = Event(raw, h, env)
            val kids = h.items(12).map { it as ByteArray }
            require(
                kids.size <= 3 &&
                    kids.all { it.size == 16 } &&
                    kids.distinctBy { it.hex() }.size == kids.size
            )
            require(
                env.items(2).size == kids.size &&
                    env.items(2).all { it is ByteArray && it.size == 80 }
            )
            require(
                if (kids.isEmpty()) env.bytes(1).isEmpty() && env.bytes(3).isEmpty()
                else env.bytes(1).size == 12 && env.bytes(3).size >= 16
            )
            h[14]?.let { require(event.source && h.bytes(14, 16).isNotEmpty()) }
            if (event.source) {
                require(event.owner.contentEquals(event.author) && 13 !in h && kids.isNotEmpty())
                require((event.kind == Kind.CREATE) == (event.revision == 1L))
                require(
                    when (event.kind) {
                        Kind.CANCEL -> event.priority == 7
                        else ->
                            event.priority in (if (event.incident == Incident.SOS) 3..5 else 0..2)
                    }
                )
            } else {
                val c = requireNotNull(event.control)
                c.exact(0, 1, 2, 3, 4)
                c.bytes(0, 16)
                c.bytes(1, 32)
                c.int(3, 1..Int.MAX_VALUE)
                val action = Action.entries[c.int(2, Action.entries.indices)]
                require(kids.size <= 1 && (action != Action.RESOLVED || kids.size == 1))
                require(
                    (event.kind == Kind.RECEIPT) == (action == Action.RECEIVED) &&
                        event.priority == 6
                )
                val recipient = requireNotNull(dir.bySigner(event.author))
                require(
                    dir.current(event.created) &&
                        dir.current(now) &&
                        recipient.kid.contentEquals(c.bytes(4, 16))
                )
                require(action != Action.CANCEL_CONFIRMED || recipient.role == 0)
            }
            require(
                Crypto.verify(
                    event.author,
                    Crypto.domain("CR-EVENT-v1", Cbor.encode(env - 4)),
                    env.bytes(4, 64),
                )
            )
            return event
        }
    }
}
