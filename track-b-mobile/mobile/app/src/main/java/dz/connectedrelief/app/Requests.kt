package dz.connectedrelief.app

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dz.connectedrelief.protocol.*
import kotlinx.coroutines.*

@Composable
private fun conditions() = listOf(t("Injured", "مصاب"), t("Trapped", "عالق"), t("Other", "أخرى"))

@Composable
private fun severities() = listOf(t("Normal", "عادية"), t("High", "عالية"), t("Critical", "حرجة"))

@Composable
private fun needs() =
    listOf(
        t("Rescue", "إنقاذ"),
        t("Medical", "طبابة"),
        t("Water", "ماء"),
        t("Food", "غذاء"),
        t("Shelter", "مأوى"),
        t("Other", "أخرى"),
    )

private val FixSaver =
    androidx.compose.runtime.saveable.Saver<Fix?, LongArray>(
        save = {
            it?.let { f ->
                longArrayOf(f.lat.toLong(), f.lon.toLong(), f.accuracy.toLong(), f.time)
            } ?: longArrayOf()
        },
        restore = { a ->
            if (a.isEmpty()) null else Fix(a[0].toInt(), a[1].toInt(), a[2].toInt(), a[3])
        },
    )

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Choices(
    label: String,
    values: List<String>,
    selected: (Int) -> Boolean,
    choose: (Int) -> Unit,
) {
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        Text(label, color = DeepTeal, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            values.forEachIndexed { i, name ->
                PaletteChip(selected = selected(i), label = name, onClick = { choose(i) })
            }
        }
    }
}

/**
 * Fast emergency SOS screen: auto-detects current location and lets the user choose emergency
 * priority with a prominent Send SOS button. No description or detailed form is required.
 */
@Composable
fun SosQuickScreen(repo: Repository, saved: (String) -> Unit) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    val operation = rememberSaveable { newId().hex() }
    var severity by rememberSaveable { mutableIntStateOf(Severity.HIGH.ordinal) }
    var fix by rememberSaveable(stateSaver = FixSaver) { mutableStateOf<Fix?>(null) }
    var cached by rememberSaveable { mutableStateOf(false) }
    var locating by remember { mutableStateOf(false) }
    var locationNotice by rememberSaveable { mutableIntStateOf(0) } // 1=unavailable, 2=denied
    var confirm by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var saveFailed by rememberSaveable { mutableStateOf(false) }
    var last by remember { mutableLongStateOf(-3000) }

    fun hasLocationPermission(): Boolean =
        context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) ==
            PackageManager.PERMISSION_GRANTED ||
            context.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) ==
                PackageManager.PERMISSION_GRANTED

    fun detectLocation() {
        if (locating) return
        locating = true
        locationNotice = 0
        scope.launch {
            val result = runCatching { locate(context) }.getOrNull()
            if (result == null) {
                locationNotice = 1
            } else {
                fix = result.first
                cached = result.second
            }
            locating = false
        }
    }

    val permission =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r
            ->
            if (r.values.any { it }) detectLocation() else locationNotice = 2
        }

    LaunchedEffect(Unit) {
        if (fix == null && hasLocationPermission()) detectLocation()
    }

    val priorityOptions =
        listOf(
            Triple(
                Severity.CRITICAL.ordinal,
                t("Critical", "حرجة"),
                t("Immediate danger, life-threatening or trapped", "خطر فوري يهدد الحياة أو احتجاز"),
            ),
            Triple(
                Severity.HIGH.ordinal,
                t("High", "عالية"),
                t("Urgent injury or immediate assistance needed", "إصابة عاجلة أو حاجة لتدخل فوري"),
            ),
            Triple(
                Severity.NORMAL.ordinal,
                t("Normal", "عادية"),
                t("Emergency check-in or non-life-threatening hazard", "نداء طوارئ أو خطر متوسط"),
            ),
        )

    Column(Modifier.fillMaxSize()) {
        Column(
            Modifier.weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 20.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            // Minimal Emergency Header
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Glyph("sos", SosRed, 28)
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    heading(t("Send an SOS", "إرسال استغاثة"))
                    Text(
                        t("Fast offline distress signal", "نداء استغاثة فوري دون إنترنت"),
                        color = SosRed,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }

            SectionDivider()

            // 1. Automatically detected location
            MinimalSection {
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Glyph("pin", TealAccent, 18)
                        section(t("Current location", "الموقع الحالي"))
                    }
                    when {
                        locating -> StatusPill(t("Detecting…", "جارٍ التحديد…"), BurntOrange, SoftAmber)
                        fix != null -> StatusPill(t("Detected", "تم التحديد"), DeepTeal, PaleGreen)
                        else -> StatusPill(t("Not detected", "غير محدد"), Muted, SoftNeutral)
                    }
                }
                if (fix != null) {
                    val loc = fix!!
                    Text(
                        "${"%.5f".format(loc.lat / 1e6)}, ${"%.5f".format(loc.lon / 1e6)}  (± ${loc.accuracy} m)",
                        color = DeepTeal,
                        fontWeight = FontWeight.Bold,
                        fontSize = 15.sp,
                    )
                    note(
                        (if (cached) t("Last known device fix", "آخر موقع معروف للجهاز")
                        else t("GPS / device fix", "موقع الجهاز المباشر")) +
                            " · " +
                            stamp(loc.time)
                    )
                } else if (locating) {
                    note(
                        t(
                            "Detecting your coordinates automatically…",
                            "جارٍ تحديد إحداثياتك تلقائياً…",
                        )
                    )
                } else {
                    note(
                        when (locationNotice) {
                            2 ->
                                t(
                                    "Location permission denied. You can still send the SOS without coordinates.",
                                    "لم يُمنح إذن الموقع. ما يزال بإمكانك إرسال الاستغاثة دون إحداثيات.",
                                )
                            1 ->
                                t(
                                    "Location unavailable. Retry or send the SOS immediately.",
                                    "تعذر تحديد الموقع. أعد المحاولة أو أرسل الاستغاثة فوراً.",
                                )
                            else ->
                                t(
                                    "Attach your current location automatically, or send immediately.",
                                    "أرفق موقعك الحالي تلقائياً أو أرسل الاستغاثة فوراً.",
                                )
                        }
                    )
                }
                OutlinedButton(
                    onClick = {
                        if (hasLocationPermission()) detectLocation()
                        else
                            permission.launch(
                                arrayOf(
                                    Manifest.permission.ACCESS_FINE_LOCATION,
                                    Manifest.permission.ACCESS_COARSE_LOCATION,
                                )
                            )
                    },
                    enabled = !locating,
                    shape = buttonShape,
                    border = BorderStroke(1.dp, ControlOutline),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = DeepTeal),
                ) {
                    Glyph("pin", TealAccent, 16)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        when {
                            locating -> t("Finding location…", "جارٍ تحديد الموقع…")
                            fix != null -> t("Refresh location", "تحديث الموقع")
                            else -> t("Detect my location", "تحديد موقعي")
                        },
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }

            SectionDivider()

            // 2. Emergency priority
            MinimalSection(verticalSpacing = 10.dp) {
                section(t("Emergency priority", "أولوية الطوارئ"))
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    priorityOptions.forEach { (ordinal, title, subtitle) ->
                        val picked = severity == ordinal
                        val accentColor =
                            when (ordinal) {
                                Severity.CRITICAL.ordinal -> SosRed
                                Severity.HIGH.ordinal -> BurntOrange
                                else -> DeepTeal
                            }
                        val pickedBg =
                            when (ordinal) {
                                Severity.CRITICAL.ordinal -> SoftSosRed
                                Severity.HIGH.ordinal -> SoftAmber
                                else -> PaleGreen.copy(alpha = 0.65f)
                            }
                        val bgColor = if (picked) pickedBg else SoftSurface
                        Row(
                            Modifier.fillMaxWidth()
                                .clip(RoundedCornerShape(12.dp))
                                .background(bgColor)
                                .then(
                                    if (picked)
                                        Modifier.border(1.5.dp, accentColor, RoundedCornerShape(12.dp))
                                    else Modifier.border(1.dp, Hairline, RoundedCornerShape(12.dp))
                                )
                                .clickable { severity = ordinal }
                                .padding(horizontal = 14.dp, vertical = 12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            Box(
                                Modifier.size(22.dp)
                                    .clip(CircleShape)
                                    .background(if (picked) accentColor else Color.Transparent)
                                    .border(1.5.dp, if (picked) accentColor else ControlOutline, CircleShape),
                                contentAlignment = Alignment.Center,
                            ) {
                                if (picked) Glyph("check", Color.White, 12)
                            }
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                Text(
                                    title,
                                    color = if (picked) accentColor else DeepTeal,
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 15.sp,
                                )
                                note(subtitle)
                            }
                        }
                    }
                }
            }

            if (saveFailed)
                Text(
                    t(
                        "Could not save SOS. Please try again.",
                        "تعذر حفظ الاستغاثة. يرجى المحاولة مجدداً.",
                    ),
                    color = SosRed,
                    fontWeight = FontWeight.Medium,
                )
            if (!repo.canEncrypt())
                note(
                    t(
                        "Recipient directory unavailable or expired. Ask the organizer for an updated build.",
                        "دليل المستلمين غير متاح أو منتهي الصلاحية. اطلب نسخة محدثة.",
                    )
                )
        }

        // Prominent sticky bottom SOS button (#D32F2F)
        SectionDivider()
        Column(
            Modifier.fillMaxWidth()
                .background(CardBg)
                .padding(horizontal = 20.dp, vertical = 14.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Button(
                onClick = {
                    saveFailed = false
                    confirm = true
                },
                modifier = Modifier.fillMaxWidth().heightIn(min = 58.dp),
                enabled = !busy && repo.canEncrypt(),
                shape = buttonShape,
                elevation = ButtonDefaults.buttonElevation(defaultElevation = 0.dp, pressedElevation = 0.dp),
                colors =
                    ButtonDefaults.buttonColors(
                        containerColor = SosRed,
                        contentColor = Color.White,
                        disabledContainerColor = SageGreen.copy(alpha = 0.45f),
                    ),
            ) {
                Glyph("sos", Color.White, 24)
                Spacer(Modifier.width(10.dp))
                Text(
                    t("Send SOS", "إرسال استغاثة"),
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
        }
    }

    if (confirm)
        AlertDialog(
            onDismissRequest = { if (!busy) confirm = false },
            containerColor = CardBg,
            shape = RoundedCornerShape(20.dp),
            title = {
                Text(
                    t("Confirm SOS", "تأكيد الاستغاثة"),
                    color = DeepTeal,
                    fontWeight = FontWeight.Bold,
                )
            },
            text = {
                val locLine =
                    fix?.let {
                        t(
                            "Location: ${"%.5f".format(it.lat / 1e6)}, ${"%.5f".format(it.lon / 1e6)}",
                            "الموقع: ${"%.5f".format(it.lat / 1e6)}, ${"%.5f".format(it.lon / 1e6)}",
                        )
                    } ?: t("Location: not attached", "الموقع: غير مرفق")
                Text(
                    t("Emergency SOS", "نداء استغاثة") +
                        " · " +
                        severities()[severity] +
                        "\n" +
                        locLine +
                        "\n\n" +
                        t(
                            "Save this SOS on your phone now for encrypted emergency forwarding.",
                            "احفظ نداء الاستغاثة على هاتفك الآن لترحيله مشفّراً إلى المستجيبين.",
                        ),
                    color = Muted,
                )
            },
            confirmButton = {
                TextButton(
                    {
                        if (!busy && SystemClock.elapsedRealtime() - last >= 2000) {
                            busy = true
                            last = SystemClock.elapsedRealtime()
                            val snapshot =
                                Snapshot(
                                    condition = 2,
                                    severity = Severity.entries[severity],
                                    people = 1,
                                    needs = 1,
                                    description = "",
                                    landmark = "",
                                    fix = fix,
                                )
                            scope.launch {
                                val result = runCatching {
                                    withContext(Dispatchers.IO) {
                                        repo.submit(
                                            Incident.SOS,
                                            snapshot,
                                            existing = null,
                                            expected = null,
                                            operation = operation,
                                        )
                                    }
                                }
                                busy = false
                                confirm = false
                                result.onSuccess(saved).onFailure { saveFailed = true }
                            }
                        }
                    },
                    enabled = !busy,
                ) {
                    Text(
                        t("Confirm and save", "تأكيد وحفظ"),
                        color = SosRed,
                        fontWeight = FontWeight.Bold,
                    )
                }
            },
            dismissButton = {
                TextButton({ confirm = false }, enabled = !busy) {
                    Text(t("Cancel", "إلغاء"), color = Muted, fontWeight = FontWeight.SemiBold)
                }
            },
        )
}

/**
 * Structured scrollable Aid request form (also reused for updating/renewing existing requests),
 * with a sticky submission bar at the bottom of the screen.
 */
@Composable
fun RequestForm(
    repo: Repository,
    type: Incident,
    existing: IncidentRow?,
    linked: String?,
    saved: (String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    val context = LocalContext.current
    var loaded by rememberSaveable { mutableStateOf(false) }
    val operation = rememberSaveable { newId().hex() }
    var condition by rememberSaveable { mutableIntStateOf(2) }
    var severity by rememberSaveable { mutableIntStateOf(if (type == Incident.SOS) 1 else 0) }
    var count by rememberSaveable { mutableStateOf("1") }
    var mask by rememberSaveable { mutableIntStateOf(if (type == Incident.SOS) 1 else 4) }
    var description by rememberSaveable { mutableStateOf("") }
    var landmark by rememberSaveable { mutableStateOf("") }
    var fix by rememberSaveable(stateSaver = FixSaver) { mutableStateOf<Fix?>(null) }
    var cached by rememberSaveable { mutableStateOf(false) }
    var locating by remember { mutableStateOf(false) }
    var notice by rememberSaveable { mutableIntStateOf(0) }
    var confirm by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var last by remember { mutableLongStateOf(-3000) }
    LaunchedEffect(existing?.id) {
        if (loaded) return@LaunchedEffect
        val data =
            try {
                withContext(Dispatchers.IO) {
                    repo.draft(type, existing?.id) ?: existing?.let(repo::snapshot)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                notice = 5
                return@LaunchedEffect
            }
        data?.let {
            condition = it.condition
            severity = it.severity.ordinal
            count = it.people.toString()
            mask = it.needs
            description = it.description
            landmark = it.landmark
            fix = it.fix
            cached = fix != null
        }
        loaded = true
    }
    val snapshot =
        Snapshot(
            condition,
            Severity.entries[severity],
            count.toIntOrNull() ?: 0,
            mask,
            description,
            landmark,
            fix,
        )
    var invalid by remember { mutableStateOf(false) }
    fun findLocation() {
        locating = true
        notice = 0
        scope.launch {
            val result = runCatching { locate(context) }.getOrNull()
            if (result == null) notice = 1
            else {
                fix = result.first
                cached = result.second
            }
            locating = false
        }
    }
    val permission =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { r
            ->
            if (r.values.any { it }) findLocation() else notice = 2
        }

    fun valid() = runCatching { snapshot.validate(nowSeconds()) }.isSuccess.also { invalid = !it }

    Column(Modifier.fillMaxSize()) {
        Column(
            Modifier.weight(1f)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 20.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                heading(
                    if (existing != null) t("Update request", "تحديث الطلب")
                    else typeName(type.ordinal)
                )
                note(
                    if (type == Incident.SOS)
                        t(
                            "Update the emergency details for responders.",
                            "حدّث تفاصيل الاستغاثة للمستجيبين.",
                        )
                    else
                        t(
                            "Describe your situation and select the supplies or humanitarian assistance you need.",
                            "صف وضعك واختر اللوازم أو المساعدة الإنسانية التي تحتاجها.",
                        )
                )
            }

            SectionDivider()

            // Section 1: Situation & urgency
            MinimalSection(verticalSpacing = 12.dp) {
                section(t("1. Situation & urgency", "1. الحالة ودرجة الخطورة"))
                Choices(t("Condition", "الحالة"), conditions(), { it == condition }, { condition = it })
                Choices(t("Severity", "درجة الخطورة"), severities(), { it == severity }, { severity = it })
                OutlinedTextField(
                    count,
                    { count = it },
                    Modifier.fillMaxWidth(),
                    label = { Text(t("People affected", "عدد المتضررين")) },
                    singleLine = true,
                    shape = fieldShape,
                    colors = paletteTextFieldColors(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    isError = invalid && snapshot.people !in 1..999,
                )
            }

            SectionDivider()

            // Section 2: Assistance needed
            MinimalSection(verticalSpacing = 12.dp) {
                section(t("2. Assistance needed", "2. المساعدة المطلوبة"))
                Choices(
                    t("What is needed?", "ما المطلوب؟"),
                    needs(),
                    { mask and (1 shl it) != 0 },
                    { mask = mask xor (1 shl it) },
                )
                OutlinedTextField(
                    description,
                    { description = it },
                    Modifier.fillMaxWidth(),
                    label = { Text(t("Short description (optional)", "وصف موجز (اختياري)")) },
                    shape = fieldShape,
                    colors = paletteTextFieldColors(),
                    supportingText = {
                        Text(
                            t(
                                "${description.toByteArray().size}/240 bytes",
                                "${description.toByteArray().size}/240 بايت",
                            )
                        )
                    },
                    isError = description.toByteArray().size > 240,
                )
            }

            SectionDivider()

            // Section 3: Location
            MinimalSection(verticalSpacing = 12.dp) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Glyph("pin", TealAccent, 18)
                    section(t("3. Location (optional)", "3. الموقع (اختياري)"))
                }
                if (fix != null) {
                    val loc = fix!!
                    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        note(
                            (if (cached) t("Last known fix", "آخر موقع معروف")
                            else t("GPS / device fix", "موقع الجهاز")) + " · " + stamp(loc.time)
                        )
                        Text(
                            "${loc.lat / 1e6}, ${loc.lon / 1e6}  ± ${loc.accuracy} m",
                            color = DeepTeal,
                            fontWeight = FontWeight.SemiBold,
                            fontSize = 14.sp,
                        )
                        TextButton(
                            onClick = { fix = null },
                            contentPadding = PaddingValues(horizontal = 0.dp, vertical = 0.dp),
                        ) {
                            Text(t("Remove coordinates", "حذف الإحداثيات"), color = BurntOrange)
                        }
                    }
                }
                OutlinedButton(
                    onClick = {
                        if (
                            context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) ==
                                PackageManager.PERMISSION_GRANTED
                        )
                            findLocation()
                        else
                            permission.launch(
                                arrayOf(
                                    Manifest.permission.ACCESS_FINE_LOCATION,
                                    Manifest.permission.ACCESS_COARSE_LOCATION,
                                )
                            )
                    },
                    enabled = !locating,
                    shape = buttonShape,
                    border = BorderStroke(1.dp, ControlOutline),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = DeepTeal),
                ) {
                    Glyph("pin", TealAccent, 17)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        if (locating) t("Finding location…", "جارٍ تحديد الموقع…")
                        else t("Use phone location", "استخدام موقع الهاتف"),
                        fontWeight = FontWeight.SemiBold,
                    )
                }
                OutlinedTextField(
                    landmark,
                    { landmark = it },
                    Modifier.fillMaxWidth(),
                    label = { Text(t("Nearby landmark (optional)", "معلم قريب (اختياري)")) },
                    shape = fieldShape,
                    colors = paletteTextFieldColors(),
                    isError = landmark.toByteArray().size > 160,
                )
                if (notice == 1 || notice == 2)
                    note(
                        t(
                            "Location unavailable. Enter a landmark or continue without a location.",
                            "تعذر تحديد الموقع. أدخل معلماً قريباً أو تابع دون موقع.",
                        )
                    )
            }

            if (invalid)
                Text(
                    t(
                        "Enter 1–999 people, select at least one need, and keep text within 240 bytes (landmark 160).",
                        "أدخل عدداً من 1 إلى 999 واختر حاجة واحدة على الأقل. الحد 240 بايت للوصف و160 للمعلم.",
                    ),
                    color = BurntOrange,
                    fontWeight = FontWeight.Medium,
                )
            if (notice == 3)
                Text(
                    t(
                        "Could not save. Your request is still open here.",
                        "تعذر الحفظ. طلبك ما زال مفتوحاً هنا.",
                    ),
                    color = BurntOrange,
                    fontWeight = FontWeight.Medium,
                )
            if (notice == 5)
                Text(
                    t(
                        "Cannot open the saved draft. Check the phone clock and storage, then reopen this screen.",
                        "تعذّر فتح المسودة. تحقّق من ساعة الهاتف ومساحة التخزين ثم أعد فتح الشاشة.",
                    ),
                    color = BurntOrange,
                    fontWeight = FontWeight.Medium,
                )
            if (notice == 4)
                Panel(containerColor = PaleGreen.copy(alpha = 0.75f)) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Glyph("check", DeepTeal, 16)
                        Text(
                            t("Encrypted draft saved on this phone.", "حُفظت المسودة مشفّرة على هذا الهاتف."),
                            color = DeepTeal,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            if (!repo.canEncrypt())
                note(
                    t(
                        "Recipient directory unavailable or expired. Save a draft and ask the organizer for an updated build.",
                        "دليل المستلمين غير متاح أو منتهي الصلاحية. احفظ مسودة واطلب نسخة محدثة.",
                    )
                )
        }

        // Sticky accessible bottom submission bar
        SectionDivider()
        Column(
            Modifier.fillMaxWidth()
                .background(CardBg)
                .padding(horizontal = 20.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            WideButton(
                if (existing != null) t("Review update", "مراجعة التحديث")
                else t("Review request", "مراجعة الطلب"),
                { if (valid()) confirm = true },
                loaded && !busy && repo.canEncrypt(),
                type == Incident.SOS,
            )
            OutlinedButton(
                onClick = {
                    if (valid())
                        scope.launch {
                            notice =
                                if (
                                    runCatching {
                                            withContext(Dispatchers.IO) {
                                                repo.saveDraft(type, existing?.id, snapshot)
                                            }
                                        }
                                        .isSuccess
                                )
                                    4
                                else 3
                        }
                },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                enabled = loaded && !busy,
                shape = buttonShape,
                border = BorderStroke(1.dp, ControlOutline),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = DeepTeal),
            ) {
                Text(t("Save draft", "حفظ مسودة"), fontWeight = FontWeight.SemiBold)
            }
        }
    }

    if (confirm)
        AlertDialog(
            onDismissRequest = { if (!busy) confirm = false },
            containerColor = CardBg,
            shape = RoundedCornerShape(20.dp),
            title = {
                Text(
                    t("Confirm request", "تأكيد الطلب"),
                    color = DeepTeal,
                    fontWeight = FontWeight.Bold,
                )
            },
            text = {
                Text(
                    typeName(type.ordinal) +
                        " · " +
                        severities()[severity] +
                        " · " +
                        (if (count == "1") t("1 person", "شخص واحد") else t("$count people", "$count أشخاص")) +
                        "\n\n" +
                        t(
                            "Save on this phone for encrypted forwarding to responders.",
                            "احفظ الطلب على هذا الهاتف لترحيله مشفّراً إلى المستجيبين.",
                        ),
                    color = Muted,
                )
            },
            confirmButton = {
                TextButton(
                    {
                        if (!busy && SystemClock.elapsedRealtime() - last >= 2000) {
                            busy = true
                            last = SystemClock.elapsedRealtime()
                            scope.launch {
                                val result = runCatching {
                                    withContext(Dispatchers.IO) {
                                        repo.submit(
                                            type,
                                            snapshot,
                                            existing?.id,
                                            existing?.revision,
                                            linked = linked?.unhex(),
                                            operation = operation,
                                        )
                                    }
                                }
                                busy = false
                                confirm = false
                                result.onSuccess(saved).onFailure { notice = 3 }
                            }
                        }
                    },
                    enabled = !busy,
                ) {
                    Text(
                        t("Confirm and save", "تأكيد وحفظ"),
                        color = DeepTeal,
                        fontWeight = FontWeight.Bold,
                    )
                }
            },
            dismissButton = {
                TextButton({ confirm = false }, enabled = !busy) {
                    Text(t("Edit", "تعديل"), color = Muted, fontWeight = FontWeight.SemiBold)
                }
            },
        )
}

private enum class StepStatus {
    COMPLETED,
    PROVISIONAL,
    PENDING,
    UNAVAILABLE,
    CANCELLED,
}

private data class TimelineStep(
    val title: String,
    val detail: String,
    val timestamp: String?,
    val state: StepStatus,
)

/**
 * Visual tracking pathway strictly derived from persisted [IncidentRow], [ResponseRow]s, and
 * [Revision]s. Never presents a relay acknowledgement as destination confirmation.
 */
@Composable
fun RequestTimeline(
    row: IncidentRow,
    history: List<ResponseRow>,
    revisions: List<Revision>,
    now: Long,
) {
    val currentResponses = history.filter { it.target == row.event }
    val authorityReceived =
        currentResponses.firstOrNull { it.authority && it.action == Action.RECEIVED.ordinal }
    val responderReceived =
        currentResponses.firstOrNull { !it.authority && it.action == Action.RECEIVED.ordinal }
    val opAction =
        currentResponses
            .filter {
                it.action in
                    listOf(
                        Action.ACCEPTED.ordinal,
                        Action.IN_PROGRESS.ordinal,
                        Action.RESOLVED.ordinal,
                    )
            }
            .maxByOrNull { it.time }
    val cancelConfirmed =
        currentResponses.firstOrNull {
            it.authority && it.action == Action.CANCEL_CONFIRMED.ordinal
        }
    val cancelReassess = currentResponses.firstOrNull { it.action == Action.REASSESS.ordinal }
    val expired = now >= row.expires
    val canceled = row.kind == Kind.CANCEL.ordinal
    val createdTime = revisions.minByOrNull { it.revision }?.created ?: row.updated

    val steps = buildList {
        // 1. Created / Saved locally
        add(
            TimelineStep(
                title = t("Saved locally", "محفوظ على الهاتف"),
                detail =
                    if (row.revision > 1)
                        t(
                            "Encrypted and stored on this phone (Revision ${row.revision}).",
                            "مشفّر ومحفوظ على هذا الهاتف (المراجعة ${row.revision}).",
                        )
                    else
                        t(
                            "Created, encrypted and saved on this phone.",
                            "أُنشئ وشُفّر وحُفظ على هذا الهاتف.",
                        ),
                timestamp = stamp(createdTime),
                state = StepStatus.COMPLETED,
            )
        )

        // 2. Relayed
        add(
            when {
                row.reported ->
                    TimelineStep(
                        title = t("Relayed", "تم الترحيل عبر جهاز قريب"),
                        detail =
                            t(
                                "Another device stored an encrypted copy. This does not confirm rescue teams have received it.",
                                "حفظ جهاز قريب نسخة مشفّرة. هذا لا يؤكد وصول الطلب إلى فرق الإنقاذ.",
                            ),
                        timestamp = null,
                        state = StepStatus.COMPLETED,
                    )
                row.confirmed ->
                    TimelineStep(
                        title = t("Relayed", "تم الترحيل"),
                        detail =
                            t(
                                "Reached an authorized destination directly.",
                                "وصل مباشرةً إلى وجهة مخوّلة.",
                            ),
                        timestamp = null,
                        state = StepStatus.COMPLETED,
                    )
                expired ->
                    TimelineStep(
                        title = t("Relayed", "تم الترحيل"),
                        detail =
                            t(
                                "Expired before another device confirmed storing a copy.",
                                "انتهت الصلاحية قبل تأكيد حفظ نسخة لدى جهاز قريب.",
                            ),
                        timestamp = null,
                        state = StepStatus.UNAVAILABLE,
                    )
                else ->
                    TimelineStep(
                        title = t("Relayed", "تم الترحيل"),
                        detail =
                            t(
                                "Waiting for a nearby device to store and carry the encrypted request.",
                                "بانتظار جهاز قريب لحفظ الطلب المشفّر وحمله.",
                            ),
                        timestamp = null,
                        state = StepStatus.PENDING,
                    )
            }
        )

        // 3. Destination received
        add(
            when {
                authorityReceived != null ->
                    TimelineStep(
                        title = t("Destination received", "استلمت الوجهة الطلب"),
                        detail =
                            t(
                                "Signed receipt verified from the coordination gateway.",
                                "وصل إيصال استلام موقّع وموثّق من بوابة التنسيق.",
                            ),
                        timestamp = stamp(authorityReceived.time),
                        state = StepStatus.COMPLETED,
                    )
                responderReceived != null ->
                    TimelineStep(
                        title = t("Destination received", "استلمت الوجهة الطلب"),
                        detail =
                            t(
                                "Signed receipt from a field responder (provisional; awaiting gateway receipt).",
                                "إيصال موقّع من مستجيب ميداني (مؤقت؛ بانتظار إيصال بوابة التنسيق).",
                            ),
                        timestamp = stamp(responderReceived.time),
                        state = StepStatus.PROVISIONAL,
                    )
                expired ->
                    TimelineStep(
                        title = t("Destination received", "استلمت الوجهة الطلب"),
                        detail =
                            t(
                                "No verified destination receipt arrived before expiry.",
                                "لم يصل إيصال موثّق من الوجهة قبل انتهاء الصلاحية.",
                            ),
                        timestamp = null,
                        state = StepStatus.UNAVAILABLE,
                    )
                else ->
                    TimelineStep(
                        title = t("Destination received", "استلمت الوجهة الطلب"),
                        detail =
                            t(
                                "Waiting for a verified receipt from an authorized destination.",
                                "بانتظار إيصال موثّق من وجهة مخوّلة.",
                            ),
                        timestamp = null,
                        state = StepStatus.PENDING,
                    )
            }
        )

        // 4. Confirmed (verified operational action)
        add(
            when {
                opAction != null ->
                    TimelineStep(
                        title = t("Confirmed", "مؤكّد من الجهة المختصة"),
                        detail =
                            actionName(Action.entries[opAction.action]) +
                                " · " +
                                if (opAction.authority) t("Coordination gateway", "بوابة التنسيق")
                                else t("Field responder · provisional", "مستجيب ميداني · مؤقت"),
                        timestamp = stamp(opAction.time),
                        state =
                            if (opAction.authority) StepStatus.COMPLETED
                            else StepStatus.PROVISIONAL,
                    )
                expired ->
                    TimelineStep(
                        title = t("Confirmed", "مؤكّد من الجهة المختصة"),
                        detail =
                            t(
                                "No verified operational confirmation received before expiry.",
                                "لم يصل تأكيد ميداني موثّق قبل انتهاء الصلاحية.",
                            ),
                        timestamp = null,
                        state = StepStatus.UNAVAILABLE,
                    )
                else ->
                    TimelineStep(
                        title = t("Confirmed", "مؤكّد من الجهة المختصة"),
                        detail =
                            t(
                                "Waiting for a verified confirmation from an authorized responder or operator.",
                                "بانتظار تأكيد موثّق من مستجيب أو منسّق مخوّل.",
                            ),
                        timestamp = null,
                        state = StepStatus.PENDING,
                    )
            }
        )

        // 5. Cancelled (distinct branch whenever cancellation was requested)
        if (canceled) {
            add(
                when {
                    cancelConfirmed != null ->
                        TimelineStep(
                            title = t("Cancelled · Confirmed", "ملغى · تأكد الإلغاء"),
                            detail =
                                t(
                                    "Cancellation confirmed by the coordination gateway.",
                                    "أكّدت بوابة التنسيق إلغاء الطلب.",
                                ),
                            timestamp = stamp(cancelConfirmed.time),
                            state = StepStatus.CANCELLED,
                        )
                    cancelReassess != null ->
                        TimelineStep(
                            title = t("Cancelled · Reassessment required", "إلغاء · يلزم إعادة التقييم"),
                            detail =
                                t(
                                    "A responder flagged ongoing work for reassessment.",
                                    "أبلغ مستجيب عن تدخل قائم يلزم إعادة تقييمه.",
                                ),
                            timestamp = stamp(cancelReassess.time),
                            state = StepStatus.CANCELLED,
                        )
                    else ->
                        TimelineStep(
                            title = t("Cancellation requested", "طُلب الإلغاء"),
                            detail =
                                t(
                                    "Cancellation saved and queued for forwarding. Not yet confirmed by an authority.",
                                    "حُفظ طلب الإلغاء وجارٍ ترحيله. لم تؤكّده جهة مخوّلة بعد.",
                                ),
                            timestamp = stamp(row.updated),
                            state = StepStatus.CANCELLED,
                        )
                }
            )
        }
    }

    MinimalSection(verticalSpacing = 12.dp) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            section(t("Request progress", "مسار الطلب"))
            val (badgeText, badgeFg, badgeBg) =
                when {
                    canceled && cancelConfirmed != null ->
                        Triple(t("Cancelled", "ملغى"), BurntOrange, SoftBrick)
                    canceled ->
                        Triple(t("Cancel requested", "طلب إلغاء"), BurntOrange, SoftBrick)
                    opAction != null ->
                        Triple(actionName(Action.entries[opAction.action]), DeepTeal, PaleGreen)
                    row.confirmed ->
                        Triple(t("Destination confirmed", "تأكد الاستلام"), DeepTeal, PaleGreen)
                    row.reported ->
                        Triple(t("Relayed", "مُرحَّل"), BurntOrange, SoftAmber)
                    else ->
                        Triple(t("Saved on this phone", "محفوظ على الهاتف"), DeepTeal, SoftTeal)
                }
            StatusPill(badgeText, badgeFg, badgeBg)
        }

        Column(Modifier.fillMaxWidth()) {
            steps.forEachIndexed { index, step ->
                val isLast = index == steps.lastIndex
                val nodeColor =
                    when (step.state) {
                        StepStatus.COMPLETED -> DeepTeal
                        StepStatus.PROVISIONAL -> WarmOrange
                        StepStatus.CANCELLED -> BurntOrange
                        StepStatus.PENDING,
                        StepStatus.UNAVAILABLE -> SageGreen
                    }
                val stateLabel =
                    when (step.state) {
                        StepStatus.COMPLETED -> t("Completed", "مكتمل")
                        StepStatus.PROVISIONAL -> t("Provisional", "مؤقت")
                        StepStatus.PENDING -> t("Pending", "قيد الانتظار")
                        StepStatus.UNAVAILABLE -> t("Unavailable", "غير متاح")
                        StepStatus.CANCELLED -> t("Cancelled", "إلغاء")
                    }
                val labelColor =
                    when (step.state) {
                        StepStatus.COMPLETED -> DeepTeal
                        StepStatus.PROVISIONAL -> BurntOrange
                        StepStatus.CANCELLED -> BurntOrange
                        StepStatus.PENDING,
                        StepStatus.UNAVAILABLE -> Muted
                    }
                Row(
                    Modifier.fillMaxWidth().height(IntrinsicSize.Min),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Column(
                        Modifier.width(24.dp).fillMaxHeight(),
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Box(
                            Modifier.size(20.dp)
                                .clip(CircleShape)
                                .background(
                                    when (step.state) {
                                        StepStatus.COMPLETED -> DeepTeal
                                        StepStatus.PROVISIONAL -> SoftAmber
                                        StepStatus.CANCELLED -> BurntOrange
                                        StepStatus.PENDING -> LightMint
                                        StepStatus.UNAVAILABLE -> SoftNeutral
                                    }
                                )
                                .border(1.5.dp, nodeColor, CircleShape),
                            contentAlignment = Alignment.Center,
                        ) {
                            when (step.state) {
                                StepStatus.COMPLETED -> Glyph("check", Color.White, 11)
                                StepStatus.PROVISIONAL ->
                                    Box(Modifier.size(7.dp).clip(CircleShape).background(BurntOrange))
                                StepStatus.CANCELLED ->
                                    Box(Modifier.size(7.dp).clip(CircleShape).background(Color.White))
                                StepStatus.PENDING,
                                StepStatus.UNAVAILABLE -> Unit
                            }
                        }
                        if (!isLast) {
                            Box(
                                Modifier.width(1.5.dp)
                                    .weight(1f)
                                    .background(
                                        if (step.state == StepStatus.COMPLETED) TealAccent else Hairline
                                    )
                            )
                        }
                    }
                    Column(
                        Modifier.weight(1f).padding(bottom = if (isLast) 2.dp else 14.dp),
                        verticalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        Row(
                            Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                step.title,
                                color = if (step.state == StepStatus.CANCELLED) BurntOrange else DeepTeal,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 15.sp,
                            )
                            Text(
                                stateLabel,
                                color = labelColor,
                                fontSize = 12.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                        note(step.detail)
                        if (step.timestamp != null) {
                            Text(step.timestamp, color = MutedOlive, fontSize = 12.sp, fontWeight = FontWeight.Medium)
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun RequestDetail(
    repo: Repository,
    row: IncidentRow,
    now: Long,
    justSaved: Boolean = false,
    onEdit: () -> Unit,
    onRenew: () -> Unit,
    onDeleted: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    val history by remember(row.id) { repo.store.responses(row.id) }.collectAsState(emptyList())
    var body by remember(row.id, row.revision) { mutableStateOf<Snapshot?>(null) }
    var detailUnavailable by remember(row.event) { mutableStateOf(false) }
    LaunchedEffect(row.event) {
        try {
            body = withContext(Dispatchers.IO) { repo.snapshot(row) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            detailUnavailable = true
        }
    }
    val revisions by remember(row.id) { repo.store.revisions(row.id) }.collectAsState(emptyList())
    var showRevisions by rememberSaveable { mutableStateOf(false) }
    var erase by remember { mutableStateOf(false) }
    val responses = history.filter { it.target == row.event }
    var confirm by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var outcome by rememberSaveable { mutableStateOf("") }
    val canceled = row.kind == Kind.CANCEL.ordinal
    val isSos = row.type == Incident.SOS.ordinal

    if (justSaved) {
        Panel(containerColor = PaleGreen.copy(alpha = 0.8f)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Glyph("check", DeepTeal, 18)
                Text(
                    t(
                        "Saved on this phone. Your encrypted request is ready for offline relay.",
                        "حُفظ الطلب على هذا الهاتف وهو جاهز للترحيل المشفّر دون إنترنت.",
                    ),
                    color = DeepTeal,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }

    // Minimal Request Header
    Row(
        Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Glyph(if (isSos) "sos" else "aid", if (isSos) SosRed else TealAccent, 26)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            heading(typeName(row.type))
            note(
                t("Request", "طلب") +
                    " #" +
                    row.id.takeLast(8).uppercase() +
                    " · " +
                    t("Revision", "المراجعة") +
                    " " +
                    row.revision +
                    " · " +
                    stamp(row.updated)
            )
        }
    }

    if (row.own && !row.confirmed && now < row.expires) {
        SectionDivider()
        RelayControls(repo)
    }

    SectionDivider()
    RequestTimeline(row, history, revisions, now)

    if (row.own && responses.any { it.authority })
        Panel(containerColor = PaleGreen.copy(alpha = 0.65f)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Glyph("check", DeepTeal, 18)
                Text(
                    androidx.compose.ui.res.stringResource(R.string.platform_received),
                    color = DeepTeal,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    if (row.own && row.reported && !row.confirmed && now < row.expires) {
        Panel(containerColor = SoftTeal) {
            Text(
                t(
                    "Waiting for the destination’s signed receipt. Keep relay on. A nearby phone can bring the receipt back even while you are offline.",
                    "بانتظار إيصال موقّع من الوجهة. أبقِ الترحيل مفعّلًا ليعيد هاتف قريب الإيصال إليك حتى دون إنترنت.",
                ),
                color = DeepTeal,
                fontSize = 13.sp,
                lineHeight = 19.sp,
            )
        }
    }

    if (now >= row.expires) {
        Panel(containerColor = SoftBrick) {
            Text(
                t(
                    "Transmission expired. The incident may still need attention.",
                    "انتهت مدة الإرسال. قد يظل التدخل ضرورياً.",
                ),
                color = BurntOrange,
                fontWeight = FontWeight.SemiBold,
            )
        }
    } else if (row.own && !row.confirmed && now - row.updated >= 300) {
        Panel(containerColor = SoftAmber) {
            note(
                t(
                    "No confirmed delivery after ${(now - row.updated) / 60} min. Use other safe ways to reach help if available.",
                    "لم يتأكد الاستلام بعد ${(now - row.updated) / 60} دقيقة. استخدم وسيلة آمنة أخرى إن توفرت.",
                )
            )
        }
    }

    if (detailUnavailable)
        note(
            t(
                "The saved details could not be opened on this phone.",
                "تعذّر فتح التفاصيل المحفوظة على هذا الهاتف.",
            )
        )
    if (row.updated > now + 300)
        note(
            t(
                "The request time is ahead of the phone clock. Check date and time.",
                "وقت الطلب يسبق ساعة الهاتف. تحقّق من التاريخ والوقت.",
            )
        )

    body?.let { s ->
        SectionDivider()
        MinimalSection(verticalSpacing = 10.dp) {
            section(t("Request details", "تفاصيل الطلب"))
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                StatusPill(
                    severities()[s.severity.ordinal],
                    if (s.severity == Severity.CRITICAL) SosRed
                    else if (s.severity == Severity.HIGH) BurntOrange
                    else DeepTeal,
                    if (s.severity == Severity.CRITICAL) SoftSosRed
                    else if (s.severity == Severity.HIGH) SoftBrick
                    else PaleGreen,
                )
                StatusPill(conditions()[s.condition], DeepTeal, SoftTeal)
                StatusPill(t("${s.people} affected", "${s.people} متضررين"), DeepTeal, SoftNeutral)
            }
            val selectedNeeds = needs().filterIndexed { i, _ -> s.needs and (1 shl i) != 0 }
            if (selectedNeeds.isNotEmpty()) {
                Text(
                    selectedNeeds.joinToString(" · "),
                    color = DeepTeal,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp,
                )
            }
            if (s.description.isNotBlank()) Text(s.description, color = DeepTeal, fontSize = 15.sp)
            if (s.landmark.isNotBlank()) note(s.landmark)
            if (s.fix == null) note(t("No coordinates shared", "لم تُشارك إحداثيات"))
            else
                s.fix.let { f ->
                    if (f != null)
                        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            note(t("Location fix", "الموقع المسجّل") + " · " + stamp(f.time))
                            Text(
                                "${f.lat / 1e6}, ${f.lon / 1e6}  ± ${f.accuracy} m",
                                color = DeepTeal,
                                fontWeight = FontWeight.SemiBold,
                                fontSize = 14.sp,
                            )
                        }
                }
        }
    }

    SectionDivider()
    MinimalSection(verticalSpacing = 10.dp) {
        section(t("Verified updates", "التحديثات الموثّقة"))
        if (history.isEmpty())
            note(t("Waiting for a signed destination update.", "بانتظار تحديث موقّع من الوجهة."))
        if (
            responses
                .filter { !it.authority && it.action >= Action.ACCEPTED.ordinal }
                .distinctBy { it.signer }
                .size > 1
        )
            note(
                t(
                    "Multiple teams reported action. Coordination review is pending.",
                    "أبلغت عدة فرق عن تدخل. بانتظار مراجعة التنسيق.",
                )
            )
        history
            .sortedWith(
                compareByDescending<ResponseRow> { it.target == row.event }
                    .thenByDescending { it.authority }
                    .thenBy { it.signer }
                    .thenByDescending { it.sequence }
            )
            .forEach {
                Panel {
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            actionName(Action.entries[it.action]),
                            modifier = Modifier.weight(1f).padding(end = 8.dp),
                            color = DeepTeal,
                            fontWeight = FontWeight.Bold,
                            fontSize = 15.sp,
                        )
                        StatusPill(
                            if (it.authority) t("Coordination gateway", "بوابة التنسيق")
                            else t("Field responder · provisional", "مستجيب ميداني · مؤقت"),
                            if (it.authority) DeepTeal else BurntOrange,
                            if (it.authority) PaleGreen else SoftAmber,
                        )
                    }
                    note(stamp(it.time))
                    if (it.target != row.event) note(t("Earlier revision", "مراجعة سابقة"))
                    it.detail?.let { encrypted ->
                        val text =
                            remember(it.id) {
                                repo.vault.open("response/" + it.id, encrypted).toString(Charsets.UTF_8)
                            }
                        if (text.isNotBlank())
                            Text(
                                if (it.authority) platformDetail(text) else text,
                                color = DeepTeal,
                                fontSize = 14.sp,
                            )
                    }
                }
            }
    }

    if (row.own && !canceled) {
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (now < row.expires) WideButton(t("Update request", "تحديث الطلب"), onEdit)
            else WideButton(t("Create a linked request", "إنشاء طلب مرتبط"), onRenew)
            OutlinedButton(
                onClick = { confirm = true },
                modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                enabled = !busy,
                shape = buttonShape,
                border = BorderStroke(1.dp, BurntOrange.copy(alpha = 0.55f)),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = BurntOrange),
            ) {
                Text(t("Request cancellation", "طلب الإلغاء"), fontWeight = FontWeight.SemiBold)
            }
        }
    }
    if (!row.own && now < row.expires) {
        val signer by
            produceState<String?>(null, row.id) { value = repo.responder()?.signer?.hex() }
        val latest = responses.filter { it.signer == signer }.maxByOrNull { it.sequence }
        val action =
            if (canceled && latest?.action == 0) Action.REASSESS
            else if (!canceled)
                when (latest?.action) {
                    0 -> Action.ACCEPTED
                    1 -> Action.IN_PROGRESS
                    2 -> Action.RESOLVED
                    else -> null
                }
            else null
        if (action != null) {
            if (action == Action.RESOLVED)
                OutlinedTextField(
                    outcome,
                    { outcome = it },
                    Modifier.fillMaxWidth(),
                    label = { Text(t("Intervention outcome", "نتيجة التدخل")) },
                    shape = fieldShape,
                    colors = paletteTextFieldColors(),
                )
            val title =
                when (action) {
                    Action.REASSESS -> t("Flag for reassessment", "طلب إعادة التقييم")
                    Action.ACCEPTED -> t("Accept request", "قبول الطلب")
                    Action.IN_PROGRESS -> t("Start intervention", "بدء التدخل")
                    else -> t("Record outcome", "تسجيل النتيجة")
                }
            WideButton(
                title,
                {
                    busy = true
                    scope.launch {
                        failed =
                            runCatching {
                                    withContext(Dispatchers.IO) {
                                        repo.act(row.id, row.revision, action, outcome)
                                    }
                                }
                                .isFailure
                        busy = false
                    }
                },
                !busy &&
                    (action != Action.RESOLVED ||
                        outcome.isNotBlank() && outcome.toByteArray().size <= 240),
            )
        }
    }
    if (row.own) {
        OutlinedButton(
            onClick = { showRevisions = !showRevisions },
            modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
            shape = buttonShape,
            border = BorderStroke(1.dp, ControlOutline),
            colors = ButtonDefaults.outlinedButtonColors(contentColor = DeepTeal),
        ) {
            Text(t("Revision history", "سجل المراجعات"), fontWeight = FontWeight.SemiBold)
        }
        if (showRevisions)
            MinimalSection(verticalSpacing = 6.dp) {
                revisions.forEach { r ->
                    note(
                        "#${r.revision} · " +
                            when (r.kind) {
                                Kind.CREATE.ordinal -> t("Created", "أُنشئ")
                                Kind.UPDATE.ordinal -> t("Updated", "حُدّث")
                                else -> t("Cancellation requested", "طُلب الإلغاء")
                            } +
                            " · " +
                            stamp(r.created)
                    )
                }
            }
        if (now >= row.expires)
            TextButton({ erase = true }) {
                Text(
                    t("Delete local history", "حذف السجل المحلي"),
                    color = BurntOrange,
                    fontWeight = FontWeight.SemiBold,
                )
            }
    }
    if (erase)
        AlertDialog(
            onDismissRequest = { erase = false },
            containerColor = CardBg,
            shape = RoundedCornerShape(20.dp),
            title = {
                Text(
                    t("Delete local history?", "حذف السجل المحلي؟"),
                    color = DeepTeal,
                    fontWeight = FontWeight.Bold,
                )
            },
            text = {
                Text(
                    t(
                        "This erases this phone’s copy and ownership keys permanently. Other recipients may still have copies.",
                        "تُحذف نسخة الهاتف ومفاتيح الملكية نهائياً. قد تبقى لدى المستلمين نسخ أخرى.",
                    ),
                    color = Muted,
                )
            },
            confirmButton = {
                TextButton({
                    erase = false
                    scope.launch {
                        runCatching { repo.deleteOwnHistory(row.id) }
                            .onSuccess { onDeleted() }
                            .onFailure { failed = true }
                    }
                }) {
                    Text(t("Delete", "حذف"), color = BurntOrange, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton({ erase = false }) {
                    Text(t("Keep", "احتفاظ"), color = DeepTeal, fontWeight = FontWeight.SemiBold)
                }
            },
        )
    if (failed)
        Text(
            t(
                "Could not save this action. Review the current revision and try again.",
                "تعذّر حفظ الإجراء. راجع النسخة الحالية وأعد المحاولة.",
            ),
            color = BurntOrange,
            fontWeight = FontWeight.Medium,
        )
    if (confirm)
        AlertDialog(
            onDismissRequest = { confirm = false },
            containerColor = CardBg,
            shape = RoundedCornerShape(20.dp),
            title = {
                Text(
                    t("Request cancellation?", "هل تطلب الإلغاء؟"),
                    color = DeepTeal,
                    fontWeight = FontWeight.Bold,
                )
            },
            text = {
                Text(
                    t(
                        "Responders must reassess any work already underway. Cancellation cannot recall a message already read.",
                        "على المستجيبين إعادة تقييم أي تدخل قائم. لا يمكن سحب رسالة قُرئت بالفعل.",
                    ),
                    color = Muted,
                )
            },
            confirmButton = {
                TextButton({
                    if (!busy) {
                        busy = true
                        confirm = false
                        scope.launch {
                            failed =
                                runCatching {
                                        withContext(Dispatchers.IO) {
                                            repo.submit(
                                                Incident.entries[row.type],
                                                requireNotNull(body),
                                                row.id,
                                                row.revision,
                                                true,
                                            )
                                        }
                                    }
                                    .isFailure
                            busy = false
                        }
                    }
                }) {
                    Text(
                        t("Request cancellation", "طلب الإلغاء"),
                        color = BurntOrange,
                        fontWeight = FontWeight.Bold,
                    )
                }
            },
            dismissButton = {
                TextButton({ confirm = false }) {
                    Text(t("Keep request", "الاحتفاظ بالطلب"), color = DeepTeal, fontWeight = FontWeight.SemiBold)
                }
            },
        )
}


@Composable
private fun platformDetail(value: String): String = when (value) {
    "CR_STATE/RECEIVED" -> t("Platform received the request", "استلمت المنصة الطلب")
    "CR_STATE/TRIAGED" -> t("Request reviewed", "تمت مراجعة الطلب")
    "CR_STATE/ASSIGNED" -> t("Team assigned", "تم تعيين فريق")
    "CR_STATE/ACCEPTED" -> t("Assignment accepted", "تم قبول المهمة")
    "CR_STATE/IN_PROGRESS" -> t("Response underway", "التدخل جارٍ")
    "CR_STATE/RESOLVED" -> t("Case marked resolved", "أُغلقت الحالة بعد التدخل")
    "CR_STATE/CANCELLED" -> t("Cancellation confirmed", "تأكد الإلغاء")
    else -> value
}
