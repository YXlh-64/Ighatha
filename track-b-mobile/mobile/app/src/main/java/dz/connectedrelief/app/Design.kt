package dz.connectedrelief.app

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.*
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.*
import dz.connectedrelief.protocol.*

val Amber = Warning
val SoftPine = Mint
val SoftBrick = Color(0xfffbeae8)
val SoftAmber = Color(0xfffdf3df)
val SoftNeutral = Color(0xffedf1ee)
val LocalArabic = compositionLocalOf { false }

@Composable fun t(en: String, ar: String) = if (LocalArabic.current) ar else en

private val arabicDisplay = FontFamily(Font(R.font.markazi_arabic_700, FontWeight.Bold))
private val latinDisplay = FontFamily(Font(R.font.markazi_latin_700, FontWeight.Bold))

@Composable
private fun displayFamily() = if (LocalArabic.current) arabicDisplay else latinDisplay

@Composable
fun heading(text: String) =
    Text(text, color = Pine, fontFamily = displayFamily(), fontSize = TypeTitle, lineHeight = 35.sp, fontWeight = FontWeight.Bold)

@Composable
fun section(text: String) =
    Text(text, color = Pine, fontFamily = displayFamily(), fontSize = TypeSection, lineHeight = 30.sp, fontWeight = FontWeight.Bold)

@Composable fun note(text: String) = Text(text, color = Muted, fontSize = TypeCaption, lineHeight = 21.sp)

val shape = RoundedCornerShape(CornerRadius)

private val glyphs =
    mapOf(
        "home" to "M3 10 L12 3 L21 10 M5 9 V21 H10 V15 H14 V21 H19 V9",
        "list" to
            "M6 3 H18 Q20 3 20 5 V20 Q20 22 18 22 H6 Q4 22 4 20 V5 Q4 3 6 3 Z M8 8 H16 M8 12 H16 M8 16 H13",
        "mesh" to
            "M5 17 L12 6 L19 17 Z M2 17 A3 3 0 1 0 8 17 A3 3 0 1 0 2 17 M9 5 A3 3 0 1 0 15 5 A3 3 0 1 0 9 5 M16 17 A3 3 0 1 0 22 17 A3 3 0 1 0 16 17",
        "settings" to
            "M3 6 H12 M16 6 H21 M3 12 H6 M10 12 H21 M3 18 H14 M18 18 H21 M12 3 V9 M6 9 V15 M14 15 V21",
        "aid" to "M3 8 L12 3 L21 8 V17 L12 22 L3 17 Z M3 8 L12 13 L21 8 M12 13 V22 M7 6 L16 11",
        "sos" to "M5 17 V13 A7 7 0 0 1 19 13 V17 M3 18 H21 V21 H3 Z M12 1 V3 M2 5 L4 7 M22 5 L20 7",
        "arrow" to "M5 12 H19 M13 6 L19 12 L13 18",
        "back" to "M19 12 H5 M11 6 L5 12 L11 18",
        "radio" to
            "M12 14 V21 M8 21 H16 M10 11 A2 2 0 1 0 14 11 A2 2 0 1 0 10 11 M7 6 Q2 11 7 16 M17 6 Q22 11 17 16 M4 3 Q-3 11 4 19 M20 3 Q27 11 20 19",
        "pin" to
            "M12 22 Q4 14 4 9 A8 8 0 1 1 20 9 Q20 14 12 22 Z M9 9 A3 3 0 1 0 15 9 A3 3 0 1 0 9 9",
        "check" to "M3 12 L9 18 L21 5",
        "lock" to "M6 10 H18 V21 H6 Z M8 10 V7 A4 4 0 0 1 16 7 V10 M12 14 V17",
    )

@Composable
fun Glyph(name: String, color: Color, dp: Int = 24) {
    val path = remember(name) { PathParser().parsePathString(glyphs.getValue(name)).toPath() }
    val flip = LocalArabic.current && name in listOf("back", "arrow")
    Canvas(Modifier.size(dp.dp)) {
        scale(size.width / 24f, size.height / 24f, Offset.Zero) {
            if (flip) {
                translate(24f, 0f) {
                    scale(-1f, 1f, Offset.Zero) {
                        drawPath(
                            path,
                            color,
                            style = Stroke(1.7f, cap = StrokeCap.Round, join = StrokeJoin.Round),
                        )
                    }
                }
            } else
                drawPath(
                    path,
                    color,
                    style = Stroke(1.7f, cap = StrokeCap.Round, join = StrokeJoin.Round),
                )
        }
    }
}

private val arabicFamily = FontFamily(
    Font(R.font.alan_arabic_400, FontWeight.Normal),
    Font(R.font.alan_arabic_700, FontWeight.Bold),
)
private val latinFamily = FontFamily(
    Font(R.font.alan_latin_400, FontWeight.Normal),
    Font(R.font.alan_latin_700, FontWeight.Bold),
)

fun wabelTypography(arabic: Boolean): Typography {
    val family = if (arabic) arabicFamily else latinFamily
    val base = Typography()
    return Typography(
        bodyLarge = base.bodyLarge.copy(fontFamily = family, lineHeight = 27.sp),
        bodyMedium = base.bodyMedium.copy(fontFamily = family, lineHeight = 23.sp),
        bodySmall = base.bodySmall.copy(fontFamily = family),
        labelLarge = base.labelLarge.copy(fontFamily = family),
        labelMedium = base.labelMedium.copy(fontFamily = family),
        labelSmall = base.labelSmall.copy(fontFamily = family),
        titleLarge = base.titleLarge.copy(fontFamily = family),
    )
}

@Composable
fun Brand() {
    Image(
        painter = painterResource(R.drawable.wabel),
        contentDescription = t("Wabel", "وابل"),
        modifier = Modifier.height(54.dp),
    )
}

fun Modifier.wabelPattern(color: Color) = drawBehind {
    val step = 44.dp.toPx()
    val stroke = color.copy(alpha = .115f)
    val unit = 1.dp.toPx()
    for (row in 0..(size.height / step).toInt()) {
        for (column in 0..(size.width / step).toInt()) {
            val center = Offset((column + .2f + (row % 2) * .45f) * step, (row + .45f) * step)
            val length = if ((row + column) % 3 == 0) 7f else 4f
            val direction = Offset(-.33f, 1f) * (unit * length)
            drawLine(stroke, center - direction, center + direction, 1.5f * unit, StrokeCap.Round)
            if (length == 7f) drawCircle(stroke, 2.25f * unit, center + direction)
        }
    }
}

@Composable
fun SignalArt(modifier: Modifier = Modifier) {
    Canvas(modifier) {
        val u = size.minDimension / 130f
        val c = center
        for (r in listOf(19f, 35f, 51f, 67f, 83f)) drawCircle(
            Peach.copy(alpha = 0.22f),
            r * u,
            c,
            style = Stroke(1.1f * u),
        )
        drawLine(
            Peach.copy(alpha = .28f),
            Offset(c.x - 65 * u, c.y + 29 * u),
            Offset(c.x + 58 * u, c.y - 26 * u),
            1.2f * u,
        )
        drawCircle(Peach, 4.5f * u, Offset(c.x + 32 * u, c.y - 14 * u))
        drawCircle(Peach, 3f * u, Offset(c.x - 47 * u, c.y + 21 * u))
        drawCircle(Peach.copy(alpha = .25f), 11 * u, c)
        drawCircle(Peach, 5 * u, c)
    }
}

@Composable
fun actionName(a: Action) =
    when (a) {
        Action.RECEIVED -> t("Received", "تم الاستلام")
        Action.ACCEPTED -> t("Accepted", "تم القبول")
        Action.IN_PROGRESS -> t("Intervention started", "بدأ التدخل")
        Action.RESOLVED -> t("Outcome recorded", "سُجلت النتيجة")
        Action.REASSESS -> t("Reassessment required", "يلزم إعادة التقييم")
        Action.CANCEL_CONFIRMED -> t("Cancellation confirmed", "تأكد الإلغاء")
    }

@Composable
fun typeName(type: Int) =
    if (type == 0) t("Distress call", "نداء استغاثة") else t("Aid request", "طلب مساعدة")

@Composable
fun status(row: IncidentRow) =
    when {
        row.confirmed -> t("Destination confirmed", "تأكد الاستلام لدى الوجهة")
        row.reported -> t("Stored by a relay", "أبلغ جهاز وسيط عن الحفظ")
        else -> t("Saved on this phone", "محفوظ على هذا الهاتف")
    }

@Composable
fun stamp(seconds: Long): String {
    val locale =
        if (LocalArabic.current) java.util.Locale.forLanguageTag("ar-DZ")
        else java.util.Locale.ENGLISH
    return java.text.DateFormat.getDateTimeInstance(
            java.text.DateFormat.MEDIUM,
            java.text.DateFormat.SHORT,
            locale,
        )
        .format(java.util.Date(seconds * 1000))
}

@Composable
fun Panel(content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxWidth()
            .background(Color.White, shape)
            .border(1.dp, Line, shape)
            .padding(SpacingMedium),
        verticalArrangement = Arrangement.spacedBy(SpacingSmall),
        content = content,
    )
}

@Composable
fun WideButton(
    title: String,
    onClick: () -> Unit,
    enabled: Boolean = true,
    urgent: Boolean = false,
) {
    Button(
        onClick,
        Modifier.fillMaxWidth().heightIn(min = 52.dp),
        enabled = enabled,
        shape = RoundedCornerShape(13.dp),
        colors = ButtonDefaults.buttonColors(containerColor = if (urgent) Orange else Pine),
    ) {
        Text(title, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
    }
}

@Composable
fun StatusPill(text: String, fg: Color, bg: Color) {
    Text(
        text,
        Modifier.background(bg, RoundedCornerShape(20.dp))
            .padding(horizontal = 10.dp, vertical = 4.dp),
        color = fg,
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
    )
}
