package dz.connectedrelief.app

import android.app.Application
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

/** Three independent Room databases, two interrupted local encounters and the actual HTTPS client. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class LiveGatewayTest {
    /** Only the radio carrier is simulated. Both sides run the production frame exchange and Room spool. */
    private suspend fun encounter(left: Repository, right: Repository) {
        val toLeft = ArrayDeque<ByteArray>()
        val toRight = ArrayDeque<ByteArray>()
        var clock = 0L
        val a = Exchange(left.relaySpool(), { clock }, { toRight.addLast(it) })
        val b = Exchange(right.relaySpool(), { clock }, { toLeft.addLast(it) })
        a.start()
        b.start()
        repeat(8) {
            while (toLeft.isNotEmpty() || toRight.isNotEmpty()) {
                if (toLeft.isNotEmpty()) a.receive(toLeft.removeFirst())
                if (toRight.isNotEmpty()) b.receive(toRight.removeFirst())
            }
            clock += 400
            a.tick()
            b.tick()
        }
    }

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
            }
        } finally {
            HttpsURLConnection.setDefaultSSLSocketFactory(original)
            devices.forEach { it.db.close() }
            names.forEach { app.deleteDatabase(it) }
        }
    }
}
