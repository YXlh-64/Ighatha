package dz.connectedrelief.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.LocalActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import dz.connectedrelief.protocol.*
import java.net.URI
import kotlinx.coroutines.*

@Composable
fun NetworkScreen(repo: Repository) {
    val context = LocalContext.current
    val mesh by repo.mesh.collectAsState()
    val carried by remember { repo.store.carried() }.collectAsState(0)
    val forwarded by remember { repo.store.forwarded() }.collectAsState(0)
    val scope = rememberCoroutineScope()
    var enabled by remember { mutableStateOf(repo.prefs.getBoolean("relay", false)) }
    var denied by remember { mutableStateOf(false) }
    var cleared by remember { mutableStateOf(false) }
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
    LaunchedEffect(mesh) { enabled = repo.prefs.getBoolean("relay", false) }
    heading(t("Offline network", "الشبكة المحلية"))
    Box(Modifier.fillMaxWidth().background(Pine, shape)) {
        SignalArt(Modifier.align(Alignment.CenterEnd).size(116.dp))
        Column(
            Modifier.fillMaxWidth(.72f).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Text(t("Relay status", "حالة الترحيل"), color = Lime)
            Text(
                when {
                    !mesh.active -> t("Paused", "متوقف")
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
    note(
        t(
            "When enabled, this phone discovers nearby devices and carries encrypted requests. Bluetooth and Wi-Fi use battery. A notification lets you pause at any time.",
            "عند التفعيل، يكتشف هاتفك الأجهزة القريبة وينقل طلبات مشفّرة. يستهلك البلوتوث والواي فاي شحن البطارية. يمكنك إيقاف الترحيل من الإشعار.",
        )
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
    if (denied || mesh.fault.isNotEmpty())
        Panel {
            note(
                when (if (denied) "permission" else mesh.fault) {
                    "gms" ->
                        t(
                            "Install or update Google Play services to use nearby relay.",
                            "ثبّت أو حدّث خدمات Google Play لاستخدام الترحيل.",
                        )
                    "radio" ->
                        t(
                            "Turn on Bluetooth and Wi-Fi to find nearby phones.",
                            "فعّل البلوتوث والواي فاي للعثور على الهواتف القريبة.",
                        )
                    "permission" ->
                        t(
                            "Allow nearby devices in app permissions. Older Android versions also need location permission and location services.",
                            "اسمح بالوصول إلى الأجهزة القريبة. تتطلب الإصدارات القديمة إذن الموقع وتفعيل خدمة الموقع.",
                        )
                    else ->
                        t(
                            "Radio unavailable. Check local radios and location settings. Discovery will retry.",
                            "تعذر تشغيل الاتصال. تحقق من أجهزة الاتصال وخدمة الموقع. ستُعاد المحاولة.",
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
                    else Intent(Settings.ACTION_SETTINGS)
                )
            }) {
                Text(t("Open phone settings", "فتح إعدادات الهاتف"))
            }
        }
    Panel {
        section(t("Relay activity", "نشاط الترحيل"))
        if (BuildConfig.GATEWAY_ORIGIN.isNotEmpty() && repo.gatewayUrl.isEmpty())
            note(t("Online sync is paused in Settings.", "المزامنة عبر الإنترنت متوقفة في الإعدادات."))
        else if (repo.gatewayUrl.isEmpty())
            note(t(
                "No coordination gateway is set on this phone. To upload requests when online, save the platform address in Settings.",
                "لم تُضبط بوابة التنسيق على هذا الهاتف. لرفع الطلبات عند الاتصال بالإنترنت، احفظ عنوان المنصة في الإعدادات.",
            ))
        note(t("Packets carried on this phone", "الحزم المحفوظة على الهاتف") + "  ·  " + carried)
        note(t("Packets acknowledged by peers", "حزم أكدت الأجهزة استلامها") + "  ·  " + forwarded)
        val sync = maxOf(mesh.sync, repo.prefs.getLong("lastSync", 0))
        note(
            t("Last gateway sync", "آخر مزامنة للبوابة") +
                "  ·  " +
                if (sync == 0L) t("No confirmed sync", "لا مزامنة مؤكدة") else stamp(sync)
        )
        if (repo.prefs.getBoolean("gatewayRejected", false))
            note(
                t(
                    "The gateway rejected a packet. Its local history is retained.",
                    "رفضت البوابة حزمة. ما يزال سجلها محفوظاً على الهاتف.",
                )
            )
    }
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

@Composable
fun SettingsScreen(repo: Repository, openInbox: () -> Unit) {
    val activity = requireNotNull(LocalActivity.current)
    val scope = rememberCoroutineScope()
    var credential by remember { mutableStateOf(false) }
    var imported by remember { mutableIntStateOf(0) }
    var busy by remember { mutableStateOf(false) }
    val ar = LocalArabic.current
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
    heading(t("Settings", "الإعدادات"))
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
    Panel {
        section(t("Field responder", "المستجيب الميداني"))
        note(
            if (credential)
                t(
                    "Verified responder credential on this phone.",
                    "اعتماد ميداني موثّق على هذا الهاتف.",
                )
            else
                t(
                    "Import the credential issued for this training phone to open addressed requests.",
                    "استورد الاعتماد الصادر لهاتف التدريب لفتح الطلبات الموجّهة إليه.",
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
    Panel {
        section(t("Coordination gateway", "بوابة التنسيق"))
        if (BuildConfig.GATEWAY_ORIGIN.isNotEmpty()) {
            var enabled by remember { mutableStateOf(repo.gatewayUrl.isNotEmpty()) }
            note(BuildConfig.GATEWAY_ORIGIN)
            OutlinedButton({
                enabled = !enabled
                repo.prefs.edit().putBoolean("deploymentGatewayEnabled", enabled).apply()
                repo.gatewayWake.trySend(Unit)
            }) {
                Text(if (enabled) t("Pause online sync", "إيقاف المزامنة عبر الإنترنت")
                    else t("Enable online sync", "تفعيل المزامنة عبر الإنترنت"))
            }
            return@Panel
        }
        var base by remember { mutableStateOf(repo.gatewayUrl) }
        var addressResult by remember { mutableIntStateOf(0) }
        note(
            t(
                "Optional HTTPS address supplied by your team. The relay can upload encrypted packets when internet returns.",
                "عنوان HTTPS اختياري يوفره فريقك. يرفع الوسيط الحزم المشفّرة عند عودة الإنترنت.",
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
            singleLine = true,
        )
        OutlinedButton({
            val url = base.trim().trimEnd('/')
            if (
                url.isEmpty() ||
                    runCatching {
                            val u = URI(url)
                            u.scheme == "https" &&
                                !u.host.isNullOrEmpty() &&
                                u.userInfo == null &&
                                u.query == null &&
                                u.fragment == null
                        }
                        .getOrDefault(false)
            ) {
                repo.prefs.edit().putString("gateway", url).apply()
                repo.gatewayWake.trySend(Unit)
                addressResult = 1
            } else addressResult = 2
        }) {
            Text(t("Save address", "حفظ العنوان"))
        }
        if (addressResult != 0)
            note(
                if (addressResult == 1) t("Address saved.", "حُفظ العنوان.")
                else t("Enter a valid HTTPS address.", "أدخل عنوان HTTPS صالحاً.")
            )
    }
    Panel {
        section(t("Request lifetime", "مدة صلاحية الطلب"))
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
                "Applies to new transmissions. Expiry does not close an incident.",
                "تطبق على عمليات الإرسال الجديدة. انتهاء الصلاحية لا يغلق الحادث.",
            )
        )
    }
    note(
        t(
            "Clearing app data or reinstalling erases your incident keys. You will lose the ability to update or cancel those requests.",
            "عند مسح بيانات التطبيق أو إعادة تثبيته تفقد مفاتيح طلباتك ولا يمكنك تعديلها أو إلغاؤها.",
        )
    )
}
