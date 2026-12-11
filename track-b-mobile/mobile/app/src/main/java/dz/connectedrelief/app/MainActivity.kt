package dz.connectedrelief.app

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.*
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import dz.connectedrelief.protocol.*
import java.util.Locale
import kotlinx.coroutines.*

fun localizedContext(base: Context): Context {
    val language =
        base.getSharedPreferences("preferences", 0).getString("lang", null) ?: return base
    val configuration = Configuration(base.resources.configuration)
    configuration.setLocale(Locale.forLanguageTag(language))
    return base.createConfigurationContext(configuration)
}

class MainActivity : ComponentActivity() {
    override fun attachBaseContext(base: Context) = super.attachBaseContext(localizedContext(base))

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val repo = (application as ReliefApp).repo
        setContent {
            val ar = resources.configuration.locales[0].language == "ar"
            CompositionLocalProvider(
                LocalArabic provides ar,
                LocalLayoutDirection provides if (ar) LayoutDirection.Rtl else LayoutDirection.Ltr,
            ) {
                MaterialTheme(
                    colorScheme =
                        lightColorScheme(
                            primary = Pine,
                            onPrimary = Color.White,
                            background = Paper,
                            surface = Paper,
                            onSurface = Ink,
                            secondaryContainer = Color(0xffe1eed7),
                            onSecondaryContainer = Ink,
                            outline = Muted,
                            error = Brick,
                        )
                ) {
                    App(repo, intent.data?.takeIf { it.scheme == "relief-receipt" }?.schemeSpecificPart)
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        val repo = (application as ReliefApp).repo
        if (
            repo.prefs.getBoolean("relay", false) &&
                radioPermissions().all {
                    checkSelfPermission(it) == android.content.pm.PackageManager.PERMISSION_GRANTED
                }
        )
            runCatching { startForegroundService(Intent(this, RelayService::class.java)) }
    }
}

@Composable
private fun App(repo: Repository, receiptKey: String?) {
    var tab by rememberSaveable { mutableStateOf(if (receiptKey == null) "home" else "list") }
    var page by rememberSaveable { mutableStateOf(if (receiptKey == null) "" else "detail") }
    var selected by rememberSaveable { mutableStateOf(receiptKey.orEmpty()) }
    var edit by rememberSaveable { mutableStateOf(false) }
    var linked by rememberSaveable { mutableStateOf("") }
    var activePrompt by rememberSaveable { mutableStateOf(false) }
    var formType by rememberSaveable { mutableStateOf(0) }
    val own by remember { repo.store.own() }.collectAsState(emptyList())
    val inbox by remember { repo.store.inbox() }.collectAsState(emptyList())
    val mesh by repo.mesh.collectAsState()
    var now by remember { mutableLongStateOf(nowSeconds()) }
    LaunchedEffect(Unit) {
        while (isActive) {
            now = nowSeconds()
            delay(10000)
        }
    }
    val credential by
        produceState(false, tab, page, now / 60) {
            value =
                if (tab == "inbox") withContext(Dispatchers.IO) { repo.responder() != null }
                else false
        }
    val selectedRow =
        key(selected) {
            remember(selected) { repo.store.observeIncident(selected) }.collectAsState(null).value
        }
    val current = selectedRow?.takeIf { it.own || credential && it.readable }
    val back = {
        if (page == "form" && (edit || linked.isNotEmpty())) page = "detail"
        else if (page == "detail" && tab == "inbox") page = ""
        else if (page.isNotEmpty()) page = "" else tab = "home"
    }
    BackHandler(page.isNotEmpty() || tab != "home") { back() }
    fun startForm(type: Int) {
        formType = type
        edit = false
        linked = ""
        if (own.any { it.kind != Kind.CANCEL.ordinal && it.expires > now }) activePrompt = true
        else page = "form"
    }
    fun detail(row: IncidentRow) {
        selected = row.id
        page = "detail"
    }
    Column(Modifier.fillMaxSize().background(Paper).safeDrawingPadding()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            if (page.isEmpty()) Brand()
            else
                TextButton(onClick = back) {
                    Glyph("back", Pine, 18)
                    Spacer(Modifier.width(6.dp))
                    Text(t("Back", "رجوع"))
                }
            Text(
                t("Training demo", "نسخة تدريبية"),
                Modifier.background(Color(0xffe6ecd9), RoundedCornerShape(20.dp))
                    .padding(horizontal = 11.dp, vertical = 6.dp),
                color = Pine,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
            )
        }
        HorizontalDivider(color = Line)
        key(tab, page, selected, formType) {
            if (page.isEmpty() && (tab == "list" || tab == "inbox")) {
                val isInbox = tab == "inbox"
                val rows = if (isInbox && credential) inbox else if (isInbox) emptyList() else own
                LazyColumn(
                    Modifier.weight(1f).fillMaxWidth(),
                    contentPadding = PaddingValues(20.dp),
                    verticalArrangement = Arrangement.spacedBy(15.dp),
                ) {
                    item {
                        heading(
                            if (isInbox) t("Responder inbox", "وارد المستجيب")
                            else t("My requests", "طلباتي")
                        )
                    }
                    if (isInbox)
                        item {
                            note(
                                t(
                                    "Addressed requests only. Offline actions await coordination review.",
                                    "طلبات موجّهة إليك. تخضع إجراءات الميدان لمراجعة التنسيق.",
                                )
                            )
                        }
                    if (rows.isEmpty())
                        item {
                            Panel {
                                note(
                                    if (isInbox)
                                        t(
                                            "Waiting for an addressed request.",
                                            "بانتظار طلب موجّه إليك.",
                                        )
                                    else t("No requests saved yet.", "لا توجد طلبات محفوظة بعد.")
                                )
                            }
                        }
                    items(rows, key = { it.id }) { RequestItem(it, ::detail) }
                    if (!isInbox)
                        item { WideButton(t("New request", "طلب جديد"), { tab = "home" }) }
                }
            } else
                Column(
                    Modifier.weight(1f)
                        .verticalScroll(rememberScrollState())
                        .padding(horizontal = 20.dp, vertical = 20.dp),
                    verticalArrangement = Arrangement.spacedBy(15.dp),
                ) {
                    when {
                        page == "form" && edit && current == null ->
                            note(t("Loading request…", "جارٍ تحميل الطلب…"))
                        page == "form" ->
                            RequestForm(
                                repo,
                                Incident.entries[formType],
                                if (edit) current else null,
                                linked.ifEmpty { null },
                            ) { key ->
                                selected = key
                                tab = "list"
                                page = "detail"
                            }
                        page == "detail" && current != null ->
                            RequestDetail(
                                repo,
                                current,
                                now,
                                onEdit = {
                                    edit = true
                                    linked = ""
                                    formType = current.type
                                    page = "form"
                                },
                                onRenew = {
                                    edit = false
                                    linked = current.id.substringAfter('.')
                                    formType = current.type
                                    page = "form"
                                },
                                onDeleted = {
                                    page = ""
                                    tab = "list"
                                },
                            )
                        page == "detail" -> note(t("Loading request…", "جارٍ تحميل الطلب…"))
                        tab == "home" -> {
                            heading(t("Request assistance", "طلب المساعدة"))
                            note(
                                t(
                                    "Create a request even without internet or mobile service.",
                                    "أنشئ طلباً حتى دون إنترنت أو شبكة هاتف.",
                                )
                            )
                            ActionCard(true) { startForm(0) }
                            ActionCard(false) { startForm(1) }
                            Box(
                                Modifier.fillMaxWidth().clip(shape).background(Pine).clickable {
                                    tab = "mesh"
                                }
                            ) {
                                SignalArt(
                                    Modifier.align(Alignment.CenterEnd).width(108.dp).height(105.dp)
                                )
                                Column(
                                    Modifier.fillMaxWidth(.73f).padding(16.dp),
                                    verticalArrangement = Arrangement.spacedBy(7.dp),
                                ) {
                                    Text(
                                        t("Offline network", "الشبكة المحلية"),
                                        color = Lime,
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.Bold,
                                    )
                                    Text(
                                        if (mesh.active) t("Relay enabled", "الترحيل مفعّل")
                                        else t("Relay paused", "الترحيل متوقف"),
                                        color = Color.White,
                                        fontSize = 20.sp,
                                        fontWeight = FontWeight.Bold,
                                    )
                                    Text(
                                        if (mesh.active)
                                            t(
                                                "${mesh.peers} connected peers",
                                                "${mesh.peers} أجهزة متصلة",
                                            )
                                        else
                                            t(
                                                "Manage nearby connections",
                                                "إدارة الاتصالات القريبة",
                                            ),
                                        color = Color.White,
                                        fontSize = 13.sp,
                                    )
                                }
                            }
                            section(t("Latest request", "أحدث طلب"))
                            if (own.isEmpty())
                                Panel {
                                    note(
                                        t(
                                            "Your first saved request will appear here.",
                                            "سيظهر أول طلب محفوظ هنا.",
                                        )
                                    )
                                }
                            else RequestItem(own.first(), ::detail)
                            note(
                                t(
                                    "For practice with synthetic details. This demo does not contact emergency services.",
                                    "للتدريب ببيانات تجريبية. لا يتصل هذا التطبيق بمصالح الطوارئ.",
                                )
                            )
                        }
                        tab == "mesh" -> NetworkScreen(repo)
                        tab == "settings" -> SettingsScreen(repo) { tab = "inbox" }
                    }
                }
        }
        if (page.isEmpty()) {
            HorizontalDivider(color = Line)
            NavigationBar(
                containerColor = Color.White,
                tonalElevation = 0.dp,
                windowInsets = WindowInsets(0, 0, 0, 0),
            ) {
                listOf(
                        "home" to t("Home", "الرئيسية"),
                        "list" to t("Requests", "الطلبات"),
                        "mesh" to t("Network", "الشبكة"),
                        "settings" to t("Settings", "الإعدادات"),
                    )
                    .forEach { (id, title) ->
                        val picked = tab == id || (tab == "inbox" && id == "settings")
                        NavigationBarItem(
                            picked,
                            { tab = id },
                            icon = { Glyph(id, if (picked) Pine else Muted, 21) },
                            label = { Text(title, fontSize = 12.sp) },
                            colors =
                                NavigationBarItemDefaults.colors(indicatorColor = Color(0xffe0eed4)),
                        )
                    }
            }
        }
    }
    if (activePrompt)
        AlertDialog(
            onDismissRequest = { activePrompt = false },
            title = { Text(t("Another request is active", "لديك طلب نشط")) },
            text = {
                Text(
                    t(
                        "Update your existing request if this is the same incident.",
                        "حدّث طلبك السابق إذا كان يخص الحادث نفسه.",
                    )
                )
            },
            confirmButton = {
                TextButton({
                    activePrompt = false
                    page = "form"
                }) {
                    Text(t("New incident", "حادث جديد"))
                }
            },
            dismissButton = {
                TextButton({
                    activePrompt = false
                    tab = "list"
                }) {
                    Text(t("View requests", "عرض الطلبات"))
                }
            },
        )
}

@Composable
private fun ActionCard(urgent: Boolean, click: () -> Unit) {
    val bg = if (urgent) Brick else Color.White
    val fg = if (urgent) Color.White else Pine
    Row(
        Modifier.fillMaxWidth()
            .clip(shape)
            .background(bg)
            .border(1.dp, if (urgent) Brick else Line, shape)
            .clickable(onClick = click)
            .padding(17.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(
            Modifier.size(45.dp)
                .background(
                    if (urgent) Color.White.copy(alpha = .15f) else Color(0xffeaf0df),
                    RoundedCornerShape(13.dp),
                ),
            contentAlignment = Alignment.Center,
        ) {
            Glyph(if (urgent) "sos" else "aid", fg, 27)
        }
        Column(Modifier.weight(1f)) {
            Text(
                if (urgent) t("Send an SOS", "إرسال استغاثة") else t("Request aid", "طلب إغاثة"),
                color = fg,
                fontWeight = FontWeight.Bold,
                fontSize = 21.sp,
            )
            Text(
                if (urgent) t("Injury, danger or entrapment", "إصابة أو خطر أو احتجاز")
                else t("Water, food, shelter and supplies", "ماء وغذاء ومأوى ولوازم"),
                color = fg,
                fontSize = 13.sp,
            )
        }
        Glyph("arrow", fg, 20)
    }
}

@Composable
fun RequestItem(row: IncidentRow, open: (IncidentRow) -> Unit) {
    Column(
        Modifier.fillMaxWidth()
            .clip(shape)
            .background(Color.White)
            .border(1.dp, Line, shape)
            .clickable { open(row) }
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Text(
            typeName(row.type) + " · " + row.id.takeLast(6).uppercase(),
            color = Ink,
            fontWeight = FontWeight.Bold,
            fontSize = 17.sp,
        )
        Text(
            if (row.kind == Kind.CANCEL.ordinal) t("Cancellation requested", "طُلب الإلغاء")
            else status(row),
            color = Pine,
        )
        note(stamp(row.updated))
    }
}
