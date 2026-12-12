package dz.connectedrelief.app

import android.app.Application
import androidx.test.platform.app.InstrumentationRegistry
import dz.connectedrelief.protocol.*
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

abstract class RepositoryContract {
    protected open fun repository(app: Application, name: String, dir: Directory) =
        Repository(app, name, dir)

    @Test
    fun durableDelayedDeliveryAndResponse() = runBlocking {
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
        val names = List(4) { "test-" + newId().hex() + ".db" }
        val repos = names.map { repository(app, it, dir) }.toMutableList()
        try {
            val a = repos[0]
            var b = repos[1]
            val c = repos[2]
            val d = repos[3]
            c.provision(responder.encode())
            val s = Snapshot(description = "Synthetic drill")
            val id = a.submit(Incident.SOS, s, null, null, operation = "first")
            assertEquals(id, a.submit(Incident.SOS, s, null, null, operation = "first"))
            val first = a.store.packet(a.store.incident(id)!!.event)!!
            a.store.rejectUpload(first.id)
            a.restoreGatewayQueue()
            assertTrue(a.store.uploads(now).any { it.id == first.id })
            a.store.rejectUpload(first.id)
            a.restoreGatewayQueue()
            assertTrue(a.store.packet(first.id)!!.rejected)
            b.receive(first.raw, 11)
            assertFalse(b.receive(first.raw, 11).second)
            assertNull(b.store.incident(id)!!.snapshot)
            b.db.close()
            b = repository(app, names[1], dir)
            repos[1] = b
            c.receive(b.store.packet(first.id)!!.raw, 10)
            val row = c.store.incident(id)!!
            assertEquals(s, c.snapshot(row))
            c.act(id, 1, Action.ACCEPTED, "")
            val responses = c.store.controls(id, now)
            assertEquals(2, responses.size)
            for (r in responses) {
                b.receive(r.raw, 11)
                a.receive(b.store.packet(r.id)!!.raw, 10)
            }
            assertTrue(a.store.incident(id)!!.confirmed)
            a.submit(Incident.SOS, s.copy(people = 2), id, 1)
            assertFalse(a.store.incident(id)!!.confirmed)
            val update = a.store.packet(a.store.incident(id)!!.event)!!
            d.receive(update.raw, 11)
            assertTrue(runCatching { d.receive(first.raw, 11) }.isFailure)
            a.submit(Incident.SOS, s, id, 2, cancel = true)
            val cancel = a.store.packet(a.store.incident(id)!!.event)!!
            c.receive(cancel.raw, 11)
            c.act(id, 3, Action.REASSESS, "")
            assertEquals(Kind.CANCEL.ordinal, c.store.incident(id)!!.kind)
            val other = a.submit(Incident.AID, Snapshot(severity = Severity.NORMAL), null, null)
            assertNotEquals(id, other)
            assertEquals(2, a.store.own().first().size)
        } finally {
            repos.forEach { it.db.close() }
            names.forEach { app.deleteDatabase(it) }
        }
    }

    @Test
    fun outOfOrderCancellationAndReceipt() = runBlocking {
        val app =
            InstrumentationRegistry.getInstrumentation().targetContext.applicationContext
                as Application
        val who = Identity.new()
        val authority = Identity.new()
        val now = nowSeconds()
        val dir =
            Directory(
                now - 60,
                now + 86400,
                listOf(Recipient(authority.signer, authority.encryption, 0)),
                1,
            )
        val name = "test-" + newId().hex() + ".db"
        val repo = repository(app, name, dir)
        try {
            val id = newId()
            val first = Event.source(who, dir, id, 1, Kind.CREATE, Incident.AID, Snapshot(), now)
            val receipt =
                Event.response(authority, dir, first, who.encryption, Action.RECEIVED, 1, "", now)
            repo.receive(receipt.raw, 5)
            repo.receive(first.raw, 2)
            assertTrue(repo.store.incident(first.incidentKey)!!.confirmed)
            assertNull(repo.store.offer(first.id, now))
            val late = newId()
            val cancel = Event.source(who, dir, late, 2, Kind.CANCEL, Incident.SOS, Snapshot(), now)
            repo.receive(cancel.raw, 1)
            val create = Event.source(who, dir, late, 1, Kind.CREATE, Incident.SOS, Snapshot(), now)
            assertTrue(runCatching { repo.receive(create.raw, 1) }.isFailure)
            val expired =
                Event.source(
                    who,
                    dir,
                    newId(),
                    1,
                    Kind.CREATE,
                    Incident.SOS,
                    Snapshot(),
                    now - 10,
                    ttl = 1,
                )
            assertTrue(runCatching { repo.receive(expired.raw, 0) }.isFailure)
        } finally {
            repo.db.close()
            app.deleteDatabase(name)
        }
    }
}
