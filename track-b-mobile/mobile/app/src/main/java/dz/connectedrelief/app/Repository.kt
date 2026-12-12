package dz.connectedrelief.app

import android.app.Application
import androidx.room.Room
import androidx.room.withTransaction
import dz.connectedrelief.protocol.*
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.channels.Channel

open class ReliefApp : Application() {
    private val gatewayScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    protected open fun createRepository() = Repository(this, scheduleUpload = { GatewayUploadJob.schedule(this) })

    open val repo by lazy {
        createRepository().also {
            gatewayScope.launch {
                it.restoreGatewayQueue()
                if (it.store.hasPendingUploads(nowSeconds())) it.wakeGateway()
                it.gateway.loop()
            }
        }
    }
}

internal fun Repository.relaySpool(): Spool = object : Spool {
    override suspend fun page(offset: Int) = store.inventory(nowSeconds(), offset).map {
        Offer(it.id, it.digest, it.priority)
    }
    override suspend fun known(id: String) = store.digest(id)
    override suspend fun load(id: String) =
        store.offer(id, nowSeconds())?.let { Transfer(it.raw, it.hops, it.digest) }
    override suspend fun commit(raw: ByteArray, hops: Int) = receive(raw, hops)
    override suspend fun reported(id: String) = report(id)
}

data class MeshState(
    val active: Boolean = false,
    val peers: Int = 0,
    val fault: String = "",
    val sync: Long = 0,
)

class Repository(
    val app: Application,
    databaseName: String = "relief.db",
    private val initialDirectory: Directory? = null,
    val vault: Vault = Vault(),
    private val scheduleUpload: () -> Unit = {},
) {
    companion object {
        /** Predefined emergency lifetime for SOS requests, independent of aid request lifetime. */
        const val SOS_LIFETIME_HOURS = 3L
    }

    val db = Room.databaseBuilder(app, ReliefDb::class.java, databaseName).build()
    val store = db.store()
    val prefs = app.getSharedPreferences("preferences", 0)
    val mesh = MutableStateFlow(MeshState())
    val changed = MutableStateFlow(0L)
    internal val gatewayWake = Channel<Unit>(Channel.CONFLATED)
    internal val gateway = Gateway(this)

    fun wakeGateway() {
        gatewayWake.trySend(Unit)
        if (gatewayUrl.isNotEmpty()) {
            try {
                scheduleUpload()
            } catch (e: IllegalStateException) {
                android.util.Log.w("WabelGateway", "Android could not schedule a background retry", e)
            }
        }
    }

    suspend fun restoreGatewayQueue() {
        // Older builds permanently rejected HTTP 400 even when the reverse proxy caused it.
        // Retry live packets once with their original IDs; the gateway deduplicates events.
        db.withTransaction {
            val marker = "migration/retry-proxy-rejections"
            if (store.secret(marker) == null) {
                store.requeueRejected(nowSeconds())
                store.secret(Secret(marker, byteArrayOf(1)))
            }
        }
    }
    val gatewayUrl: String
        get() {
            val saved = prefs.getString("gateway", null)
            if (BuildConfig.GATEWAY_ORIGIN.isEmpty()) return saved.orEmpty()
            // An explicitly cleared address in an older build opted out of online handoff.
            val enabled = prefs.getBoolean("deploymentGatewayEnabled", saved != "")
            return if (enabled) BuildConfig.GATEWAY_ORIGIN else ""
        }
    private val directory: Directory? by lazy {
        initialDirectory
            ?: runCatching {
                    fun asset(name: String) = app.assets.open(name).use { it.readBytes() }
                    Directory.verify(asset("root.pub"), asset("directory.cbor")).also {
                        require(it.version >= prefs.getLong("directoryVersion", 0))
                        prefs.edit().putLong("directoryVersion", it.version).apply()
                    }
                }
                .getOrNull()
    }

    fun trust() = requireNotNull(directory)

    fun canEncrypt() = directory?.current(nowSeconds()) == true

    fun parsed(p: Packet) = Event.verify(p.raw, trust(), nowSeconds())

    suspend fun responder(): Identity? =
        store.secret("responder")?.let {
            Identity.read(vault.open("responder", it)).takeIf { key ->
                runCatching { key.credential(trust(), nowSeconds()).role == 1 }.getOrDefault(false)
            }
        }

    suspend fun provision(bytes: ByteArray) {
        val identity = Identity.read(bytes)
        require(identity.credential(trust(), nowSeconds()).role == 1)
        db.withTransaction {
            store.secret("responder")?.let {
                require(
                    Identity.read(vault.open("responder", it)).signer.contentEquals(identity.signer)
                )
            }
            store.secret(Secret("responder", vault.seal("responder", bytes)))
            var offset = 0
            while (true) {
                val page = store.pendingRead(nowSeconds(), offset)
                for (p in page) {
                    val row = store.incident(p.incident) ?: continue
                    if (row.event == p.id) openForResponder(parsed(p), row, identity)
                }
                // Receipt generation can suppress the current page. Use incident rows for a stable
                // scan.
                if (page.size < 32) break
                offset += page.size
            }
        }
        changed.update { it + 1 }
    }

    fun snapshot(row: IncidentRow): Snapshot? =
        row.snapshot?.let {
            Snapshot.read(vault.open(row.id, it), maxOf(nowSeconds(), row.updated)).first
        }

    suspend fun draft(type: Incident, id: String?): Snapshot? {
        val label = "draft/${id ?: type.name}"
        return store.secret(label)?.let { Snapshot.read(vault.open(label, it), nowSeconds()).first }
    }

    suspend fun saveDraft(type: Incident, id: String?, snapshot: Snapshot) {
        val label = "draft/${id ?: type.name}"
        store.secret(Secret(label, vault.seal(label, snapshot.encode(ByteArray(32)))))
    }

    suspend fun submit(
        type: Incident,
        snapshot: Snapshot,
        existing: String?,
        expected: Long?,
        cancel: Boolean = false,
        linked: ByteArray? = null,
        operation: String? = null,
    ): String {
        val id =
            db.withTransaction {
                operation?.let { token ->
                    store.secret("commit/$token")?.let {
                        return@withTransaction it.toString(Charsets.UTF_8)
                    }
                }
                val old = existing?.let { requireNotNull(store.incident(it)) }
                require(
                    old == null ||
                        old.own && old.revision == expected && old.kind != Kind.CANCEL.ordinal
                )
                require(!cancel || old != null)
                val identity =
                    old?.let { Identity.read(vault.open("key/" + it.id, it.identity!!)) }
                        ?: Identity.new()
                val request = old?.id?.substringAfter('.')?.unhex() ?: newId()
                val kind =
                    if (cancel) Kind.CANCEL else if (old == null) Kind.CREATE else Kind.UPDATE
                val ttlSeconds =
                    if (type == Incident.SOS) SOS_LIFETIME_HOURS * 3600L
                    else prefs.getInt("hours", 24).toLong() * 3600L
                val e =
                    Event.source(
                        identity,
                        trust(),
                        request,
                        (old?.revision ?: 0) + 1,
                        kind,
                        type,
                        snapshot,
                        nowSeconds(),
                        ttlSeconds,
                        linked,
                    )
                val key = e.incidentKey
                putPacket(e, e.hops, true)
                old?.let { store.suppress(it.event) }
                store.incident(
                    IncidentRow(
                        key,
                        e.id,
                        e.revision,
                        kind.ordinal,
                        type.ordinal,
                        e.priority,
                        e.created,
                        e.expires,
                        true,
                        vault.seal(key, snapshot.encode(identity.encryption)),
                        old?.identity ?: vault.seal("key/$key", identity.encode()),
                        true,
                    )
                )
                store.removeSecret("draft/${existing ?: type.name}")
                operation?.let { store.secret(Secret("commit/$it", key.toByteArray())) }
                key
            }
        changed.update { it + 1 }
        wakeGateway()
        return id
    }

    private suspend fun putPacket(e: Event, hops: Int, local: Boolean) {
        store.insert(
            Packet(
                e.id,
                e.incidentKey,
                e.revision,
                e.kind.ordinal,
                e.digest.hex(),
                e.raw,
                hops,
                e.priority,
                e.created,
                e.expires,
                local,
            )
        )
    }

    suspend fun prune(now: Long = nowSeconds()) {
        store.clearExpired(now)
        store.prunePackets(now - 172800)
        store.pruneResponses(now - 345600)
        store.pruneMarkers(now - 172800)
    }

    /** true means newly stored. A duplicate gets an ACK only when its persisted digest matches. */
    suspend fun receive(raw: ByteArray, hops: Int): Pair<Event, Boolean> {
        val now = nowSeconds()
        val e = Event.verify(raw, trust(), now)
        require(hops in 0..e.hops && now < e.expires)
        var ownerConfirmed = false
        val inserted =
            db.withTransaction {
                val duplicate = store.packet(e.id)
                if (duplicate != null) {
                    require(duplicate.digest == e.digest.hex())
                    if (hops > duplicate.hops) store.betterRoute(e.id, hops)
                    return@withTransaction false
                }
                val old = store.incident(e.incidentKey)
                if (e.source && old != null) {
                    require(old.type == e.incident.ordinal)
                    if (
                        old.own ||
                            old.kind == Kind.CANCEL.ordinal ||
                            e.revision < old.revision && e.kind != Kind.CANCEL
                    )
                        throw SupersededEvent()
                    require(e.revision != old.revision)
                }
                val limit =
                    if (e.source && e.kind != Kind.CANCEL) 8 * 1024 * 1024 else 9 * 1024 * 1024
                if (store.relayCount() >= 12000 || store.relayBytes() + raw.size > limit) {
                    prune(now)
                    // Retain incident markers so an evicted source revision cannot silently
                    // reappear.
                    while (store.relayCount() >= 12000 || store.relayBytes() + raw.size > limit) {
                        store.evict(requireNotNull(store.evictionCandidate(e.priority)))
                    }
                }
                putPacket(e, hops, false)
                if (e.source) {
                    old?.let { store.suppress(it.event) }
                    val row =
                        IncidentRow(
                            e.incidentKey,
                            e.id,
                            e.revision,
                            e.kind.ordinal,
                            e.incident.ordinal,
                            e.priority,
                            e.created,
                            e.expires,
                            false,
                            null,
                            null,
                            false,
                        )
                    store.incident(row)
                    responder()?.let { openForResponder(e, row, it, old) }
                    store.controls(row.id, now).forEach { p ->
                        val control = runCatching { parsed(p) }.getOrNull()
                        if (control != null && control.matches(e)) applyResponse(control, e)
                    }
                } else {
                    val target = store.packet(e.control!!.bytes(0).hex())
                    if (target != null) {
                        val source = parsed(target)
                        require(e.matches(source))
                        ownerConfirmed = applyResponse(e, source)
                    }
                }
                true
            }
        if (inserted) {
            changed.update { it + 1 }
            if (e.source) wakeGateway()
            if (ownerConfirmed) notifyDestinationConfirmed(app, e.incidentKey, trust().bySigner(e.author)!!.role == 0)
        }
        return e to inserted
    }

    private suspend fun openForResponder(
        e: Event,
        row: IncidentRow,
        identity: Identity,
        old: IncidentRow? = null,
    ) {
        val opened = runCatching { e.open(identity.box) }.getOrNull() ?: return
        val snapshot =
            if (e.kind == Kind.CANCEL) old?.snapshot
            else {
                val parsed = Snapshot.read(opened, nowSeconds())
                vault.seal(row.id, parsed.first.encode(parsed.second))
            }
        store.incident(row.copy(snapshot = snapshot, readable = true))
        if (store.latest(e.id, identity.signer.hex()) == null)
            createResponse(e, identity, Action.RECEIVED, "", snapshot)
    }

    private suspend fun createResponse(
        target: Event,
        identity: Identity,
        action: Action,
        outcome: String,
        privateSnapshot: ByteArray?,
    ) {
        val reply =
            privateSnapshot?.let {
                Snapshot.read(vault.open(target.incidentKey, it), nowSeconds()).second
            }
        val seq = (store.lastSequence(identity.signer.hex(), target.incidentKey) ?: 0L) + 1
        val e = Event.response(identity, trust(), target, reply, action, seq, outcome, nowSeconds())
        putPacket(e, e.hops, true)
        applyResponse(e, target)
    }

    suspend fun act(key: String, expected: Long, action: Action, outcome: String) {
        db.withTransaction {
            val row = requireNotNull(store.incident(key))
            require(
                row.readable && !row.own && row.revision == expected && row.expires > nowSeconds()
            )
            val identity = requireNotNull(responder())
            val target = parsed(requireNotNull(store.packet(row.event)))
            val prev =
                store.latest(row.event, identity.signer.hex())?.action ?: Action.RECEIVED.ordinal
            require(
                if (target.kind == Kind.CANCEL)
                    action == Action.REASSESS && prev == Action.RECEIVED.ordinal
                else
                    (prev == Action.RECEIVED.ordinal && action == Action.ACCEPTED) ||
                        (prev == Action.ACCEPTED.ordinal && action == Action.IN_PROGRESS) ||
                        (prev == Action.IN_PROGRESS.ordinal && action == Action.RESOLVED)
            )
            createResponse(target, identity, action, outcome, row.snapshot)
        }
        changed.update { it + 1 }
    }

    private suspend fun applyResponse(e: Event, target: Event): Boolean {
        require(e.matches(target))
        val c = e.control!!
        val row = store.incident(target.incidentKey)
        val authority = trust().bySigner(e.author)!!.role == 0
        val ownedRevision = row?.own == true && row.event == target.id
        val firstGatewayAfterField = ownedRevision && row!!.confirmed && authority && !store.hasGatewayResponse(target.id)
        val detail =
            if (row?.own == true && e.header.items(12).isNotEmpty()) {
                val identity = Identity.read(vault.open("key/" + row.id, row.identity!!))
                val body = Cbor.decode(e.open(identity.box))
                body.exact(0)
                require(body.str(0).toByteArray().size <= 240)
                require(c.num(2).toInt() != Action.RESOLVED.ordinal || body.str(0).isNotBlank())
                vault.seal("response/" + e.id, body.str(0).toByteArray())
            } else null
        store.response(
            ResponseRow(
                e.id,
                e.incidentKey,
                target.id,
                target.digest.hex(),
                e.author.hex(),
                c.num(3),
                c.num(2).toInt(),
                e.created,
                authority,
                detail,
            )
        )
        store.suppress(target.id)
        val firstConfirmation = store.confirm(target.id) == 1
        return ownedRevision && (firstConfirmation || firstGatewayAfterField)
    }

    suspend fun deleteOwnHistory(key: String) =
        db.withTransaction {
            val row = requireNotNull(store.incident(key))
            require(row.own && row.expires <= nowSeconds())
            store.deleteResponses(key)
            store.deletePackets(key)
            store.removeSecret("draft/$key")
            // Keep the minimal marker through its replay window; erase ownership and readable
            // metadata.
            store.incident(
                row.copy(own = false, identity = null, snapshot = null, readable = false)
            )
        }

    suspend fun report(id: String) =
        db.withTransaction {
            store.reported(id)
            store.reportIncident(id)
        }
}
