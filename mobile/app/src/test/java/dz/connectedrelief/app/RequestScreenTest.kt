package dz.connectedrelief.app

import android.view.View
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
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
class RequestScreenTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    @Test
    @Config(qualifiers = "en")
    fun sosRequiresConfirmationBeforeSaving() {
        ui.onNodeWithText("Send an SOS").performClick()
        val review = ui.onNodeWithText("Review request")
        review.performScrollTo()
        ui.waitUntil(10000) { SemanticsProperties.Disabled !in review.fetchSemanticsNode().config }
        review.performClick()
        ui.onNodeWithText("Confirm request").assertIsDisplayed()
        val repo = (ui.activity.application as ScreenTestApp).repo
        assertEquals(0, runBlocking { repo.store.own().first().size })
        ui.onNodeWithText("Confirm and save").performClick()
        ui.waitUntil(10000) {
            ui.onAllNodesWithText("Saved on this phone").fetchSemanticsNodes().isNotEmpty()
        }
        val saved = runBlocking { repo.store.own().first().single() }
        assertEquals(Incident.SOS.ordinal, saved.type)
        assertEquals(false, saved.confirmed)
    }

    @Test
    @Config(qualifiers = "ar-rDZ")
    fun aidFormOpensInArabicRtl() {
        assertEquals(View.LAYOUT_DIRECTION_RTL, ui.activity.resources.configuration.layoutDirection)
        ui.onNodeWithText("طلب إغاثة").performClick()
        ui.onNodeWithText("درجة الخطورة").assertExists()
        ui.onNodeWithText("مراجعة الطلب").performScrollTo().assertIsDisplayed()
    }
}
