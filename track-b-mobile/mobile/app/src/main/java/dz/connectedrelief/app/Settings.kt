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
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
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
fun SettingsScreen(repo: Repository, openInbox: () -> Unit) {
    val activity = requireNotNull(LocalActivity.current)
    val ar = LocalArabic.current
    var base by remember { mutableStateOf(repo.gatewayUrl) }
    var savedGateway by remember { mutableStateOf(repo.gatewayUrl) }
    var addressResult by remember { mutableIntStateOf(0) } // 1=saved, 2=invalid, 3=cleared

    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        heading(t("Settings", "الإعدادات"))
        note(
            t(
                "Configure language, request retention, and optional coordination gateway sync.",
                "ضبط اللغة ومدة صلاحية الطلبات ومزامنة بوابة التنسيق الاختيارية.",
            )
        )
    }

    SectionDivider()

    // A. Language
    MinimalSection {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Glyph("globe", TealAccent, 18)
            section(t("Language", "اللغة"))
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf("en" to "English", "ar" to "العربية").forEach { (lang, label) ->
                PaletteChip(
                    selected = (lang == "ar") == ar,
                    label = label,
                    onClick = {
                        repo.prefs.edit().putString("lang", lang).apply()
                        activity.recreate()
                    },
                )
            }
        }
    }

    SectionDivider()

    // B. Aid Request Lifetime (separate from SOS lifetime)
    MinimalSection {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Glyph("clock", TealAccent, 18)
            section(t("Aid request lifetime", "مدة صلاحية طلب الإغاثة"))
        }
        var hours by remember { mutableIntStateOf(repo.prefs.getInt("hours", 24)) }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(6, 12, 24).forEach { h ->
                PaletteChip(
                    selected = hours == h,
                    label = t("${h}h", "${h} س"),
                    onClick = {
                        hours = h
                        repo.prefs.edit().putInt("hours", h).apply()
                    },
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

    SectionDivider()

    // C. Gateway / Backend Address
    MinimalSection(verticalSpacing = 12.dp) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                Modifier.weight(1f),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Glyph("server", TealAccent, 18)
                section(t("Gateway / Backend address", "عنوان البوابة / الخادم"))
            }
            Spacer(Modifier.width(8.dp))
            StatusPill(
                if (savedGateway.isNotBlank()) t("Configured", "مضبوط")
                else t("Not set", "غير مضبوط"),
                if (savedGateway.isNotBlank()) DeepTeal else Muted,
                if (savedGateway.isNotBlank()) PaleGreen else SoftNeutral,
            )
        }
        if (BuildConfig.GATEWAY_ORIGIN.isNotEmpty()) {
            var enabled by remember { mutableStateOf(repo.gatewayUrl.isNotEmpty()) }
            Text(
                BuildConfig.GATEWAY_ORIGIN,
                color = DeepTeal,
                fontSize = 14.sp,
                fontWeight = FontWeight.Medium,
            )
            OutlinedButton(
                onClick = {
                    enabled = !enabled
                    repo.prefs.edit().putBoolean("deploymentGatewayEnabled", enabled).apply()
                    savedGateway = repo.gatewayUrl
                    repo.gatewayWake.trySend(Unit)
                },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                shape = buttonShape,
                border = BorderStroke(1.dp, if (enabled) BurntOrange else DeepTeal),
                colors =
                    ButtonDefaults.outlinedButtonColors(
                        contentColor = if (enabled) BurntOrange else DeepTeal
                    ),
            ) {
                Text(
                    if (enabled) t("Pause online sync", "إيقاف المزامنة عبر الإنترنت")
                    else t("Enable online sync", "تفعيل المزامنة عبر الإنترنت"),
                    fontWeight = FontWeight.SemiBold,
                )
            }
            return@MinimalSection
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
            placeholder = { Text("https://gateway.example.org:8443", color = Muted.copy(alpha = 0.7f)) },
            singleLine = true,
            shape = fieldShape,
            colors = paletteTextFieldColors(),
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
                modifier = Modifier.heightIn(min = 48.dp),
                elevation = ButtonDefaults.buttonElevation(defaultElevation = 0.dp),
                colors = ButtonDefaults.buttonColors(containerColor = DeepTeal, contentColor = Color.White),
                shape = buttonShape,
            ) {
                Text(t("Save address", "حفظ العنوان"), fontWeight = FontWeight.SemiBold)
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
                    modifier = Modifier.heightIn(min = 48.dp),
                    shape = buttonShape,
                    border = BorderStroke(1.dp, ControlOutline),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = DeepTeal),
                ) {
                    Text(t("Clear", "مسح"), fontWeight = FontWeight.SemiBold)
                }
            }
        }
        when (addressResult) {
            1 ->
                Row(
                    Modifier.fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(PaleGreen.copy(alpha = 0.75f))
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Glyph("check", DeepTeal, 16)
                    Text(
                        t("Gateway address saved.", "حُفظ عنوان البوابة."),
                        color = DeepTeal,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            3 -> note(t("Gateway address cleared.", "تم مسح عنوان البوابة."))
            2 ->
                Text(
                    t(
                        "Enter a valid HTTPS address (e.g. https://host:8443).",
                        "أدخل عنوان HTTPS صالحاً (مثل https://host:8443).",
                    ),
                    color = BurntOrange,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                )
        }
    }

    SectionDivider()

    RelayStatus(repo)
    SectionDivider()
    ResponderAccess(repo, openInbox)
    SectionDivider()

    // Local key notice
    Row(
        verticalAlignment = Alignment.Top,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Glyph("lock", MutedOlive, 17)
        note(
            t(
                "Clearing app data or reinstalling erases your request keys. You will lose the ability to update or cancel those requests.",
                "عند مسح بيانات التطبيق أو إعادة تثبيته تفقد مفاتيح طلباتك ولا يمكنك تعديلها أو إلغاؤها.",
            )
        )
    }
}

@Composable
private fun RelayStatus(repo: Repository) {
    val mesh by repo.mesh.collectAsState()
    val carried by remember(repo) { repo.store.carried() }.collectAsState(0)
    val scope = rememberCoroutineScope()
    var cleared by remember { mutableStateOf(false) }
    var lastSync by remember { mutableLongStateOf(repo.prefs.getLong("lastSync", 0L)) }
    var rejected by remember { mutableStateOf(repo.prefs.getBoolean("gatewayRejected", false)) }
    DisposableEffect(repo.prefs) {
        val listener = SharedPreferences.OnSharedPreferenceChangeListener { prefs, key ->
            when (key) {
                "lastSync" -> lastSync = prefs.getLong("lastSync", 0L)
                "gatewayRejected" -> rejected = prefs.getBoolean("gatewayRejected", false)
            }
        }
        repo.prefs.registerOnSharedPreferenceChangeListener(listener)
        onDispose { repo.prefs.unregisterOnSharedPreferenceChangeListener(listener) }
    }
    MinimalSection {
        section(t("Relay status", "حالة الترحيل"))
        note(t("Connected phones · ${mesh.peers}", "الهواتف المتصلة · ${mesh.peers}"))
        note(t("Packets carried · $carried", "الحزم المحمولة · $carried"))
        val time = maxOf(mesh.sync, lastSync)
        note(
            t("Last gateway sync", "آخر مزامنة للبوابة") + " · " +
                if (time == 0L) t("No confirmed sync", "لا مزامنة مؤكدة") else stamp(time)
        )
        if (rejected) note(
            t(
                "The gateway rejected a packet. Its local history is retained.",
                "رفضت البوابة حزمة. ما يزال سجلها محفوظاً على الهاتف.",
            )
        )
        OutlinedButton({ scope.launch { repo.prune(); cleared = true } }) {
            Text(t("Clear expired relay cache", "مسح حزم الترحيل المنتهية"))
        }
        if (cleared) note(t("Expired relay cache cleared.", "مُسحت حزم الترحيل المنتهية."))
    }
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

    val (pillLabel, pillFg, pillBg) =
        when {
            !enabled -> Triple(t("Off", "متوقف"), Muted, SoftNeutral)
            mesh.peers > 0 ->
                Triple(
                    t("${mesh.peers} connected", "${mesh.peers} متصل"),
                    DeepTeal,
                    PaleGreen,
                )
            mesh.active -> Triple(t("Active", "نشط"), DeepTeal, SoftTeal)
            else -> Triple(t("Starting", "قيد البدء"), BurntOrange, SoftAmber)
        }

    MinimalSection(verticalSpacing = 10.dp) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Glyph("radio", if (enabled) DeepTeal else TealAccent, 19)
                section(t("Offline relay", "الترحيل دون إنترنت"))
            }
            StatusPill(pillLabel, pillFg, pillBg)
        }
        note(
            when {
                !enabled ->
                    t(
                        "Enable relay to send and carry encrypted requests automatically over nearby Wi-Fi Direct. This uses battery while active.",
                        "فعّل الترحيل لإرسال الطلبات المشفّرة وحملها تلقائياً عبر Wi-Fi Direct مع الهواتف القريبة. يستهلك الترحيل البطارية أثناء تشغيله.",
                    )
                mesh.peers > 0 -> t("Connected peers: ${mesh.peers}", "الأجهزة المتصلة: ${mesh.peers}")
                mesh.active -> t("Relay is waiting for a nearby phone.", "الترحيل بانتظار هاتف قريب.")
                else -> t("Relay enabled. Waiting for Wi-Fi Direct.", "الترحيل مفعّل. بانتظار Wi-Fi Direct.")
            }
        )
        if (enabled) {
            OutlinedButton(
                onClick = {
                    repo.prefs.edit().putBoolean("relay", false).apply()
                    context.stopService(Intent(context, RelayService::class.java))
                    enabled = false
                    denied = false
                    repo.mesh.value = MeshState(sync = mesh.sync)
                },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                shape = buttonShape,
                border = BorderStroke(1.2.dp, DeepTeal),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = DeepTeal),
            ) {
                Text(t("Pause relay", "إيقاف الترحيل"), fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
            }
        } else {
            WideButton(
                t("Enable relay", "تفعيل الترحيل"),
                {
                    val needed = radioPermissions().toMutableList()
                    if (Build.VERSION.SDK_INT >= 33) needed += Manifest.permission.POST_NOTIFICATIONS
                    val missing =
                        needed.filter {
                            context.checkSelfPermission(it) != PackageManager.PERMISSION_GRANTED
                        }
                    if (missing.isEmpty()) enable() else perm.launch(missing.toTypedArray())
                },
            )
        }
    }
    if (denied || enabled && mesh.fault.isNotEmpty())
        Panel(containerColor = SoftAmber) {
            Text(
                when (if (denied) "permission" else mesh.fault) {
                    "location" ->
                        t(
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
                },
                color = DeepTeal,
                fontSize = 13.sp,
                lineHeight = 19.sp,
            )
            OutlinedButton(
                onClick = {
                    context.startActivity(
                        if (denied || mesh.fault == "permission")
                            Intent(
                                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                android.net.Uri.parse("package:" + context.packageName),
                            )
                        else if (mesh.fault == "location") Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)
                        else Intent(Settings.ACTION_SETTINGS)
                    )
                },
                shape = buttonShape,
                border = BorderStroke(1.dp, BurntOrange),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = BurntOrange),
            ) {
                Text(t("Open phone settings", "فتح إعدادات الهاتف"), fontWeight = FontWeight.SemiBold)
            }
        }
}

@Composable
private fun ResponderAccess(repo: Repository, openInbox: () -> Unit) {
    val activity = requireNotNull(LocalActivity.current)
    val scope = rememberCoroutineScope()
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
                    credential = withContext(Dispatchers.IO) { repo.responder() != null }
                    busy = false
                }
            }
        }

    MinimalSection {
        section(t("Field responder", "المستجيب الميداني"))
        note(
            if (credential)
                t(
                    "Verified responder credential on this phone.",
                    "اعتماد ميداني موثّق على هذا الهاتف.",
                )
            else
                t(
                    "Import your responder credential to open requests addressed to you.",
                    "استورد اعتمادك لفتح الطلبات الموجّهة إليك.",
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
