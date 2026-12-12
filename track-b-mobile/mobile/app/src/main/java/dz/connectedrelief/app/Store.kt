package dz.connectedrelief.app

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import androidx.room.*
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import kotlinx.coroutines.flow.Flow

@Entity(
    tableName = "packets",
    indices = [Index("incident"), Index("expires"), Index(value = ["forward", "priority"])],
)
data class Packet(
    @PrimaryKey val id: String,
    val incident: String,
    val revision: Long,
    val kind: Int,
    val digest: String,
    val raw: ByteArray,
    val hops: Int,
    val priority: Int,
    val created: Long,
    val expires: Long,
    val local: Boolean,
    val forward: Boolean = true,
    val reported: Boolean = false,
    val uploaded: Boolean = false,
    @ColumnInfo(defaultValue = "0") val uploadAttempts: Int = 0,
    @ColumnInfo(defaultValue = "0") val nextUpload: Long = 0,
    @ColumnInfo(defaultValue = "0") val rejected: Boolean = false,
)

@Entity(tableName = "incidents")
data class IncidentRow(
    @PrimaryKey val id: String,
    val event: String,
    val revision: Long,
    val kind: Int,
    val type: Int,
    val priority: Int,
    val updated: Long,
    val expires: Long,
    val own: Boolean,
    val snapshot: ByteArray?,
    val identity: ByteArray?,
    val readable: Boolean,
    val confirmed: Boolean = false,
    val reported: Boolean = false,
)

@Entity(tableName = "responses", indices = [Index("incident"), Index("target")])
data class ResponseRow(
    @PrimaryKey val id: String,
    val incident: String,
    val target: String,
    val digest: String,
    val signer: String,
    val sequence: Long,
    val action: Int,
    val time: Long,
    val authority: Boolean,
    val detail: ByteArray?,
)

@Entity(tableName = "secrets")
data class Secret(@PrimaryKey val name: String, val value: ByteArray)

data class Revision(val id: String, val revision: Long, val kind: Int, val created: Long)

private const val INCIDENT_LIST =
    "SELECT id,event,revision,kind,type,priority,updated,expires,own,NULL AS snapshot,NULL AS identity,readable,confirmed,reported FROM incidents "

@Dao
interface Store {
    @Query(INCIDENT_LIST + "WHERE own=1 ORDER BY updated DESC") fun own(): Flow<List<IncidentRow>>

    @Query(INCIDENT_LIST + "WHERE own=0 AND readable=1 ORDER BY priority DESC,updated ASC")
    fun inbox(): Flow<List<IncidentRow>>

    @Query(
        "SELECT * FROM responses WHERE incident=:key ORDER BY authority DESC, signer, sequence DESC"
    )
    fun responses(key: String): Flow<List<ResponseRow>>

    @Query(
        "SELECT id,revision,kind,created FROM packets WHERE incident=:key AND kind<=2 ORDER BY revision DESC"
    )
    fun revisions(key: String): Flow<List<Revision>>

    @Query("DELETE FROM packets WHERE incident=:key") suspend fun deletePackets(key: String)

    @Query("DELETE FROM responses WHERE incident=:key") suspend fun deleteResponses(key: String)

    @Query("SELECT * FROM incidents WHERE id=:key")
    fun observeIncident(key: String): Flow<IncidentRow?>

    @Query("SELECT * FROM incidents WHERE id=:key") suspend fun incident(key: String): IncidentRow?

    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun incident(row: IncidentRow)

    @Insert suspend fun insert(row: Packet)

    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun response(row: ResponseRow)

    @Query("SELECT * FROM packets WHERE id=:id") suspend fun packet(id: String): Packet?

    @Query("SELECT digest FROM packets WHERE id=:id") suspend fun digest(id: String): String?

    @Query(
        "SELECT * FROM packets WHERE forward=1 AND hops>0 AND expires>:now ORDER BY priority DESC,created,id LIMIT 32 OFFSET :offset"
    )
    suspend fun inventory(now: Long, offset: Int): List<Packet>

    @Query("SELECT * FROM packets WHERE forward=1 AND hops>0 AND expires>:now AND id=:id")
    suspend fun offer(id: String, now: Long): Packet?

    @Query("UPDATE packets SET forward=0 WHERE id=:id") suspend fun suppress(id: String)

    @Query("UPDATE packets SET hops=MAX(hops,:hops) WHERE id=:id")
    suspend fun betterRoute(id: String, hops: Int)

    @Query("UPDATE packets SET reported=1 WHERE id=:id") suspend fun reported(id: String)

    @Query("UPDATE incidents SET reported=1 WHERE event=:id") suspend fun reportIncident(id: String)

    @Query("UPDATE incidents SET confirmed=1 WHERE event=:id AND confirmed=0")
    suspend fun confirm(id: String): Int

    @Query(
        "SELECT * FROM packets WHERE incident=:key AND kind>=3 AND expires>:now ORDER BY created LIMIT 256"
    )
    suspend fun controls(key: String, now: Long): List<Packet>

    @Query("SELECT MAX(sequence) FROM responses WHERE signer=:signer AND incident=:key")
    suspend fun lastSequence(signer: String, key: String): Long?

    @Query(
        "SELECT * FROM responses WHERE target=:target AND signer=:signer ORDER BY sequence DESC LIMIT 1"
    )
    suspend fun latest(target: String, signer: String): ResponseRow?

    @Query("SELECT EXISTS(SELECT 1 FROM responses WHERE target=:target AND authority=1)")
    suspend fun hasGatewayResponse(target: String): Boolean

    @Query("SELECT COUNT(*) FROM packets WHERE local=0") fun carried(): Flow<Int>

    @Query("SELECT COUNT(*) FROM packets WHERE reported=1") fun forwarded(): Flow<Int>

    @Query("SELECT COALESCE(SUM(length(raw)),0) FROM packets WHERE local=0")
    suspend fun relayBytes(): Long

    @Query("SELECT COUNT(*) FROM packets WHERE local=0") suspend fun relayCount(): Int

    @Query(
        """SELECT id FROM packets WHERE local=0 AND kind<2 AND
        incident NOT IN (SELECT id FROM incidents WHERE readable=1 OR own=1)
        AND (forward=0 OR priority<:incoming) ORDER BY forward,priority,created LIMIT 1"""
    )
    suspend fun evictionCandidate(incoming: Int): String?

    @Query("DELETE FROM packets WHERE id=:id AND local=0") suspend fun evict(id: String)

    @Query(
        "SELECT * FROM packets WHERE local=0 AND kind<=2 AND expires>:now ORDER BY id LIMIT 32 OFFSET :offset"
    )
    suspend fun pendingRead(now: Long, offset: Int): List<Packet>

    @Query(
        "DELETE FROM packets WHERE local=0 AND expires<=:now AND kind<2 AND incident NOT IN (SELECT id FROM incidents WHERE readable=1)"
    )
    suspend fun clearExpired(now: Long)

    @Query(
        "DELETE FROM packets WHERE local=0 AND expires<:cutoff AND incident NOT IN (SELECT id FROM incidents WHERE own=1 OR readable=1)"
    )
    suspend fun prunePackets(cutoff: Long)

    @Query(
        "DELETE FROM responses WHERE time<:cutoff AND incident NOT IN (SELECT id FROM incidents WHERE own=1 OR readable=1)"
    )
    suspend fun pruneResponses(cutoff: Long)

    @Query("DELETE FROM incidents WHERE own=0 AND readable=0 AND expires<:cutoff")
    suspend fun pruneMarkers(cutoff: Long)

    @Query(
        "SELECT * FROM packets WHERE uploaded=0 AND rejected=0 AND nextUpload<=:now AND expires>:now ORDER BY nextUpload, priority DESC,created LIMIT 16"
    )
    suspend fun uploads(now: Long): List<Packet>

    @Query("SELECT EXISTS(SELECT 1 FROM packets WHERE uploaded=0 AND rejected=0 AND expires>:now)")
    suspend fun hasPendingUploads(now: Long): Boolean

    @Query("UPDATE packets SET uploadAttempts=uploadAttempts+1, nextUpload=:next WHERE id=:id")
    suspend fun retryUpload(id: String, next: Long)

    @Query("UPDATE packets SET rejected=1 WHERE id=:id")
    suspend fun rejectUpload(id: String)

    @Query("UPDATE packets SET rejected=0, nextUpload=0, uploadAttempts=0 WHERE rejected=1 AND uploaded=0 AND expires>:now")
    suspend fun requeueRejected(now: Long)

    @Query("UPDATE packets SET uploaded=1 WHERE id=:id") suspend fun uploaded(id: String)

    @Query("SELECT id FROM incidents WHERE expires>:now ORDER BY id LIMIT 32 OFFSET :offset")
    suspend fun subscriptions(now: Long, offset: Int): List<String>

    @Query("SELECT value FROM secrets WHERE name=:name")
    suspend fun secret(name: String): ByteArray?

    @Insert(onConflict = OnConflictStrategy.REPLACE) suspend fun secret(row: Secret)

    @Query("DELETE FROM secrets WHERE name=:name") suspend fun removeSecret(name: String)
}

@Database(
    entities = [Packet::class, IncidentRow::class, ResponseRow::class, Secret::class],
    version = 2,
    autoMigrations = [AutoMigration(from = 1, to = 2)],
)
abstract class ReliefDb : RoomDatabase() {
    abstract fun store(): Store
}

private fun deviceWrappingKey(): SecretKey {
    val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
    return (store.getKey("relief-local-v1", null) as? SecretKey)
        ?: KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(
                        "relief-local-v1",
                        KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
                    )
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build()
            )
            generateKey()
        }
}

class Vault(keyProvider: () -> SecretKey = ::deviceWrappingKey) {
    private val key: SecretKey by lazy(keyProvider)

    fun seal(label: String, data: ByteArray): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.ENCRYPT_MODE, key)
            updateAAD(label.toByteArray())
            iv + doFinal(data)
        }

    fun open(label: String, data: ByteArray): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").run {
            init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, data.copyOfRange(0, 12)))
            updateAAD(label.toByteArray())
            doFinal(data, 12, data.size - 12)
        }
}
