package dz.connectedrelief.app

import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import androidx.test.core.app.ApplicationProvider
import dz.connectedrelief.protocol.*
import java.io.File
import java.security.KeyStore
import java.security.cert.CertificateFactory
import javax.crypto.KeyGenerator
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.TrustManagerFactory
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.launch
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.*
import org.junit.Assume.assumeNotNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode

class LocalGatewayApp : ReliefApp() {
    override fun createRepository(): Repository {
        val group = File(requireNotNull(System.getenv("RELIEF_MESH_GROUP")))
        val dir = Directory.verify(File(group, "public/root.pub").readBytes(), File(group, "public/directory.cbor").readBytes())
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        return Repository(this, initialDirectory = dir, vault = Vault { key },
            scheduleUpload = { GatewayUploadJob.schedule(this) })
    }
}

/** Three independent Room databases, two interrupted local encounters and the actual HTTPS client. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28], application = LocalGatewayApp::class)
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class LiveGatewayTest {
    @Test
    fun statusReturnsThroughRestartedCarrier() {
        val url = System.getenv("RELIEF_TEST_ORIGIN")
        assumeNotNull(url)
        val group = File(requireNotNull(System.getenv("RELIEF_MESH_GROUP")))
        val dir = Directory.verify(File(group, "public/root.pub").readBytes(), File(group, "public/directory.cbor").readBytes())
        val ca = File(requireNotNull(System.getenv("RELIEF_TEST_CA"))).inputStream().use {
            CertificateFactory.getInstance("X.509").generateCertificate(it)
        }
        val store = KeyStore.getInstance(KeyStore.getDefaultType()).apply { load(null, null); setCertificateEntry("training", ca) }
        val trust = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm()).apply { init(store) }
        val tls = SSLContext.getInstance("TLS").apply { init(null, trust.trustManagers, null) }
        val original = HttpsURLConnection.getDefaultSSLSocketFactory()
        val app = ApplicationProvider.getApplicationContext<Application>()
        val wrapping = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val names = List(3) { "exchange-" + newId().hex() + ".db" }
        fun open(index: Int) = Repository(app, names[index], dir, Vault { wrapping })
        val devices = names.indices.map(::open).toMutableList()
        try {
            HttpsURLConnection.setDefaultSSLSocketFactory(tls.socketFactory)
            runBlocking {
                val victim = devices[0]
                val request = victim.submit(Incident.SOS, Snapshot(description = "Radio-isolated synthetic case"), null, null)
                val source = victim.store.packet(victim.store.incident(request)!!.event)!!
                encounter(victim, devices[1])
                assertTrue(victim.store.incident(request)!!.reported)
                assertFalse(victim.store.incident(request)!!.confirmed)
                assertTrue(devices[1].gatewayWake.tryReceive().isSuccess)
                assertNull(devices[1].store.incident(request)!!.snapshot)
                devices[1].db.close()
                devices[1] = open(1)
                val relay = devices[1]
                val gateway = devices[2]
                encounter(relay, gateway)
                assertNull(gateway.store.incident(request)!!.snapshot)
                val sync = Gateway(gateway)
                assertEquals(url, gateway.gatewayUrl)
                val authority = dir.members.single { it.role == 0 }.sign.hex()
                sync.sync(gateway.gatewayUrl)
                assertFalse(victim.store.incident(request)!!.confirmed)
                assertTrue(gateway.store.controls(request, nowSeconds()).any { it.kind == Kind.RECEIPT.ordinal })
                encounter(gateway, relay)
                relay.db.close()
                devices[1] = open(1)
                encounter(devices[1], victim)
                assertTrue(victim.store.incident(request)!!.confirmed)
                withTimeout(45000) {
                    do {
                        sync.sync(gateway.gatewayUrl)
                        encounter(gateway, devices[1])
                        encounter(devices[1], victim)
                        val status = victim.store.latest(source.id, authority)
                        val detail = status?.detail?.let { victim.vault.open("response/" + status.id, it).decodeToString() }
                        if (detail == "CR_STATE/TRIAGED") break
                        delay(200)
                    } while (true)
                }
                assertTrue(victim.store.incident(request)!!.confirmed)
                assertTrue(gateway.store.packet(source.id)!!.uploaded)

                // Pause and resume the actual gateway loop in the same app process.
                // An SOS arriving during the normal 20-second wait must wake it immediately.
                suspend fun startWorker() = launch { Gateway(gateway).loop() }.also {
                    withTimeout(10000) {
                        while (gateway.prefs.getLong("lastSync", 0) == 0L) delay(50)
                    }
                }
                gateway.prefs.edit().remove("lastSync").commit()
                startWorker().cancelAndJoin()
                gateway.prefs.edit().remove("lastSync").commit()
                val worker = startWorker()
                val second = victim.submit(Incident.SOS, Snapshot(description = "Two-phone return"), null, null)
                try {
                    encounter(victim, gateway)
                    val id = victim.store.incident(second)!!.event
                    withTimeout(10000) {
                        while (gateway.store.packet(id)?.uploaded != true) delay(50)
                    }
                } finally {
                    worker.cancelAndJoin()
                }
                encounter(victim, gateway)
                assertTrue(victim.store.incident(second)!!.confirmed)
                val notice = app.getSystemService(NotificationManager::class.java)
                    .activeNotifications.single { it.tag == second }
                assertEquals(app.getString(R.string.platform_received),
                    notice.notification.extras.getCharSequence(Notification.EXTRA_TEXT))

                // The normal application entry point must deliver without starting the radio service.
                val online = (app as LocalGatewayApp).repo
                assertFalse(online.prefs.getBoolean("relay", false))
                val direct = online.submit(Incident.SOS, Snapshot(description = "Online sender without a relay"), null, null)
                withTimeout(15000) {
                    while (online.store.incident(direct)?.confirmed != true) delay(50)
                }
                val directRow = online.store.incident(direct)!!
                assertFalse(directRow.reported)
                assertTrue(online.store.hasGatewayResponse(directRow.event))
                val manager = app.getSystemService(NotificationManager::class.java)
                withTimeout(5000) {
                    while (manager.activeNotifications.none { it.tag == direct && it.notification.channelId == DELIVERY_CHANNEL }) delay(50)
                }
            }
        } finally {
            HttpsURLConnection.setDefaultSSLSocketFactory(original)
            devices.forEach { it.db.close() }
            names.forEach { app.deleteDatabase(it) }
        }
    }
}
