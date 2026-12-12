package dz.connectedrelief.app

import android.view.View
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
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
    val fieldIdentity = Identity.new()
    override val repo by lazy {
        val now = nowSeconds()
        val destination = Identity.new()
        val dir =
            Directory(
                now - 60,
                now + 86400,
                listOf(
                    Recipient(destination.signer, destination.encryption, 0),
                    Recipient(fieldIdentity.signer, fieldIdentity.encryption, 1),
                ),
                1,
            )
        val wrappingKey = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        Repository(this, "ui-test-" + newId().hex() + ".db", dir, Vault { wrappingKey })
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [28], application = ScreenTestApp::class)
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class RequestScreenTest {
    private fun capture(name: String) {
        val path = System.getProperty("relief.evidence") ?: return
        ui.runOnIdle {
            val dialog = org.robolectric.shadows.ShadowDialog.getLatestDialog()
            val view = if (dialog?.isShowing == true) dialog.window!!.decorView else ui.activity.window.decorView
            val bitmap = android.graphics.Bitmap.createBitmap(view.width, view.height, android.graphics.Bitmap.Config.ARGB_8888)
            view.draw(android.graphics.Canvas(bitmap))
            val directory = java.io.File(path).apply { mkdirs() }
            java.io.File(directory, "$name.png").outputStream().use {
                check(bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 90, it))
            }
        }
    }

    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test
    @Config(qualifiers = "en")
    fun gatewaySettingsFollowTheApkConfiguration() {
        val repo = (ui.activity.application as ScreenTestApp).repo
        val origin = BuildConfig.GATEWAY_ORIGIN
        val previous = "https://previous.example.invalid"
        assertEquals(origin, repo.gatewayUrl)
        repo.prefs.edit().putString("gateway", previous).apply()
        ui.onNodeWithText("Settings").performClick()
        if (origin.isEmpty()) {
            assertEquals(previous, repo.gatewayUrl)
            val address = ui.onNodeWithText("HTTPS address")
            address.performScrollTo().performTextReplacement("https://manual.example.invalid")
            ui.onNodeWithText("Save address").performScrollTo().performClick()
            assertEquals("https://manual.example.invalid", repo.gatewayUrl)
        } else {
            assertEquals(origin, repo.gatewayUrl)
            ui.onNodeWithText(origin).performScrollTo().assertIsDisplayed()
            ui.onNodeWithText("Pause online sync").performScrollTo().performClick()
            assertEquals("", repo.gatewayUrl)
            ui.onNodeWithText("Enable online sync").performScrollTo().performClick()
            assertEquals(origin, repo.gatewayUrl)
            repo.prefs.edit().remove("deploymentGatewayEnabled").putString("gateway", "").apply()
            assertEquals("", repo.gatewayUrl)
        }
    }

    @Test
    @Config(qualifiers = "en")
    fun sosQuickFlowSavesWithoutLongFormAndDisplaysTimeline() {
        ui.onNodeWithText("Enable relay").assertExists()
        capture("android-home-en")
        ui.onNodeWithText("Send an SOS").performClick()
        ui.onNodeWithText("Send SOS").assertIsDisplayed()
        ui.onNodeWithText("Current location").assertIsDisplayed()
        ui.onNodeWithText("Emergency priority").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("Critical").performScrollTo().performClick()
        ui.onNodeWithText("Send SOS").performClick()
        ui.onNodeWithText("Confirm SOS").assertIsDisplayed()
        capture("android-confirm-en")

        val repo = (ui.activity.application as ScreenTestApp).repo
        assertEquals(0, runBlocking { repo.store.own().first().size })

        ui.onNodeWithText("Confirm and save").performClick()
        ui.waitUntil(10000) {
            ui.onAllNodesWithText("Request progress").fetchSemanticsNodes().isNotEmpty()
        }
        org.robolectric.Shadows.shadowOf(ui.activity.application).grantPermissions(*radioPermissions())
        ui.onNodeWithText("Enable relay").performScrollTo().performClick()
        ui.onNodeWithText("Pause relay").assertExists()
        assertTrue(repo.prefs.getBoolean("relay", false))
        capture("android-saved-en")
        ui.onNodeWithText("Saved locally").assertExists()
        ui.onNodeWithText("Relayed").assertDoesNotExist()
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
    @Config(qualifiers = "ar-rDZ-w360dp-h640dp")
    fun largeArabicTextStillAllowsReview() {
        org.robolectric.RuntimeEnvironment.setFontScale(1.5f)
        ui.activityRule.scenario.recreate()
        assertEquals(1.5f, ui.activity.resources.configuration.fontScale, 0.01f)
        ui.onNodeWithText("طلب إغاثة").performScrollTo().performClick()
        ui.onNodeWithText("مراجعة الطلب").assertIsDisplayed()
        capture("android-large-ar")
    }

    @Test
    @Config(qualifiers = "ar-rDZ")
    fun aidFormOpensInArabicRtlWithStickySubmit() {
        assertEquals(View.LAYOUT_DIRECTION_RTL, ui.activity.resources.configuration.layoutDirection)
        capture("android-home-ar")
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

        if (BuildConfig.GATEWAY_ORIGIN.isEmpty()) {
            ui.onNodeWithText("HTTPS address").performScrollTo().performTextInput("https://relief.example.org:8443/")
            ui.onNodeWithText("Save address").performScrollTo().performClick()
            assertEquals("https://relief.example.org:8443", repo.prefs.getString("gateway", ""))
            ui.onNodeWithText("Gateway address saved.").performScrollTo().assertIsDisplayed()
        }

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
    fun responderSetupIsInSettingsAndInboxRequiresCredential() {
        assertTrue(ui.onAllNodesWithText("Import credential").fetchSemanticsNodes().isEmpty())
        ui.onNodeWithText("Settings").performClick()
        ui.onNodeWithText("Field responder").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText("Import credential").performScrollTo().assertIsDisplayed()
        assertTrue(ui.onAllNodesWithText("Open responder inbox").fetchSemanticsNodes().isEmpty())
    }

    @Test
    @Config(qualifiers = "en")
    fun homeShowsBothRequestActions() {
        ui.onNodeWithText("Send an SOS").assertIsDisplayed()
        ui.onNodeWithText("Request aid").assertIsDisplayed()
        assertTrue(ui.onAllNodesWithText("Network").fetchSemanticsNodes().isEmpty())
    }

    @Test
    @Config(qualifiers = "en")
    fun provisionedResponderCanOpenInboxAndReturnHome() {
        val app = ui.activity.application as ScreenTestApp
        runBlocking { app.repo.provision(app.fieldIdentity.encode()) }
        ui.onNodeWithText("Settings").performClick()
        ui.waitUntil(10000) {
            ui.onAllNodesWithText("Open responder inbox").fetchSemanticsNodes().isNotEmpty()
        }
        ui.onNodeWithText("Open responder inbox").performScrollTo().performClick()
        ui.onNodeWithText("Responder inbox").assertIsDisplayed()
        ui.onNodeWithText("Back").performClick()
        ui.onNodeWithText("Send an SOS").assertIsDisplayed()
    }

    @Test
    @Config(qualifiers = "en")
    fun rejectedPacketWarningUpdatesInSettings() {
        val prefs = (ui.activity.application as ScreenTestApp).repo.prefs
        val warning = "The gateway rejected a packet. Its local history is retained."
        ui.onNodeWithText("Settings").performClick()
        ui.onNodeWithText("Relay status").performScrollTo().assertIsDisplayed()
        ui.onNodeWithText(warning).assertDoesNotExist()
        ui.runOnIdle { prefs.edit().putBoolean("gatewayRejected", true).apply() }
        ui.onNodeWithText(warning).performScrollTo().assertIsDisplayed()
    }
}
