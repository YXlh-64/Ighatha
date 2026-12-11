package dz.connectedrelief.app

import android.Manifest
import android.content.pm.PackageManager
import android.os.SystemClock
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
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

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Choices(
    label: String,
    values: List<String>,
    selected: (Int) -> Boolean,
    choose: (Int) -> Unit,
) {
    Column {
        section(label)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            values.forEachIndexed { i, name ->
                FilterChip(selected(i), { choose(i) }, label = { Text(name) })
            }
        }
    }
}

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
    val fixSaver = remember {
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
    }
    var fix by rememberSaveable(stateSaver = fixSaver) { mutableStateOf<Fix?>(null) }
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
    heading(if (existing != null) t("Update request", "تحديث الطلب") else typeName(type.ordinal))
    note(
        if (type == Incident.SOS)
            t(
                "Tell responders what you need. Location is optional.",
                "أخبر المستجيبين بحاجتك. تحديد الموقع اختياري.",
            )
        else
            t(
                "Choose the supplies or assistance you need.",
                "اختر اللوازم أو المساعدة التي تحتاجها.",
            )
    )
    Choices(t("Condition", "الحالة"), conditions(), { it == condition }, { condition = it })
    Choices(t("Severity", "درجة الخطورة"), severities(), { it == severity }, { severity = it })
    Choices(
        t("What is needed?", "ما المطلوب؟"),
        needs(),
        { mask and (1 shl it) != 0 },
        { mask = mask xor (1 shl it) },
    )
    OutlinedTextField(
        count,
        { count = it },
        Modifier.fillMaxWidth(),
        label = { Text(t("People affected", "عدد المتضررين")) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        isError = invalid && snapshot.people !in 1..999,
    )
    OutlinedTextField(
        description,
        { description = it },
        Modifier.fillMaxWidth(),
        label = { Text(t("Short description (optional)", "وصف موجز (اختياري)")) },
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
    Panel {
        section(t("Location", "الموقع"))
        if (fix != null) {
            val loc = fix!!
            note(
                (if (cached) t("Last known fix", "آخر موقع معروف")
                else t("GPS / device fix", "موقع الجهاز")) + " · " + stamp(loc.time)
            )
            note("${loc.lat/1e6}, ${loc.lon/1e6}  ± ${loc.accuracy} m")
            TextButton({ fix = null }) { Text(t("Remove coordinates", "حذف الإحداثيات")) }
        }
        OutlinedButton(
            {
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
        ) {
            Glyph("pin", Pine, 18)
            Spacer(Modifier.width(6.dp))
            Text(
                if (locating) t("Finding location…", "جارٍ تحديد الموقع…")
                else t("Use phone location", "استخدام موقع الهاتف")
            )
        }
        OutlinedTextField(
            landmark,
            { landmark = it },
            Modifier.fillMaxWidth(),
            label = { Text(t("Nearby landmark (optional)", "معلم قريب (اختياري)")) },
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
                "Enter 1–999 people, select a need and keep text within 240 bytes (landmark 160).",
                "أدخل عدداً من 1 إلى 999 واختر حاجة. الحد 240 بايت للوصف و160 للمعلم.",
            ),
            color = Brick,
        )
    if (notice == 3)
        Text(
            t(
                "Could not save. Your request is still open here.",
                "تعذر الحفظ. طلبك ما زال مفتوحاً هنا.",
            ),
            color = Brick,
        )
    if (notice == 5)
        Text(
            t(
                "Cannot open the saved draft. Check the phone clock and storage, then reopen this screen.",
                "تعذّر فتح المسودة. تحقّق من ساعة الهاتف ومساحة التخزين ثم أعد فتح الشاشة.",
            ),
            color = Brick,
        )
    if (notice == 4)
        note(t("Encrypted draft saved on this phone.", "حُفظت المسودة مشفّرة على هذا الهاتف."))
    if (!repo.canEncrypt())
        note(
            t(
                "Recipient directory unavailable or expired. Save a draft and ask the organizer for an updated build.",
                "دليل المستلمين غير متاح أو منتهي الصلاحية. احفظ مسودة واطلب نسخة محدثة.",
            )
        )
    fun valid() = runCatching { snapshot.validate(nowSeconds()) }.isSuccess.also { invalid = !it }
    WideButton(
        if (existing != null) t("Review update", "مراجعة التحديث")
        else t("Review request", "مراجعة الطلب"),
        { if (valid()) confirm = true },
        loaded && !busy && repo.canEncrypt(),
        type == Incident.SOS,
    )
    OutlinedButton(
        {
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
        Modifier.fillMaxWidth(),
        enabled = loaded && !busy,
    ) {
        Text(t("Save draft", "حفظ مسودة"))
    }
    if (confirm)
        AlertDialog(
            onDismissRequest = { if (!busy) confirm = false },
            title = { Text(t("Confirm request", "تأكيد الطلب")) },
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
                        )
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
                    Text(t("Confirm and save", "تأكيد وحفظ"))
                }
            },
            dismissButton = {
                TextButton({ confirm = false }, enabled = !busy) { Text(t("Edit", "تعديل")) }
            },
        )
}

@Composable
fun RequestDetail(
    repo: Repository,
    row: IncidentRow,
    now: Long,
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
    heading(typeName(row.type))
    note(
        t("Request", "طلب") +
            " #" +
            row.id.takeLast(8).uppercase() +
            " · " +
            t("Revision", "المراجعة") +
            " " +
            row.revision
    )
    Panel {
        section(status(row))
        note(stamp(row.updated))
        if (row.own && responses.any { it.authority })
            note(androidx.compose.ui.res.stringResource(R.string.platform_received))
        if (row.own && row.reported && !row.confirmed && now < row.expires)
            note(t(
                "Waiting for the destination’s signed receipt. Keep relay on. A nearby phone can bring the receipt back even while you are offline.",
                "بانتظار إيصال موقّع من الوجهة. أبقِ الترحيل مفعّلًا ليعيد هاتف قريب الإيصال إليك حتى دون إنترنت.",
            ))
        if (canceled)
            Text(
                when {
                    responses.any {
                        it.authority && it.action == Action.CANCEL_CONFIRMED.ordinal
                    } -> actionName(Action.CANCEL_CONFIRMED)
                    responses.any { it.action == Action.REASSESS.ordinal } ->
                        actionName(Action.REASSESS)
                    else -> t("Cancellation requested", "طُلب الإلغاء")
                },
                color = Brick,
            )
        if (now >= row.expires)
            Text(
                t(
                    "Transmission expired. The incident may still need attention.",
                    "انتهت مدة الإرسال. قد يظل التدخل ضرورياً.",
                ),
                color = Brick,
            )
        else if (row.own && !row.confirmed && now - row.updated >= 300)
            note(
                t(
                    "No confirmed delivery after ${(now-row.updated)/60} min. Use other safe ways to reach help if available.",
                    "لم يتأكد الاستلام بعد ${(now-row.updated)/60} دقيقة. استخدم وسيلة آمنة أخرى إن توفرت.",
                )
            )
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
        Panel {
            section(t("Request details", "تفاصيل الطلب"))
            note(
                severities()[s.severity.ordinal] +
                    " · " +
                    conditions()[s.condition] +
                    " · " +
                    t("${s.people} affected", "${s.people} متضررين")
            )
            Text(needs().filterIndexed { i, _ -> s.needs and (1 shl i) != 0 }.joinToString(" · "))
            if (s.description.isNotBlank()) Text(s.description)
            if (s.landmark.isNotBlank()) note(s.landmark)
            if (s.fix == null) note(t("No coordinates shared", "لم تُشارك إحداثيات"))
            else
                s.fix.let { f ->
                    if (f != null)
                        note(
                            t("Location fix", "الموقع المسجّل") +
                                " · " +
                                stamp(f.time) +
                                "\n${f.lat/1e6}, ${f.lon/1e6}  ± ${f.accuracy} m"
                        )
                }
        }
    }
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
                Text(
                    actionName(Action.entries[it.action]),
                    fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold,
                )
                note(
                    (if (it.authority) t("Coordination gateway", "بوابة التنسيق")
                    else t("Field responder · provisional", "مستجيب ميداني · مؤقت")) +
                        " · " +
                        stamp(it.time)
                )
                if (it.target != row.event) note(t("Earlier revision", "مراجعة سابقة"))
                it.detail?.let { encrypted ->
                    val text =
                        remember(it.id) {
                            repo.vault.open("response/" + it.id, encrypted).toString(Charsets.UTF_8)
                        }
                    if (text.isNotBlank()) Text(if (it.authority) platformDetail(text) else text)
                }
            }
        }
    if (row.own && !canceled) {
        if (now < row.expires) WideButton(t("Update request", "تحديث الطلب"), onEdit)
        else WideButton(t("Create a linked request", "إنشاء طلب مرتبط"), onRenew)
        TextButton({ confirm = true }, enabled = !busy) {
            Text(t("Request cancellation", "طلب الإلغاء"), color = Brick)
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
        OutlinedButton({ showRevisions = !showRevisions }, Modifier.fillMaxWidth()) {
            Text(t("Revision history", "سجل المراجعات"))
        }
        if (showRevisions)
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
        if (now >= row.expires)
            TextButton({ erase = true }) {
                Text(t("Delete local history", "حذف السجل المحلي"), color = Brick)
            }
    }
    if (erase)
        AlertDialog(
            onDismissRequest = { erase = false },
            title = { Text(t("Delete local history?", "حذف السجل المحلي؟")) },
            text = {
                Text(
                    t(
                        "This erases this phone’s copy and ownership keys permanently. Other recipients may still have copies.",
                        "تُحذف نسخة الهاتف ومفاتيح الملكية نهائياً. قد تبقى لدى المستلمين نسخ أخرى.",
                    )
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
                    Text(t("Delete", "حذف"))
                }
            },
            dismissButton = { TextButton({ erase = false }) { Text(t("Keep", "احتفاظ")) } },
        )
    if (failed)
        Text(
            t(
                "Could not save this action. Review the current revision and try again.",
                "تعذّر حفظ الإجراء. راجع النسخة الحالية وأعد المحاولة.",
            ),
            color = Brick,
        )
    if (confirm)
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text(t("Request cancellation?", "هل تطلب الإلغاء؟")) },
            text = {
                Text(
                    t(
                        "Responders must reassess any work already underway. Cancellation cannot recall a message already read.",
                        "على المستجيبين إعادة تقييم أي تدخل قائم. لا يمكن سحب رسالة قُرئت بالفعل.",
                    )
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
                    Text(t("Request cancellation", "طلب الإلغاء"))
                }
            },
            dismissButton = {
                TextButton({ confirm = false }) { Text(t("Keep request", "الاحتفاظ بالطلب")) }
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
