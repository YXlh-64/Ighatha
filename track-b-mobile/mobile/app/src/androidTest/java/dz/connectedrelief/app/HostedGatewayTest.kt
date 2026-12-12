package dz.connectedrelief.app

import android.app.Application
import android.app.NotificationManager
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import android.util.Base64
import dz.connectedrelief.protocol.Incident
import dz.connectedrelief.protocol.Kind
import dz.connectedrelief.protocol.Snapshot
import dz.connectedrelief.protocol.nowSeconds
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.delay
import kotlinx.coroutines.withTimeout
import java.net.URI
import java.security.KeyStore
import java.security.cert.CertificateFactory
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test
import org.junit.runner.RunWith

/** Opt in with an explicit drill ID to submit one labelled test SOS to the APK's gateway. */
@RunWith(AndroidJUnit4::class)
class HostedGatewayTest {
    /** Local-only drill for a single phone, with the test server's explicit public CA. */
    @Test
    fun onlineSenderWithoutPeer() = runBlocking {
        val args = InstrumentationRegistry.getArguments()
        val ca = args.getString("wabelLoopbackCa")
        assumeNotNull(ca)
        require(URI(BuildConfig.GATEWAY_ORIGIN).host == "127.0.0.1")
        val cert = CertificateFactory.getInstance("X.509")
            .generateCertificate(Base64.decode(ca, Base64.DEFAULT).inputStream())
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply {
            load(null, null)
            setCertificateEntry("drill", cert)
        }
        val managers = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(store) }
        val tls = SSLContext.getInstance("TLS").apply { init(null, managers.trustManagers, null) }
        val original = HttpsURLConnection.getDefaultSSLSocketFactory()
        try {
            HttpsURLConnection.setDefaultSSLSocketFactory(tls.socketFactory)
            val app = InstrumentationRegistry.getInstrumentation().targetContext.applicationContext as ReliefApp
            val sender = app.repo
            assertFalse(sender.prefs.getBoolean("relay", false))
            val id = sender.submit(Incident.SOS, Snapshot(description = "Local direct delivery test"), null, null)
            withTimeout(30000) {
                while (sender.store.incident(id)?.confirmed != true) delay(100)
            }
            val row = requireNotNull(sender.store.incident(id))
            assertFalse(row.reported)
            assertTrue(sender.store.hasGatewayResponse(row.event))
            val manager = app.getSystemService(NotificationManager::class.java)
            withTimeout(5000) {
                while (manager.activeNotifications.none { it.tag == id && it.notification.channelId == DELIVERY_CHANNEL }) delay(50)
            }
        } finally {
            HttpsURLConnection.setDefaultSSLSocketFactory(original)
        }
    }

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
