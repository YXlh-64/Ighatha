package dz.connectedrelief.app

import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import androidx.test.core.app.ApplicationProvider
import dz.connectedrelief.protocol.*
import javax.crypto.KeyGenerator
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode

/**
 * Runs the device contract against Room and native SQLite. Keystore hardware is replaced by a
 * process-local AES key in this host test only.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class PersistedMeshTest : RepositoryContract() {
    private val testKey = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()

    override fun repository(app: Application, name: String, dir: Directory) =
        Repository(app, name, dir, Vault { testKey })

    @Test
    fun ownerSeesFirstFieldAndPlatformConfirmationsOnlyForTheCurrentRevision() = runBlocking {
        val app = ApplicationProvider.getApplicationContext<Application>()
        val manager = app.getSystemService(NotificationManager::class.java)
        val authority = Identity.new()
        val responder = Identity.new()
        val now = nowSeconds()
        val dir = Directory(now - 60, now + 86400,
            listOf(Recipient(authority.signer, authority.encryption, 0),
                Recipient(responder.signer, responder.encryption, 1)), 1)
        val sender = repository(app, "sender-" + newId().hex(), dir)
        val carrier = repository(app, "carrier-" + newId().hex(), dir)
        try {
            val key = sender.submit(Incident.SOS, Snapshot(), null, null)
            suspend fun receipt(signer: Identity = authority, sequence: Long = 1): Event {
                val row = sender.store.incident(key)!!
                val target = sender.parsed(sender.store.packet(row.event)!!)
                val reply = Snapshot.read(target.open(signer.box), now).second
                return Event.response(signer, dir, target, reply, Action.RECEIVED, sequence, "", now)
            }
            val previous = receipt()
            sender.submit(Incident.SOS, Snapshot(people = 2), key, 1)
            val current = receipt()
            val active = sender.store.incident(key)!!
            sender.report(active.event)
            carrier.receive(sender.store.packet(active.event)!!.raw, 11)
            carrier.receive(current.raw, 12)
            sender.receive(previous.raw, 11)
            assertFalse(sender.store.incident(key)!!.confirmed)
            assertTrue(manager.activeNotifications.isEmpty())
            sender.receive(receipt(responder).raw, 11)
            val fieldNotice = manager.activeNotifications.single()
            manager.cancel(fieldNotice.tag, fieldNotice.id)
            sender.receive(current.raw, 11)
            val notice = manager.activeNotifications.single()
            assertEquals(app.getString(R.string.platform_received), notice.notification.extras.getCharSequence(Notification.EXTRA_TEXT))
            assertEquals(DELIVERY_CHANNEL, notice.notification.channelId)
            assertEquals(Notification.VISIBILITY_SECRET, notice.notification.visibility)
            assertTrue(sender.store.incident(key)!!.confirmed)
            manager.cancel(notice.tag, notice.id)
            sender.receive(current.raw, 11)
            sender.receive(receipt(sequence = 2).raw, 11)
            assertTrue(manager.activeNotifications.isEmpty())
        } finally {
            sender.db.close()
            carrier.db.close()
        }
    }
}
