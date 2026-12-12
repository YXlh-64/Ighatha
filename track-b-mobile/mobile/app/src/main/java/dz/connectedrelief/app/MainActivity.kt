package dz.connectedrelief.app

import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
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
import androidx.compose.ui.graphics.toArgb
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
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(Color.White.toArgb(), DeepTeal.toArgb()),
            navigationBarStyle = SystemBarStyle.light(Color.White.toArgb(), DeepTeal.toArgb()),
        )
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
                            primary = DeepTeal,
                            onPrimary = Color.White,
                            primaryContainer = PaleGreen,
                            onPrimaryContainer = DeepTeal,
                            secondary = TealAccent,
                            onSecondary = Color.White,
                            secondaryContainer = PaleGreen,
                            onSecondaryContainer = DeepTeal,
                            tertiary = WarmOrange,
                            onTertiary = DeepTeal,
                            background = LightMint,
                            onBackground = DeepTeal,
                            surface = CardBg,
                            onSurface = DeepTeal,
                            surfaceVariant = SoftTeal,
                            onSurfaceVariant = Muted,
                            outline = ControlOutline,
                            outlineVariant = Hairline,
                            error = BurntOrange,
                            onError = Color.White,
                        ),
                    typography = appTypography(ar),
                ) {
                    ProvideTextStyle(MaterialTheme.typography.bodyMedium) {
                        App(repo, intent.data?.takeIf { it.scheme == "relief-receipt" }?.schemeSpecificPart)
                    }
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
            page = ""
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

    Column(Modifier.fillMaxSize().wabilPatternBackground().safeDrawingPadding()) {
        // Minimal Clean Header Bar
        Row(
            Modifier.fillMaxWidth()
                .background(CardBg)
                .padding(horizontal = 20.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            if (page.isEmpty() && tab != "inbox") {
                Brand()
            } else {
                Row(
                    Modifier.clip(RoundedCornerShape(10.dp))
                        .clickable(onClick = back)
                        .padding(horizontal = 4.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Glyph("back", DeepTeal, 18)
                    Text(
                        t("Back", "رجوع"),
                        color = DeepTeal,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
        }
        SectionDivider()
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
                        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 22.dp),
                        verticalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        item {
                            Row(
                                Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                heading(
                                    if (isInbox) t("Responder inbox", "وارد المستجيب")
                                    else t("My requests", "طلباتي")
                                )
                                if (rows.isNotEmpty()) {
                                    StatusPill("${rows.size}", DeepTeal, PaleGreen)
                                }
                            }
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
                                Column(
                                    Modifier.fillMaxWidth().padding(vertical = 12.dp),
                                    verticalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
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
                            item {
                                Spacer(Modifier.height(4.dp))
                                WideButton(t("New request", "طلب جديد"), { tab = "home" })
                            }
                    }
                }
                else ->
                    Column(
                        Modifier.weight(1f)
                            .verticalScroll(rememberScrollState())
                            .padding(horizontal = 20.dp, vertical = 22.dp),
                        verticalArrangement = Arrangement.spacedBy(20.dp),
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
                            tab == "home" -> {
                                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                                    ActionCard(urgent = true) { startForm(Incident.SOS.ordinal) }
                                    ActionCard(urgent = false) { startForm(Incident.AID.ordinal) }
                                }
                                SectionDivider()
                                RelayControls(repo)
                                SectionDivider()
                                MinimalSection(verticalSpacing = 12.dp) {
                                    Row(
                                        Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically,
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                    ) {
                                        section(t("Latest request", "أحدث طلب"))
                                        if (own.isNotEmpty()) {
                                            Text(
                                                t("View all", "عرض الكل"),
                                                Modifier.clip(RoundedCornerShape(8.dp))
                                                    .clickable { tab = "list" }
                                                    .padding(horizontal = 6.dp, vertical = 2.dp),
                                                color = TealAccent,
                                                fontSize = 13.sp,
                                                fontWeight = FontWeight.SemiBold,
                                            )
                                        }
                                    }
                                    if (own.isEmpty()) {
                                        note(
                                            t(
                                                "Your saved requests and their progress will appear here.",
                                                "ستظهر طلباتك المحفوظة ومسارها هنا.",
                                            )
                                        )
                                    } else {
                                        RequestItem(own.first(), ::detail)
                                    }
                                }
                                note(
                                    t(
                                        "Wabel does not contact emergency services.",
                                        "لا يتصل وابل بمصالح الطوارئ.",
                                    )
                                )
                            }
                            tab == "settings" -> SettingsScreen(repo) {
                                page = ""
                                tab = "inbox"
                            }
                        }
                    }
            }
        }
        if (page.isEmpty() && tab != "inbox") {
            SectionDivider()
            NavigationBar(
                containerColor = CardBg,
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
                            icon = { Glyph(id, if (picked) DeepTeal else Muted, 21) },
                            label = {
                                Text(
                                    title,
                                    fontSize = 12.sp,
                                    fontWeight = if (picked) FontWeight.SemiBold else FontWeight.Medium,
                                )
                            },
                            colors =
                                NavigationBarItemDefaults.colors(
                                    selectedIconColor = DeepTeal,
                                    selectedTextColor = DeepTeal,
                                    unselectedIconColor = Muted,
                                    unselectedTextColor = Muted,
                                    indicatorColor = SoftNeutral,
                                ),
                        )
                    }
            }
        }
    }
    if (activePrompt)
        AlertDialog(
            onDismissRequest = { activePrompt = false },
            containerColor = CardBg,
            shape = RoundedCornerShape(20.dp),
            title = {
                Text(
                    t("Another request is active", "لديك طلب نشط"),
                    color = DeepTeal,
                    fontWeight = FontWeight.Bold,
                )
            },
            text = {
                Text(
                    t(
                        "Update your existing request if this is the same incident.",
                        "حدّث طلبك السابق إذا كان يخص الحادث نفسه.",
                    ),
                    color = Muted,
                )
            },
            confirmButton = {
                TextButton({
                    activePrompt = false
                    openRequestFlow(formType)
                }) {
                    Text(t("New incident", "حادث جديد"), color = DeepTeal, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton({
                    activePrompt = false
                    tab = "list"
                }) {
                    Text(t("View requests", "عرض الطلبات"), color = TealAccent, fontWeight = FontWeight.SemiBold)
                }
            },
        )
}

@Composable
private fun ActionCard(urgent: Boolean, click: () -> Unit) {
    val fg = if (urgent) Color.White else DeepTeal
    val bg = if (urgent) SosRed else SoftSurface
    Row(
        Modifier.fillMaxWidth()
            .heightIn(min = if (urgent) 94.dp else 80.dp)
            .clip(shape)
            .background(bg, shape)
            .then(if (!urgent) Modifier.border(1.dp, Hairline, shape) else Modifier)
            .clickable(onClick = click)
            .padding(horizontal = 20.dp, vertical = if (urgent) 20.dp else 16.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Glyph(if (urgent) "sos" else "aid", if (urgent) Color.White else TealAccent, if (urgent) 30 else 26)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(
                if (urgent) t("Send an SOS", "إرسال استغاثة") else t("Request aid", "طلب إغاثة"),
                color = fg,
                fontWeight = FontWeight.Bold,
                fontSize = if (urgent) 21.sp else 19.sp,
            )
            Text(
                if (urgent) t("Immediate emergency · location & priority", "طوارئ فورية · الموقع والأولوية فقط")
                else t("Water, food, shelter, medical & supplies", "ماء وغذاء ومأوى وطبابة ولوازم"),
                color = if (urgent) Color.White.copy(alpha = 0.90f) else Muted,
                fontSize = 13.sp,
            )
        }
        Glyph("arrow", if (urgent) Color.White else Muted, 18)
    }
}

@Composable
fun RequestItem(row: IncidentRow, open: (IncidentRow) -> Unit) {
    val canceled = row.kind == Kind.CANCEL.ordinal
    val isSos = row.type == Incident.SOS.ordinal
    val (label, fg, bg) =
        when {
            canceled -> Triple(t("Cancellation requested", "طُلب الإلغاء"), BurntOrange, SoftBrick)
            row.confirmed -> Triple(t("Destination confirmed", "تأكد الاستلام لدى الوجهة"), DeepTeal, PaleGreen)
            row.reported -> Triple(t("Stored by a relay", "أبلغ جهاز وسيط عن الحفظ"), BurntOrange, SoftAmber)
            else -> Triple(t("Saved on this phone", "محفوظ على هذا الهاتف"), DeepTeal, SoftTeal)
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
            .background(SoftSurface, shape)
            .border(1.dp, if (canceled) BurntOrange.copy(alpha = 0.35f) else Hairline, shape)
            .clickable { open(row) }
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                Modifier.weight(1f),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Glyph(if (isSos) "sos" else "aid", if (isSos) SosRed else TealAccent, 20)
                Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                    Text(
                        typeName(row.type),
                        color = DeepTeal,
                        fontWeight = FontWeight.Bold,
                        fontSize = 15.sp,
                    )
                    Text(
                        "#" + row.id.takeLast(6).uppercase(),
                        color = Muted,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
            Spacer(Modifier.width(8.dp))
            StatusPill(label, fg, bg)
        }
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            repeat(3) { idx ->
                val fill =
                    when {
                        canceled -> BurntOrange
                        idx < completedSteps ->
                            when {
                                completedSteps == 3 -> DeepTeal
                                completedSteps == 2 && idx == 1 -> WarmOrange
                                else -> TealAccent
                            }
                        else -> Hairline
                    }
                Box(
                    Modifier.weight(1f)
                        .height(4.dp)
                        .clip(RoundedCornerShape(2.dp))
                        .background(fill)
                )
            }
        }
        note(stamp(row.updated))
    }
}
