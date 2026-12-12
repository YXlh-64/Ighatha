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
                    typography = wabelTypography(ar),
                    colorScheme =
                        lightColorScheme(
                            primary = Pine,
                            onPrimary = Color.White,
                            background = Paper,
                            surface = Paper,
                            onSurface = Ink,
                            secondaryContainer = Mint,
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
    var justSaved by rememberSaveable { mutableStateOf(false) }
    val own by remember { repo.store.own() }.collectAsState(emptyList())
    val inbox by remember { repo.store.inbox() }.collectAsState(emptyList())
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
        justSaved = false
        if (page == "form" && (edit || linked.isNotEmpty())) page = "detail"
        else if (page == "detail" && tab == "inbox") page = ""
        else if (tab == "inbox") {
            tab = "home"
            page = "demo"
        } else if (page.isNotEmpty()) page = ""
        else tab = "home"
    }
    BackHandler(page.isNotEmpty() || tab != "home") { back() }

    fun openRequestFlow(type: Int) {
        justSaved = false
        formType = type
        edit = false
        linked = ""
        page = if (type == Incident.SOS.ordinal) "sos" else "form"
    }

    fun startForm(type: Int) {
        formType = type
        edit = false
        linked = ""
        if (
            type == Incident.AID.ordinal &&
                own.any { it.kind != Kind.CANCEL.ordinal && it.expires > now }
        ) {
            activePrompt = true
        } else {
            openRequestFlow(type)
        }
    }

    fun detail(row: IncidentRow) {
        justSaved = false
        selected = row.id
        page = "detail"
    }

    Column(Modifier.fillMaxSize().background(Paper).safeDrawingPadding()) {
        Row(
            Modifier.fillMaxWidth().background(Color.White).padding(horizontal = 20.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            if (page.isEmpty() && tab != "inbox") Brand()
            else
                TextButton(onClick = back) {
                    Glyph("back", Pine, 18)
                    Spacer(Modifier.width(6.dp))
                    Text(t("Back", "رجوع"))
                }
            // Demo-only entry point for technical mesh demonstrations & presentations
            Text(
                t("Training demo", "نسخة تدريبية"),
                Modifier.clip(RoundedCornerShape(20.dp))
                    .background(if (page == "demo") Pine else Mint)
                    .clickable {
                        justSaved = false
                        page = if (page == "demo") "" else "demo"
                    }
                    .padding(horizontal = 11.dp, vertical = 6.dp),
                color = if (page == "demo") Color.White else Pine,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
            )
        }
        HorizontalDivider(color = Line)
        key(tab, page, selected, formType) {
            when {
                page == "sos" ->
                    Box(Modifier.weight(1f).fillMaxWidth()) {
                        SosQuickScreen(repo) { key ->
                            selected = key
                            justSaved = true
                            tab = "list"
                            page = "detail"
                        }
                    }
                page == "form" && edit && current == null ->
                    Column(
                        Modifier.weight(1f).fillMaxWidth().padding(20.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        note(t("Loading request…", "جارٍ تحميل الطلب…"))
                    }
                page == "form" ->
                    Box(Modifier.weight(1f).fillMaxWidth()) {
                        RequestForm(
                            repo,
                            Incident.entries[formType],
                            if (edit) current else null,
                            linked.ifEmpty { null },
                        ) { key ->
                            selected = key
                            justSaved = true
                            tab = "list"
                            page = "detail"
                        }
                    }
                page.isEmpty() && (tab == "list" || tab == "inbox") -> {
                    val isInbox = tab == "inbox"
                    val rows =
                        if (isInbox && credential) inbox else if (isInbox) emptyList() else own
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
                                        else
                                            t(
                                                "No requests saved yet. Create an SOS or aid request from Home.",
                                                "لا توجد طلبات محفوظة بعد. أنشئ استغاثة أو طلب إغاثة من الرئيسية.",
                                            )
                                    )
                                }
                            }
                        items(rows, key = { it.id }) { RequestItem(it, ::detail) }
                        if (!isInbox)
                            item { WideButton(t("New request", "طلب جديد"), { tab = "home" }) }
                    }
                }
                else ->
                    Column(
                        Modifier.weight(1f)
                            .verticalScroll(rememberScrollState())
                            .padding(horizontal = 20.dp, vertical = 20.dp),
                        verticalArrangement = Arrangement.spacedBy(15.dp),
                    ) {
                        when {
                            page == "detail" && current != null ->
                                RequestDetail(
                                    repo,
                                    current,
                                    now,
                                    justSaved = justSaved,
                                    onEdit = {
                                        justSaved = false
                                        edit = true
                                        linked = ""
                                        formType = current.type
                                        page = "form"
                                    },
                                    onRenew = {
                                        justSaved = false
                                        edit = false
                                        linked = current.id.substringAfter('.')
                                        formType = current.type
                                        page = "form"
                                    },
                                    onDeleted = {
                                        justSaved = false
                                        page = ""
                                        tab = "list"
                                    },
                                )
                            page == "detail" -> note(t("Loading request…", "جارٍ تحميل الطلب…"))
                            page == "demo" ->
                                NetworkDemoScreen(repo) {
                                    page = ""
                                    tab = "inbox"
                                }
                            tab == "home" -> {
                                heading(t("Request assistance", "طلب المساعدة"))
                                note(
                                    t(
                                        "Create an emergency SOS or humanitarian aid request—even without internet or mobile service.",
                                        "أرسل استغاثة طارئة أو طلب إغاثة إنسانية حتى دون إنترنت أو شبكة هاتف.",
                                    )
                                )
                                ActionCard(urgent = true) { startForm(Incident.SOS.ordinal) }
                                ActionCard(urgent = false) { startForm(Incident.AID.ordinal) }
                                RelayControls(repo)
                                section(t("Latest request", "أحدث طلب"))
                                if (own.isEmpty())
                                    Panel {
                                        note(
                                            t(
                                                "Your saved requests and their progress will appear here.",
                                                "ستظهر طلباتك المحفوظة ومسارها هنا.",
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
                            tab == "settings" -> SettingsScreen(repo)
                        }
                    }
            }
        }
        if (page.isEmpty() && tab != "inbox") {
            HorizontalDivider(color = Line)
            NavigationBar(
                containerColor = Color.White,
                tonalElevation = 0.dp,
                windowInsets = WindowInsets(0, 0, 0, 0),
            ) {
                listOf(
                        "home" to t("Home", "الرئيسية"),
                        "list" to t("Requests", "الطلبات"),
                        "settings" to t("Settings", "الإعدادات"),
                    )
                    .forEach { (id, title) ->
                        val picked = tab == id
                        NavigationBarItem(
                            picked,
                            {
                                justSaved = false
                                tab = id
                            },
                            icon = { Glyph(id, if (picked) Pine else Muted, 21) },
                            label = { Text(title, fontSize = 12.sp) },
                            colors =
                                NavigationBarItemDefaults.colors(indicatorColor = Mint),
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
                    openRequestFlow(formType)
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
    val bg = if (urgent) Orange else Mint
    val fg = if (urgent) Color.White else Pine
    Row(
        Modifier.fillMaxWidth()
            .heightIn(min = if (urgent) 92.dp else 82.dp)
            .clip(shape)
            .background(bg)
            .wabelPattern(fg)
            .border(1.dp, if (urgent) Orange else Line, shape)
            .clickable(onClick = click)
            .padding(18.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(
            Modifier.size(50.dp)
                .background(
                    if (urgent) Color.White.copy(alpha = .16f) else Mint,
                    RoundedCornerShape(14.dp),
                ),
            contentAlignment = Alignment.Center,
        ) {
            Glyph(if (urgent) "sos" else "aid", fg, 28)
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                if (urgent) t("Send an SOS", "إرسال استغاثة") else t("Request aid", "طلب إغاثة"),
                color = fg,
                fontWeight = FontWeight.Bold,
                fontSize = 22.sp,
            )
            Text(
                if (urgent) t("Immediate emergency · location & priority", "طوارئ فورية · الموقع والأولوية فقط")
                else t("Water, food, shelter, medical & supplies", "ماء وغذاء ومأوى وطبابة ولوازم"),
                color = fg.copy(alpha = if (urgent) 0.92f else 0.85f),
                fontSize = 13.sp,
            )
        }
        Glyph("arrow", fg, 20)
    }
}

@Composable
fun RequestItem(row: IncidentRow, open: (IncidentRow) -> Unit) {
    val canceled = row.kind == Kind.CANCEL.ordinal
    val (label, fg, bg) =
        when {
            canceled -> Triple(t("Cancellation requested", "طُلب الإلغاء"), Brick, SoftBrick)
            row.confirmed -> Triple(t("Destination confirmed", "تأكد الاستلام لدى الوجهة"), Pine, SoftPine)
            row.reported -> Triple(t("Stored by a relay", "أبلغ جهاز وسيط عن الحفظ"), Amber, SoftAmber)
            else -> Triple(t("Saved on this phone", "محفوظ على هذا الهاتف"), Muted, SoftNeutral)
        }
    val completedSteps =
        when {
            row.confirmed -> 3
            row.reported -> 2
            else -> 1
        }
    Column(
        Modifier.fillMaxWidth()
            .clip(shape)
            .background(Color.White)
            .border(1.dp, if (canceled) Brick.copy(alpha = 0.4f) else Line, shape)
            .clickable { open(row) }
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                typeName(row.type) + " · #" + row.id.takeLast(6).uppercase(),
                color = Ink,
                fontWeight = FontWeight.Bold,
                fontSize = 16.sp,
            )
            StatusPill(label, fg, bg)
        }
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            repeat(3) { idx ->
                val fill =
                    when {
                        canceled -> Brick
                        idx < completedSteps -> if (completedSteps == 2 && idx == 1) Amber else Pine
                        else -> Line
                    }
                Box(
                    Modifier.weight(1f)
                        .height(5.dp)
                        .clip(RoundedCornerShape(3.dp))
                        .background(fill)
                )
            }
        }
        note(stamp(row.updated))
    }
}
