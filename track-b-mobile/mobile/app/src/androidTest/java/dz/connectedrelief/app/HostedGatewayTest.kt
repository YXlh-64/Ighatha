package dz.connectedrelief.app

import android.app.Application
import android.app.NotificationManager
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dz.connectedrelief.protocol.Incident
import dz.connectedrelief.protocol.Kind
import dz.connectedrelief.protocol.Snapshot
import dz.connectedrelief.protocol.nowSeconds
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test
import org.junit.runner.RunWith

/** Opt in with an explicit drill ID to submit one labelled test SOS to the APK's gateway. */
@RunWith(AndroidJUnit4::class)
class HostedGatewayTest {
    @Test
    fun carrierReturnsHostedReceipt() = runBlocking {
        val drill = InstrumentationRegistry.getArguments().getString("wabelGatewayDrill")
        assumeNotNull(drill)
        require(drill != null && drill.matches(Regex("[A-Za-z0-9_-]{1,32}")))
        val app = InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as Application
        val sender = Repository(app, "drill-$drill-sender.db")
        val carrier = Repository(app, "drill-$drill-carrier.db")
        try {
            val id = sender.submit(Incident.SOS, Snapshot(description = "TEST ONLY - no response needed. Relay receipt $drill"),
                null, null, operation = drill)
            val event = requireNotNull(sender.store.incident(id)).event
            encounter(sender, carrier)
            assertTrue(requireNotNull(sender.store.incident(id)).reported)
            assertNull(requireNotNull(carrier.store.incident(id)).snapshot)
            assertEquals(BuildConfig.GATEWAY_ORIGIN, carrier.gatewayUrl)
            Gateway(carrier).sync(carrier.gatewayUrl)
            assertTrue(requireNotNull(carrier.store.packet(event)).uploaded)
            assertTrue(carrier.store.controls(id, nowSeconds()).any { it.kind == Kind.RECEIPT.ordinal })
            encounter(carrier, sender)
            assertTrue(requireNotNull(sender.store.incident(id)).confirmed)
            val notice = app.getSystemService(NotificationManager::class.java).activeNotifications.single { it.tag == id }
            assertEquals(DELIVERY_CHANNEL, notice.notification.channelId)
        } finally {
            sender.db.close()
            carrier.db.close()
        }
    }
}
