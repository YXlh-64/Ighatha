package dz.connectedrelief.app

import android.Manifest
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import dz.connectedrelief.protocol.*
import java.net.URI
import kotlinx.coroutines.*

/**
 * Settings screen: Language, Aid request lifetime (SOS uses its own shorter emergency policy),
 * and optional Gateway / Backend HTTPS address.
 */
@Composable
fun SettingsScreen(repo: Repository) {
    val activity = requireNotNull(LocalActivity.current)
    val ar = LocalArabic.current
    var base by remember { mutableStateOf(repo.gatewayUrl) }
    var savedGateway by remember { mutableStateOf(repo.gatewayUrl) }
    var addressResult by remember { mutableIntStateOf(0) } // 1=saved, 2=invalid, 3=cleared

    heading(t("Settings", "الإعدادات"))

    // A. Language
    Panel {
        section(t("Language", "اللغة"))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("en" to "English", "ar" to "العربية").forEach { (lang, label) ->
                FilterChip(
                    (lang == "ar") == ar,
                    {
                        repo.prefs.edit().putString("lang", lang).apply()
                        activity.recreate()
                    },
                    label = { Text(label) },
                )
            }
        }
    }

    // B. Aid Request Lifetime (separate from SOS lifetime)
    Panel {
        section(t("Aid request lifetime", "مدة صلاحية طلب الإغاثة"))
        var hours by remember { mutableIntStateOf(repo.prefs.getInt("hours", 24)) }
        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            listOf(6, 12, 24).forEach { h ->
                FilterChip(
                    hours == h,
                    {
                        hours = h
                        repo.prefs.edit().putInt("hours", h).apply()
                    },
                    label = { Text(t("${h}h", "${h} س")) },
                )
            }
        }
        note(
            t(
                "Applies to new humanitarian aid requests. Emergency SOS alerts automatically use a shorter emergency lifetime.",
                "تطبق على طلبات الإغاثة الجديدة فقط. تستخدم نداءات الاستغاثة الطارئة مدة صلاحية أقصر تلقائياً.",
            )
        )
    }

    // C. Gateway / Backend Address
    Panel {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            section(t("Gateway / Backend address", "عنوان البوابة / الخادم"))
            StatusPill(
                if (savedGateway.isNotBlank()) t("Configured", "مضبوط")
                else t("Not set", "غير مضبوط"),
                if (savedGateway.isNotBlank()) Pine else Muted,
                if (savedGateway.isNotBlank()) SoftPine else SoftNeutral,
            )
        }
        if (BuildConfig.GATEWAY_ORIGIN.isNotEmpty()) {
            var enabled by remember { mutableStateOf(repo.gatewayUrl.isNotEmpty()) }
            note(BuildConfig.GATEWAY_ORIGIN)
            OutlinedButton({
                enabled = !enabled
                repo.prefs.edit().putBoolean("deploymentGatewayEnabled", enabled).apply()
                savedGateway = repo.gatewayUrl
                repo.gatewayWake.trySend(Unit)
            }) {
                Text(if (enabled) t("Pause online sync", "إيقاف المزامنة عبر الإنترنت")
                    else t("Enable online sync", "تفعيل المزامنة عبر الإنترنت"))
            }
            return@Panel
        }
        note(
            t(
                "Enable relay on Home and save the gateway’s HTTPS address here. This phone will upload queued requests automatically when it has internet.",
                "فعّل الترحيل من الرئيسية واحفظ عنوان HTTPS للبوابة هنا. يرفع الهاتف الطلبات المحفوظة تلقائياً عند توفر الإنترنت.",
            )
        )
        OutlinedTextField(
            base,
            {
                base = it
                addressResult = 0
            },
            Modifier.fillMaxWidth(),
            label = { Text(t("HTTPS address", "عنوان HTTPS")) },
            placeholder = { Text("https://gateway.example.org:8443") },
            singleLine = true,
            isError = addressResult == 2,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = {
                    val url = base.trim().trimEnd('/')
                    if (url.isEmpty()) {
                        repo.prefs.edit().putString("gateway", "").apply()
                        repo.gatewayWake.trySend(Unit)
                        savedGateway = ""
                        addressResult = 3
                    } else if (isValidHttpsGatewayUrl(url)) {
                        repo.prefs.edit().putString("gateway", url).apply()
                        repo.gatewayWake.trySend(Unit)
                        base = url
                        savedGateway = url
                        addressResult = 1
                    } else {
                        addressResult = 2
                    }
                },
                colors = ButtonDefaults.buttonColors(containerColor = Pine),
                shape = RoundedCornerShape(10.dp),
            ) {
                Text(t("Save address", "حفظ العنوان"))
            }
            if (savedGateway.isNotBlank()) {
                OutlinedButton(
                    onClick = {
                        repo.prefs.edit().putString("gateway", "").apply()
                        repo.gatewayWake.trySend(Unit)
                        base = ""
                        savedGateway = ""
                        addressResult = 3
                    },
                    shape = RoundedCornerShape(10.dp),
                ) {
                    Text(t("Clear", "مسح"))
                }
            }
        }
        when (addressResult) {
            1 ->
                Text(
                    t("Gateway address saved.", "حُفظ عنوان البوابة."),
                    color = Pine,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                )
            3 -> note(t("Gateway address cleared.", "تم مسح عنوان البوابة."))
            2 ->
                Text(
                    t(
                        "Enter a valid HTTPS address (e.g. https://host:8443).",
                        "أدخل عنوان HTTPS صالحاً (مثل https://host:8443).",
                    ),
                    color = Brick,
                    fontSize = 13.sp,
                )
        }
    }

    note(
        t(
            "Clearing app data or reinstalling erases your request keys. You will lose the ability to update or cancel those requests.",
            "عند مسح بيانات التطبيق أو إعادة تثبيته تفقد مفاتيح طلباتك ولا يمكنك تعديلها أو إلغاؤها.",
        )
    )
}

private fun isValidHttpsGatewayUrl(url: String): Boolean =
    runCatching {
            val u = URI(url)
            u.scheme == "https" &&
                !u.host.isNullOrEmpty() &&
                u.userInfo == null &&
                u.query == null &&
                u.fragment == null
        }
        .getOrDefault(false)

@Composable
internal fun RelayControls(repo: Repository) {
    val context = LocalContext.current
    val mesh by repo.mesh.collectAsState()
    var enabled by remember { mutableStateOf(repo.prefs.getBoolean("relay", false)) }
    var denied by remember { mutableStateOf(false) }
    DisposableEffect(repo.prefs) {
        val listener = SharedPreferences.OnSharedPreferenceChangeListener { prefs, key ->
            if (key == "relay") enabled = prefs.getBoolean("relay", false)
        }
        repo.prefs.registerOnSharedPreferenceChangeListener(listener)
        onDispose { repo.prefs.unregisterOnSharedPreferenceChangeListener(listener) }
    }

    fun enable() {
        runCatching {
                repo.prefs.edit().putBoolean("relay", true).apply()
                context.startForegroundService(Intent(context, RelayService::class.java))
            }
            .onSuccess {
                enabled = true
                denied = false
            }
            .onFailure {
                repo.prefs.edit().putBoolean("relay", false).apply()
                denied = true
                enabled = false
            }
    }
    val perm =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
            if (
                radioPermissions().all {
                    context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED
                }
            )
                enable()
            else denied = true
        }
    note(
        when {
            !enabled -> t(
                "Enable relay to send and carry encrypted requests automatically over nearby Wi-Fi Direct. This uses battery while active.",
                "فعّل الترحيل لإرسال الطلبات المشفّرة وحملها تلقائياً عبر Wi-Fi Direct مع الهواتف القريبة. يستهلك الترحيل البطارية أثناء تشغيله.",
            )
            mesh.peers > 0 -> t("Connected peers: ${mesh.peers}", "الأجهزة المتصلة: ${mesh.peers}")
            mesh.active -> t("Relay is waiting for a nearby phone.", "الترحيل بانتظار هاتف قريب.")
            else -> t("Relay enabled. Waiting for Wi-Fi Direct.", "الترحيل مفعّل. بانتظار Wi-Fi Direct.")
        }
    )
    WideButton(
        if (enabled) t("Pause relay", "إيقاف الترحيل") else t("Enable relay", "تفعيل الترحيل"),
        {
            if (enabled) {
                repo.prefs.edit().putBoolean("relay", false).apply()
                context.stopService(Intent(context, RelayService::class.java))
                enabled = false
                denied = false
                repo.mesh.value = MeshState(sync = mesh.sync)
            } else {
                val needed = radioPermissions().toMutableList()
                if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
                val missing =
                    needed.filter {
                        context.checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED
                    }
                if (missing.isEmpty()) enable() else perm.launch(missing.toTypedArray())
            }
        },
    )
    if (denied || enabled && mesh.fault.isNotEmpty())
        Panel {
            note(
                when (if (denied) "permission" else mesh.fault) {
                    "location" -> t(
                        "Turn on Android Location so Wi-Fi Direct can discover nearby phones.",
                        "فعّل الموقع في إعدادات أندرويد ليتمكن Wi-Fi Direct من اكتشاف الهواتف القريبة.",
                    )
                    "radio" ->
                        t(
                            "Turn on Wi-Fi to discover nearby phones over Wi-Fi Direct.",
                            "فعّل الواي فاي لاكتشاف الهواتف القريبة عبر Wi-Fi Direct.",
                        )
                    "permission" ->
                        t(
                            "Allow the requested nearby-device or location permission in Android settings.",
                            "اسمح بإذن الأجهزة القريبة أو الموقع المطلوب في إعدادات أندرويد.",
                        )
                    else ->
                        t(
                            "Wi-Fi Direct unavailable. Check Wi-Fi and location settings. Discovery will retry.",
                            "تعذر تشغيل Wi-Fi Direct. تحقق من الواي فاي والموقع. ستُعاد المحاولة.",
                        )
                }
            )
            TextButton({
                context.startActivity(
                    if (denied || mesh.fault == "permission")
                        Intent(
                            Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            android.net.Uri.parse("package:" + context.packageName),
                        )
                    else if (mesh.fault == "location") Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
                    else Intent(Settings.ACTION_SETTINGS)
                )
            }) {
                Text(t("Open phone settings", "فتح إعدادات الهاتف"))
            }
        }
}

private data class DemoNode(
    val title: String,
    val role: String,
    val detail: String,
    val liveStatus: String,
    val isLiveActive: Boolean,
)

/**
 * Technical demonstration screen only — not part of the ordinary user workflow.
 * Visually illustrates multi-hop mesh propagation, node reception, live Wi-Fi Direct relay state,
 * and presenter responder controls.
 */
@Composable
fun NetworkDemoScreen(repo: Repository, openInbox: () -> Unit) {
    val activity = requireNotNull(LocalActivity.current)
    val mesh by repo.mesh.collectAsState()
    val ownCount by remember { repo.store.own() }.collectAsState(emptyList())
    val carried by remember { repo.store.carried() }.collectAsState(0)
    val forwarded by remember { repo.store.forwarded() }.collectAsState(0)
    val scope = rememberCoroutineScope()
    var cleared by remember { mutableStateOf(false) }
    var selectedStep by rememberSaveable { mutableIntStateOf(0) }

    var gatewayUrl by remember { mutableStateOf(repo.gatewayUrl) }
    var lastSyncPref by remember { mutableLongStateOf(repo.prefs.getLong("lastSync", 0L)) }
    var gatewayRejected by remember {
        mutableStateOf(repo.prefs.getBoolean("gatewayRejected", false))
    }

    DisposableEffect(repo.prefs) {
        val prefListener =
            SharedPreferences.OnSharedPreferenceChangeListener { prefs, key ->
                when (key) {
                    "gateway", "deploymentGatewayEnabled" -> gatewayUrl = repo.gatewayUrl
                    "lastSync" -> lastSyncPref = prefs.getLong("lastSync", 0L)
                    "gatewayRejected" -> gatewayRejected = prefs.getBoolean("gatewayRejected", false)
                }
            }
        repo.prefs.registerOnSharedPreferenceChangeListener(prefListener)
        onDispose { repo.prefs.unregisterOnSharedPreferenceChangeListener(prefListener) }
    }

    // Presenter responder state
    var credential by remember { mutableStateOf(false) }
    var imported by remember { mutableIntStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { credential = withContext(Dispatchers.IO) { repo.responder() != null } }

    val picker =
        rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
            if (uri != null) {
                busy = true
                scope.launch {
                    imported =
                        if (
                            runCatching {
                                    withContext(Dispatchers.IO) {
                                        val raw =
                                            activity.contentResolver.openInputStream(uri)!!.use {
                                                it.bounded(256)
                                            }
                                        repo.provision(raw)
                                    }
                                }
                                .isSuccess
                        )
                            1
                        else 2
                    credential = repo.responder() != null
                    busy = false
                }
            }
        }

    val syncTime = maxOf(mesh.sync, lastSyncPref)
    val gatewayConfigured = gatewayUrl.isNotBlank()

    // Interactive 5-stage demonstration pathway: Victim -> Relay 1 -> Relay 2 -> Gateway -> Backend
    val nodes =
        listOf(
            DemoNode(
                title = t("1. Victim's device", "1. جهاز المتضرر"),
                role = t("Creates, encrypts & signs locally", "إنشاء وتشفير وتوقيع محلياً"),
                detail =
                    t(
                        "Creates a CBOR event, encrypts the payload with AES-256-GCM + HPKE for authorized recipients, signs with Ed25519, and persists it in Room SQLite.",
                        "ينشئ حزمة CBOR ويشفّر محتواها بمفتاح المستلمين المخوّلين ويوقّعها بـ Ed25519 ثم يحفظها محلياً.",
                    ),
                liveStatus =
                    t("${ownCount.size} saved locally", "${ownCount.size} محفوظ محلياً"),
                isLiveActive = ownCount.isNotEmpty(),
            ),
            DemoNode(
                title = t("2. Relay node 1", "2. عقدة الترحيل 1"),
                role = t("Receives & stores encrypted copy", "استلام وحفظ نسخة مشفّرة"),
                detail =
                    t(
                        "Connects over Wi-Fi Direct TCP, exchanges HELLO / INVENTORY / REQUEST / DATA, verifies signature & hop limit without reading the payload, saves to Room, and returns STORED_ACK.",
                        "يتصل عبر Wi-Fi Direct وTCP، يتحقق من التوقيع دون قراءة المحتوى، يحفظ الحزمة محلياً ويرسل STORED_ACK.",
                    ),
                liveStatus =
                    t("$carried carried · ${mesh.peers} peer(s)", "$carried محمولة · ${mesh.peers} متصل"),
                isLiveActive = mesh.peers > 0 || carried > 0,
            ),
            DemoNode(
                title = t("3. Relay node 2", "3. عقدة الترحيل 2"),
                role = t("Store–carry–forward multi-hop", "حمل وتمرير متعدد القفزات"),
                detail =
                    t(
                        "When Relay 1 later meets another phone, it advertises its inventory and forwards the same encrypted bytes with decremented hops. Duplicate event IDs are ignored automatically.",
                        "عند التقاء الوسيط بهاتف آخر يعرض فهرسه ويمرر الحزمة المشفّرة نفسها مع إنقاص القفزات ومنع التكرار.",
                    ),
                liveStatus =
                    t("$forwarded acknowledged by peers", "$forwarded أكدتها الأجهزة"),
                isLiveActive = forwarded > 0,
            ),
            DemoNode(
                title = t("4. Internet gateway", "4. بوابة الإنترنت"),
                role = t("HTTPS CBOR upload when online", "رفع HTTPS عند توفر الإنترنت"),
                detail =
                    if (gatewayConfigured)
                        t(
                            "Configured URL: $gatewayUrl. Uploads queued signed CBOR events to POST /api/v1/mesh/events and polls /api/v1/mesh/updates for signed receipts.",
                            "العنوان المضبوط: $gatewayUrl. يرفع الحزم الموقّعة إلى البوابة ويسحب الإيصالات الموقّعة.",
                        )
                    else
                        t(
                            "No gateway address configured yet. Set an HTTPS address in Settings → Gateway / Backend address to enable automatic uploads when internet returns.",
                            "لم يُضبط عنوان بوابة بعد. اضبط عنوان HTTPS من الإعدادات ← عنوان البوابة / الخادم لتفعيل الرفع التلقائي عند عودة الإنترنت.",
                        ),
                liveStatus =
                    when {
                        syncTime > 0L -> t("Synced · ${stamp(syncTime)}", "تزامن · ${stamp(syncTime)}")
                        gatewayConfigured -> t("Configured · awaiting sync", "مضبوط · بانتظار المزامنة")
                        else -> t("Not configured in Settings", "غير مضبوط في الإعدادات")
                    },
                isLiveActive = syncTime > 0L,
            ),
            DemoNode(
                title = t("5. Backend / Authorized destination", "5. الخادم / الوجهة المخوّلة"),
                role = t("Decrypts & signs destination receipt", "فك التشفير وتوقيع إيصال الاستلام"),
                detail =
                    t(
                        "An offline Field Responder or the HTTPS reference gateway decrypts the HPKE envelope and signs a verified RECEIPT (or STATUS) packet, which propagates back through any relay to confirm delivery.",
                        "يفك المستجيب الميداني أو بوابة العرض التشفير ويوقّع إيصال استلام أو حالة يعود عبر أي جهاز وسيط لتأكيد الوصول.",
                    ),
                liveStatus =
                    when {
                        credential -> t("Responder key active", "مفتاح المستجيب مفعّل")
                        syncTime > 0L -> t("Gateway sync completed", "اكتملت مزامنة البوابة")
                        else -> t("Awaiting destination", "بانتظار الوجهة")
                    },
                isLiveActive = credential || syncTime > 0L,
            ),
        )

    val hopLabels =
        listOf(
            t("Wi-Fi Direct + TCP · encrypted CBOR", "Wi-Fi Direct + TCP · CBOR مشفّر"),
            t("Wi-Fi Direct + TCP · multi-hop forward", "Wi-Fi Direct + TCP · تمرير متعدد القفزات"),
            t("Wi-Fi Direct + TCP · reaches online phone", "Wi-Fi Direct + TCP · وصول لهاتف متصل"),
            t("HTTPS POST /api/v1/mesh/events ↔ signed receipt", "HTTPS POST /api/v1/mesh/events ↔ إيصال موقّع"),
        )

    // Demo-only banner
    Column(
        Modifier.fillMaxWidth()
            .clip(shape)
            .background(SoftAmber)
            .border(1.dp, Amber, shape)
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        StatusPill(t("DEMO ONLY", "للعرض فقط"), Amber, Color.White)
        Text(
            t(
                "Technical mesh demonstration screen for presentations. Ordinary users do not need to manage network connections.",
                "شاشة عرض تقني للشبكة المحلية فقط وليست جزءاً من مسار المستخدم العادي.",
            ),
            color = Ink,
            fontSize = 13.sp,
        )
    }

    heading(t("Mesh network demo", "عرض الشبكة المحلية"))

    // Live Relay Controls at the top for live demonstrations
    Box(Modifier.fillMaxWidth().background(Pine, shape)) {
        SignalArt(Modifier.align(Alignment.CenterEnd).size(116.dp))
        Column(
            Modifier.fillMaxWidth(.74f).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Text(t("Live Wi-Fi Direct relay", "الترحيل المباشر عبر Wi-Fi Direct"), color = Peach, fontSize = 13.sp)
            Text(
                when {
                    !mesh.active -> t("Relay inactive", "الترحيل غير نشط")
                    mesh.peers == 0 -> t("Waiting for peers", "بانتظار الأجهزة")
                    else -> t("Connected", "متصل")
                },
                color = Color.White,
                fontWeight = FontWeight.Bold,
                fontSize = 24.sp,
            )
            Text(
                t("${mesh.peers} connected peers", "${mesh.peers} أجهزة متصلة"),
                color = Color.White,
            )
        }
    }
    RelayControls(repo)

    // Live Telemetry Summary
    Panel {
        section(t("Live relay telemetry", "بيانات الترحيل المباشرة"))
        note(t("Packets carried on this phone", "الحزم المحفوظة على الهاتف") + "  ·  " + carried)
        note(t("Packets acknowledged by peers", "حزم أكدت الأجهزة استلامها") + "  ·  " + forwarded)
        note(
            t("Gateway address", "عنوان البوابة") +
                "  ·  " +
                if (gatewayConfigured) gatewayUrl else t("Not configured", "غير مضبوط")
        )
        note(
            t("Last gateway sync", "آخر مزامنة للبوابة") +
                "  ·  " +
                if (syncTime == 0L) t("No confirmed sync", "لا مزامنة مؤكدة") else stamp(syncTime)
        )
        if (gatewayRejected)
            note(
                t(
                    "The gateway rejected a packet. Its local history is retained.",
                    "رفضت البوابة حزمة. ما يزال سجلها محفوظاً على الهاتف.",
                )
            )
        OutlinedButton(
            {
                scope.launch {
                    repo.prune()
                    cleared = true
                }
            },
            Modifier.fillMaxWidth(),
        ) {
            Text(t("Clear expired relay cache", "مسح حزم الترحيل المنتهية"))
        }
        if (cleared) note(t("Expired relay cache cleared.", "مُسحت حزم الترحيل المنتهية."))
    }

    // Interactive Multi-Hop Visual Diagram (clean stacked card layout — no crushed columns)
    Panel {
        section(t("Multi-hop propagation pathway", "مسار انتشار الرسالة متعدد القفزات"))
        note(
            t(
                "Tap any node to inspect how an encrypted SOS or aid request travels from the victim to an authorized destination.",
                "اضغط على أي عقدة لمعرفة كيف تنتقل الاستغاثة المشفّرة من المتضرر حتى الوجهة المخوّلة.",
            )
        )
        Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            nodes.forEachIndexed { idx, node ->
                val selected = selectedStep == idx
                val borderColor =
                    when {
                        selected -> Pine
                        node.isLiveActive -> Pine.copy(alpha = 0.45f)
                        else -> Line
                    }
                val bg = if (selected) SoftPine else Color.White
                Row(
                    Modifier.fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .background(bg)
                        .border(if (selected) 2.dp else 1.dp, borderColor, RoundedCornerShape(12.dp))
                        .clickable { selectedStep = idx }
                        .padding(12.dp),
                    verticalAlignment = Alignment.Top,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Box(
                        Modifier.padding(top = 2.dp)
                            .size(26.dp)
                            .clip(CircleShape)
                            .background(if (node.isLiveActive || selected) Pine else SoftNeutral),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            "${idx + 1}",
                            color = if (node.isLiveActive || selected) Color.White else Muted,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                    Column(
                        Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Text(node.title, color = Ink, fontWeight = FontWeight.Bold, fontSize = 15.sp)
                        Text(node.role, color = Muted, fontSize = 13.sp)
                        StatusPill(
                            node.liveStatus,
                            if (node.isLiveActive) Pine else Muted,
                            if (node.isLiveActive) Color.White else SoftNeutral,
                        )
                    }
                }
                if (idx < nodes.lastIndex) {
                    Row(
                        Modifier.fillMaxWidth().padding(start = 24.dp, top = 2.dp, bottom = 2.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Box(Modifier.width(2.dp).height(18.dp).background(Pine.copy(alpha = 0.45f)))
                        Text(hopLabels[idx], color = Muted, fontSize = 11.sp)
                    }
                }
            }
        }
        HorizontalDivider(color = Line)
        val activeNode = nodes[selectedStep.coerceIn(nodes.indices)]
        Text(activeNode.title, color = Pine, fontWeight = FontWeight.Bold, fontSize = 15.sp)
        note(activeNode.detail)
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            TextButton(
                { selectedStep = (selectedStep - 1).coerceAtLeast(0) },
                enabled = selectedStep > 0,
            ) {
                Text(t("Previous hop", "القفزة السابقة"))
            }
            TextButton(
                { selectedStep = (selectedStep + 1).coerceAtMost(nodes.lastIndex) },
                enabled = selectedStep < nodes.lastIndex,
            ) {
                Text(t("Next hop", "القفزة التالية"))
            }
        }
    }

    // What happens when a node receives a request
    Panel {
        section(t("When a relay receives a request", "عند استلام عقدة وسيطة لطلب"))
        val rxSteps =
            listOf(
                t("1. Receive length-framed CBOR DATA over Wi-Fi Direct TCP.", "1. استلام إطار DATA مشفّر عبر Wi-Fi Direct وTCP."),
                t("2. Verify Ed25519 signature, expiry & hop ceiling (payload stays encrypted).", "2. التحقق من توقيع Ed25519 والصلاحية والقفزات (يبقى المحتوى مشفّراً)."),
                t("3. Commit packet to local SQLite spool and reply with STORED_ACK.", "3. حفظ الحزمة في قاعدة البيانات المحلية وإرسال STORED_ACK."),
                t("4. Advertise in INVENTORY to forward onward on the next encounter.", "4. عرض الحزمة في الفهرس لتمريرها عند اللقاء القادم."),
            )
        rxSteps.forEach { note(it) }
    }

    // Presenter tools: Field Responder Credential
    Panel {
        section(t("Demo · Field responder", "للعرض · المستجيب الميداني"))
        note(
            if (credential)
                t(
                    "Verified responder credential on this phone.",
                    "اعتماد ميداني موثّق على هذا الهاتف.",
                )
            else
                t(
                    "Import a training responder credential to demonstrate decrypting addressed requests.",
                    "استورد اعتماد مستجيب تدريبي لعرض فك تشفير الطلبات الموجّهة.",
                )
        )
        if (credential) WideButton(t("Open responder inbox", "فتح وارد المستجيب"), openInbox)
        OutlinedButton({ picker.launch(arrayOf("*/*")) }, enabled = !busy) {
            Text(t("Import credential", "استيراد اعتماد"))
        }
        if (imported == 2)
            Text(
                t(
                    "Invalid, expired or unrecognized credential.",
                    "اعتماد غير صالح أو منتهي أو غير معروف.",
                ),
                color = Brick,
            )
    }
}
