package dz.connectedrelief.app

import android.view.View
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import dz.connectedrelief.protocol.*
import javax.crypto.KeyGenerator
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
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
        Repository(this, "ui-test.db", dir, Vault { wrappingKey })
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
    fun sosRequiresConfirmationBeforeSaving() {
        capture("android-home-en")
        ui.onNodeWithText("Send an SOS").performClick()
        val review = ui.onNodeWithText("Review request")
        review.performScrollTo()
        ui.waitUntil(10000) { SemanticsProperties.Disabled !in review.fetchSemanticsNode().config }
        review.performClick()
        ui.onNodeWithText("Confirm request").assertIsDisplayed()
        capture("android-confirm-en")
        val repo = (ui.activity.application as ScreenTestApp).repo
        assertEquals(0, runBlocking { repo.store.own().first().size })
        ui.onNodeWithText("Confirm and save").performClick()
        ui.waitUntil(10000) {
            ui.onAllNodesWithText("Saved on this phone").fetchSemanticsNodes().isNotEmpty()
        }
        capture("android-saved-en")
        val saved = runBlocking { repo.store.own().first().single() }
        assertEquals(Incident.SOS.ordinal, saved.type)
        assertEquals(false, saved.confirmed)
    }

    @Test
    @Config(qualifiers = "ar-rDZ-w360dp-h640dp")
    fun largeArabicTextStillAllowsReview() {
        org.robolectric.RuntimeEnvironment.setFontScale(1.5f)
        ui.activityRule.scenario.recreate()
        assertEquals(1.5f, ui.activity.resources.configuration.fontScale, 0.01f)
        ui.onNodeWithText("طلب إغاثة").performScrollTo().performClick()
        ui.onNodeWithText("مراجعة الطلب").performScrollTo().assertIsDisplayed()
        capture("android-large-ar")
    }

    @Test
    @Config(qualifiers = "ar-rDZ")
    fun aidFormOpensInArabicRtl() {
        assertEquals(View.LAYOUT_DIRECTION_RTL, ui.activity.resources.configuration.layoutDirection)
        capture("android-home-ar")
        ui.onNodeWithText("طلب إغاثة").performClick()
        ui.onNodeWithText("درجة الخطورة").assertExists()
        ui.onNodeWithText("مراجعة الطلب").performScrollTo().assertIsDisplayed()
    }
}
