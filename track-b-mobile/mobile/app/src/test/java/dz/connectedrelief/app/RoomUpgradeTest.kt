package dz.connectedrelief.app

import android.app.Application
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import dz.connectedrelief.protocol.Directory
import dz.connectedrelief.protocol.Event
import dz.connectedrelief.protocol.hex
import kotlinx.coroutines.runBlocking
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.SQLiteMode
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28])
@SQLiteMode(SQLiteMode.Mode.NATIVE)
class RoomUpgradeTest {
    @Test
    fun queuedVersionOnePacketSurvivesUpgrade() = runBlocking {
        val app = ApplicationProvider.getApplicationContext<Application>()
        val schema = JSONObject(File(System.getProperty("relief.v1Schema")!!).readText()).getJSONObject("database")
        val name = "v1-migration-test.db"
        val golden = File(System.getProperty("relief.golden")!!)
        val now = File(golden, "time.txt").readText().trim().toLong()
        val dir = Directory.verify(File(golden,"root.pub").readBytes(), File(golden,"directory.cbor").readBytes())
        val event = Event.verify(File(golden,"source.cbor").readBytes(), dir, now)
        app.openOrCreateDatabase(name, 0, null).use { old ->
            val entities = schema.getJSONArray("entities")
            for (i in 0 until entities.length()) {
                val entity = entities.getJSONObject(i)
                val table = entity.getString("tableName")
                fun execute(sql: String) = old.execSQL(sql.replace("${'$'}{TABLE_NAME}", table))
                execute(entity.getString("createSql"))
                val indexes = entity.optJSONArray("indices") ?: org.json.JSONArray()
                for (j in 0 until indexes.length()) execute(indexes.getJSONObject(j).getString("createSql"))
            }
            val setup = schema.getJSONArray("setupQueries")
            for (i in 0 until setup.length()) old.execSQL(setup.getString(i))
            old.execSQL("INSERT INTO packets (id,incident,revision,kind,digest,raw,hops,priority,created,expires,local,forward,reported,uploaded) VALUES (?,?,?,?,?,?,?,?,?,?,1,1,0,0)",
                arrayOf(event.id,event.incidentKey,event.revision,event.kind.ordinal,event.digest.hex(),event.raw,event.hops,event.priority,event.created,event.expires))
            old.version = 1
        }
        val current = Room.databaseBuilder(app, ReliefDb::class.java, name).build()
        try {
            val packet = current.store().uploads(now).single()
            assertArrayEquals(event.raw,packet.raw)
            assertEquals(event.id,packet.id)
            assertEquals(event.digest.hex(),packet.digest)
            assertEquals(0,packet.uploadAttempts)
            assertEquals(0L,packet.nextUpload)
            assertFalse(packet.rejected)
            assertFalse(packet.uploaded)
        } finally {
            current.close()
            app.deleteDatabase(name)
        }
        Unit
    }
}
