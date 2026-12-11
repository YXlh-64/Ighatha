package dz.connectedrelief.app

import android.view.View
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import dz.connectedrelief.protocol.*
import javax.crypto.KeyGenerator
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

class ScreenTestApp : ReliefApp() {
    override val repo by lazy {
        val now = nowSeconds()
        val destination = Identity.new()
        val dir =
            Directory(
                now - 60,
                now + 86400,
                listOf(Recipient(destination.signer, destination.encryption, 0)),
                1,
            )
        val wrappingKey = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        Repository(this, "ui-test-" + newId().hex() + ".db", dir, Vault { wrappingKey })
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28], application = ScreenTestApp::class)
class RequestScreenTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test
    @Config(qualifiers = "en")
    fun sosQuickFlowSavesWithoutLongFormAndDisplaysTimeline() {
        ui.onNodeWithText("Send an SOS").performClick()
        ui.onNodeWithText("Send SOS").assertIsDisplayed()
        ui.onNodeWithText("Current location").assertIsDisplayed()
        ui.onNodeWithText("Emergency priority").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("Critical").performScrollTo().performClick()
        ui.onNodeWithText("Send SOS").performClick()
        ui.onNodeWithText("Confirm SOS").assertIsDisplayed()

        val repo = (ui.activity.application as ScreenTestApp).repo
        assertEquals(0, runBlocking { repo.store.own().first().size })

        ui.onNodeWithText("Confirm and save").performClick()
        ui.waitUntil(10000) {
            ui.onAllNodesWithText("Request progress").fetchSemanticsNodes().isNotEmpty()
        }
        ui.onNodeWithText("Saved locally").assertExists()
        ui.onNodeWithText("Relayed").assertExists()
        ui.onNodeWithText("Destination received").assertExists()
        ui.onNodeWithText("Confirmed").assertExists()

        val saved = runBlocking { repo.store.own().first().single() }
        assertEquals(Incident.SOS.ordinal, saved.type)
        assertEquals(false, saved.confirmed)
        assertEquals(Repository.SOS_LIFETIME_HOURS * 3600L, saved.expires - saved.updated)

        // Verify timeline reflects real STORED_ACK relay transition without faking destination confirmation
        runBlocking { repo.report(saved.event) }
        ui.waitUntil(10000) {
            ui.onAllNodesWithText("Another device stored an encrypted copy. This does not confirm rescue teams have received it.")
                .fetchSemanticsNodes()
                .isNotEmpty()
        }
        assertEquals(false, runBlocking { repo.store.incident(saved.id)!!.confirmed })
    }

    @Test
    @Config(qualifiers = "ar-rDZ")
    fun aidFormOpensInArabicRtlWithStickySubmit() {
        assertEquals(View.LAYOUT_DIRECTION_RTL, ui.activity.resources.configuration.layoutDirection)
        ui.onNodeWithText("طلب إغاثة").performClick()
        ui.onNodeWithText("درجة الخطورة").assertExists()
        ui.onNodeWithText("مراجعة الطلب").assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "en")
    fun settingsIncludesGatewayAddressAndSeparateLifetimesEnforced() {
        val repo = (ui.activity.application as ScreenTestApp).repo
        ui.onNodeWithText("Settings").performClick()
        ui.onNodeWithText("Language").assertIsDisplayed()
        ui.onNodeWithText("Aid request lifetime").assertIsDisplayed()
        ui.onNodeWithText("Gateway / Backend address").performScrollTo().assertIsDisplayed()
        assertTrue(ui.onAllNodesWithText("Field responder").fetchSemanticsNodes().isEmpty())

        ui.onNodeWithText("HTTPS address").performScrollTo().performTextInput("https://relief.example.org:8443/")
        ui.onNodeWithText("Save address").performScrollTo().performClick()
        assertEquals("https://relief.example.org:8443", repo.prefs.getString("gateway", ""))
        ui.onNodeWithText("Gateway address saved.").performScrollTo().assertIsDisplayed()

        ui.onNodeWithText("6h").performScrollTo().performClick()
        assertEquals(6, repo.prefs.getInt("hours", 24))

        runBlocking {
            val aidKey = repo.submit(Incident.AID, Snapshot(), null, null)
            val sosKey = repo.submit(Incident.SOS, Snapshot(), null, null)
            val aid = repo.store.incident(aidKey)!!
            val sos = repo.store.incident(sosKey)!!
            assertEquals(6L * 3600L, aid.expires - aid.updated)
            assertEquals(Repository.SOS_LIFETIME_HOURS * 3600L, sos.expires - sos.updated)
            assertTrue(sos.expires < aid.expires)
        }
    }

    @Test
    @Config(qualifiers = "en")
    fun networkDemoExcludedFromBottomNavAndOpensFromDemoChip() {
        assertTrue(ui.onAllNodesWithText("Network").fetchSemanticsNodes().isEmpty())
        ui.onNodeWithText("Training demo").performClick()
        ui.onNodeWithText("DEMO ONLY").assertIsDisplayed()
        ui.onNodeWithText("Mesh network demo").assertIsDisplayed()
        ui.onNodeWithText("Multi-hop propagation pathway").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("Next hop").performScrollTo().performClick()
        ui.onNodeWithText("Back").performClick()
        ui.onNodeWithText("Send an SOS").assertIsDisplayed()
    }
}
