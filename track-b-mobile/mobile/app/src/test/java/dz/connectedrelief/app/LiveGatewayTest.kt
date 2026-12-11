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
                devices[1].receive(source.raw, 11)
                assertNull(devices[1].store.incident(request)!!.snapshot)
                devices[1].db.close()
                devices[1] = open(1)
                val relay = devices[1]
                val gateway = devices[2]
                gateway.receive(relay.store.packet(source.id)!!.raw, 10)
                assertNull(gateway.store.incident(request)!!.snapshot)
                val sync = Gateway(gateway)
                val authority = dir.members.single { it.role == 0 }.sign.hex()
                withTimeout(45000) {
                    do {
                        sync.sync(url!!)
                        for (packet in gateway.store.controls(request, nowSeconds())) {
                            relay.receive(packet.raw, 11)
                            victim.receive(relay.store.packet(packet.id)!!.raw, 10)
                        }
                        val status = victim.store.latest(source.id, authority)
                        val detail = status?.detail?.let { victim.vault.open("response/" + status.id, it).decodeToString() }
                        if (detail == "CR_STATE/TRIAGED") break
                        delay(200)
                    } while (true)
                }
                assertTrue(victim.store.incident(request)!!.confirmed)
                assertTrue(gateway.store.packet(source.id)!!.uploaded)
            }
        } finally {
            HttpsURLConnection.setDefaultSSLSocketFactory(original)
            devices.forEach { it.db.close() }
            names.forEach { app.deleteDatabase(it) }
        }
    }
}
