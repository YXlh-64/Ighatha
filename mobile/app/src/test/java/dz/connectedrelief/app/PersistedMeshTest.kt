package dz.connectedrelief.app

import android.app.Application
import dz.connectedrelief.protocol.Directory
import javax.crypto.KeyGenerator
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
}
