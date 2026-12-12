package dz.connectedrelief.app

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius as GeoCornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.*
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDirection
import androidx.compose.ui.unit.*
import dz.connectedrelief.protocol.*

// Android surfaces and accents complement the shared colors generated in Tokens.kt.
val DeepTeal = Pine
val DeepTealDark = Color(0xFF022B34)
val LightMint = Color(0xFFF3F8F5)
val PaleGreen = Color(0xFFE2F0D0)
val SageGreen = Color(0xFFB8C6A5)
val ControlOutline = Color(0xFF70836B)
val MutedOlive = Color(0xFF58694E)
val TealAccent = Petrol600
val LightBlue = Color(0xFFB0D1DA)
val WarmOrange = Color(0xFFF3A36D)
val BurntOrange = Orange700
val SosRed = Color(0xFFC22626)
val SosRedDark = Color(0xFFB71C1C)
val SoftSosRed = Color(0xFFFDECEC)
val CardBg = Color.White
val SoftSurface = Color(0xCCFFFFFF)
val Hairline = Color(0x1A033D49)
val SoftBrick = Color(0xFFFDF0E6)
val SoftAmber = Color(0xFFFEF3E8)
val SoftTeal = Color(0xFFE7F3F5)
val SoftNeutral = Color(0xFFE6EFEA)
val LocalArabic = compositionLocalOf { false }

val InterFontFamily =
    FontFamily(
        Font(R.font.inter_regular, FontWeight.Normal),
        Font(R.font.inter_medium, FontWeight.Medium),
        Font(R.font.inter_semibold, FontWeight.SemiBold),
        Font(R.font.inter_bold, FontWeight.Bold),
    )

val IbmPlexSansArabicFontFamily =
    FontFamily(
        Font(R.font.ibm_plex_sans_arabic_regular, FontWeight.Normal),
        Font(R.font.ibm_plex_sans_arabic_medium, FontWeight.Medium),
        Font(R.font.ibm_plex_sans_arabic_semibold, FontWeight.SemiBold),
        Font(R.font.ibm_plex_sans_arabic_bold, FontWeight.Bold),
    )

val AmiriFontFamily =
    FontFamily(
        Font(R.font.amiri_regular, FontWeight.Normal),
        Font(R.font.amiri_bold, FontWeight.Bold),
    )

fun appTypography(arabic: Boolean): Typography {
    val family = if (arabic) IbmPlexSansArabicFontFamily else InterFontFamily
    val tracking = if (arabic) 0.sp else (-0.2).sp
    return Typography(
        displayLarge = TextStyle(fontFamily = family, fontWeight = FontWeight.Bold, fontSize = 32.sp, lineHeight = if (arabic) 44.sp else 40.sp, letterSpacing = tracking),
        displayMedium = TextStyle(fontFamily = family, fontWeight = FontWeight.Bold, fontSize = 28.sp, lineHeight = if (arabic) 38.sp else 35.sp, letterSpacing = tracking),
        displaySmall = TextStyle(fontFamily = family, fontWeight = FontWeight.Bold, fontSize = 24.sp, lineHeight = if (arabic) 34.sp else 31.sp, letterSpacing = tracking),
        headlineLarge = TextStyle(fontFamily = family, fontWeight = FontWeight.Bold, fontSize = 26.sp, lineHeight = if (arabic) 36.sp else 33.sp, letterSpacing = tracking),
        headlineMedium = TextStyle(fontFamily = family, fontWeight = FontWeight.Bold, fontSize = 22.sp, lineHeight = if (arabic) 32.sp else 28.sp, letterSpacing = tracking),
        headlineSmall = TextStyle(fontFamily = family, fontWeight = FontWeight.SemiBold, fontSize = 19.sp, lineHeight = if (arabic) 28.sp else 25.sp),
        titleLarge = TextStyle(fontFamily = family, fontWeight = FontWeight.Bold, fontSize = 20.sp, lineHeight = if (arabic) 29.sp else 26.sp),
        titleMedium = TextStyle(fontFamily = family, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, lineHeight = if (arabic) 26.sp else 23.sp),
        titleSmall = TextStyle(fontFamily = family, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = if (arabic) 23.sp else 20.sp),
        bodyLarge = TextStyle(fontFamily = family, fontWeight = FontWeight.Normal, fontSize = 16.sp, lineHeight = if (arabic) 25.sp else 23.sp),
        bodyMedium = TextStyle(fontFamily = family, fontWeight = FontWeight.Normal, fontSize = 15.sp, lineHeight = if (arabic) 24.sp else 21.sp),
        bodySmall = TextStyle(fontFamily = family, fontWeight = FontWeight.Normal, fontSize = 13.sp, lineHeight = if (arabic) 21.sp else 19.sp),
        labelLarge = TextStyle(fontFamily = family, fontWeight = FontWeight.SemiBold, fontSize = 15.sp, lineHeight = if (arabic) 22.sp else 20.sp),
        labelMedium = TextStyle(fontFamily = family, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, lineHeight = if (arabic) 19.sp else 17.sp),
        labelSmall = TextStyle(fontFamily = family, fontWeight = FontWeight.Medium, fontSize = 12.sp, lineHeight = if (arabic) 18.sp else 16.sp),
    )
}

@Composable
fun appFontFamily(): FontFamily =
    if (LocalArabic.current) IbmPlexSansArabicFontFamily else InterFontFamily

/**
 * Subtle, low-opacity repeating slanted geometric pattern over the light mint (#F3F8F5) canvas,
 * inspired by the Wabil brand identity. Low contrast ensures text readability is never compromised.
 */
fun Modifier.wabilPatternBackground(): Modifier =
    this.background(LightMint).drawBehind {
        val stepX = 30.dp.toPx()
        val stepY = 34.dp.toPx()
        val tileW = 11.dp.toPx()
        val tileH = 17.dp.toPx()
        val corner = 2.5.dp.toPx()
        val stroke = Stroke(width = 1.dp.toPx())
        val strokeColor = DeepTeal.copy(alpha = 0.055f)
        val cols = (size.width / stepX).toInt() + 3
        val rows = (size.height / stepY).toInt() + 3
        for (row in -1..rows) {
            val offsetX = if (row % 2 == 0) 0f else stepX * 0.5f
            val y = row * stepY
            for (col in -1..cols) {
                val x = col * stepX + offsetX
                val pivot = Offset(x + tileW / 2f, y + tileH / 2f)
                rotate(degrees = 16f, pivot = pivot) {
                    drawRoundRect(
                        color = strokeColor,
                        topLeft = Offset(x, y),
                        size = Size(tileW, tileH),
                        cornerRadius = GeoCornerRadius(corner, corner),
                        style = stroke,
                    )
                }
            }
        }
    }

@Composable fun t(en: String, ar: String) = if (LocalArabic.current) ar else en

@Composable
fun heading(text: String) {
    val ar = LocalArabic.current
    Text(
        text,
        color = DeepTeal,
        fontFamily = appFontFamily(),
        fontSize = 26.sp,
        lineHeight = if (ar) 36.sp else 32.sp,
        fontWeight = FontWeight.Bold,
        letterSpacing = if (ar) 0.sp else (-0.3).sp,
    )
}

@Composable
fun section(text: String) {
    val ar = LocalArabic.current
    Text(
        text,
        color = DeepTeal,
        fontFamily = appFontFamily(),
        fontSize = 18.sp,
        lineHeight = if (ar) 27.sp else 24.sp,
        fontWeight = FontWeight.SemiBold,
    )
}

@Composable
fun note(text: String) {
    val ar = LocalArabic.current
    Text(
        text,
        color = Muted,
        fontFamily = appFontFamily(),
        fontSize = 13.sp,
        lineHeight = if (ar) 22.sp else 20.sp,
    )
}

@Composable
fun SectionDivider() {
    HorizontalDivider(color = Hairline, thickness = 1.dp)
}

/** Typography composable using Amiri for Quranic verses and religious quotations. */
@Composable
fun ReligiousQuote(text: String, modifier: Modifier = Modifier, color: Color = DeepTeal) {
    Text(
        text = text,
        modifier = modifier,
        color = color,
        style =
            TextStyle(
                fontFamily = AmiriFontFamily,
                fontWeight = FontWeight.Normal,
                fontSize = 19.sp,
                lineHeight = 32.sp,
                letterSpacing = 0.sp,
                textDirection = TextDirection.Rtl,
            ),
    )
}

val shape = RoundedCornerShape(16.dp)
val fieldShape = RoundedCornerShape(12.dp)
val buttonShape = RoundedCornerShape(14.dp)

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
        "clock" to "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 7 V12 L15 14",
        "globe" to
            "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M3 12 H21 M12 3 Q16 12 12 21 M12 3 Q8 12 12 21",
        "server" to
            "M4 5 H20 V10 H4 Z M4 14 H20 V19 H4 Z M7 7.5 H8 M7 16.5 H8",
    )

@Composable
fun Glyph(name: String, color: Color, dp: Int = 24) {
    val path = remember(name) { PathParser().parsePathString(glyphs.getValue(name)).toPath() }
    val flip = LocalArabic.current && name in listOf("back", "arrow")
    val strokeWidth = if (name == "sos") 2.0f else 1.75f
    Canvas(Modifier.size(dp.dp)) {
        scale(size.width / 24f, size.height / 24f, Offset.Zero) {
            if (flip) {
                translate(24f, 0f) {
                    scale(-1f, 1f, Offset.Zero) {
                        drawPath(
                            path,
                            color,
                            style = Stroke(strokeWidth, cap = StrokeCap.Round, join = StrokeJoin.Round),
                        )
                    }
                }
            } else
                drawPath(
                    path,
                    color,
                    style = Stroke(strokeWidth, cap = StrokeCap.Round, join = StrokeJoin.Round),
                )
        }
    }
}

@Composable
fun Brand() {
    val ar = LocalArabic.current
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Image(
            painter = painterResource(R.drawable.wabel),
            contentDescription = null,
            modifier = Modifier.size(38.dp),
            contentScale = ContentScale.Fit,
        )
        Text(
            t("WABEL", "وابل"),
            fontFamily = appFontFamily(),
            fontSize = 18.sp,
            color = DeepTeal,
            fontWeight = FontWeight.Bold,
            letterSpacing = if (ar) 0.sp else 0.8.sp,
        )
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

/** Open, minimal layout section without heavy box borders. */
@Composable
fun MinimalSection(
    verticalSpacing: Dp = 10.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(verticalSpacing),
        content = content,
    )
}

/** Soft, subtle surface used sparingly for highlighted notices or key summaries. */
@Composable
fun Panel(
    containerColor: Color = SoftSurface,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        Modifier.fillMaxWidth()
            .clip(shape)
            .background(containerColor, shape)
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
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
        shape = buttonShape,
        elevation = ButtonDefaults.buttonElevation(defaultElevation = 0.dp, pressedElevation = 0.dp),
        colors =
            ButtonDefaults.buttonColors(
                containerColor = if (urgent) SosRed else DeepTeal,
                contentColor = Color.White,
                disabledContainerColor = SageGreen.copy(alpha = 0.45f),
                disabledContentColor = Muted,
            ),
    ) {
        Text(
            title,
            fontFamily = appFontFamily(),
            fontSize = 15.sp,
            fontWeight = FontWeight.SemiBold,
            textAlign = TextAlign.Center,
        )
    }
}

@Composable
fun StatusPill(
    text: String,
    fg: Color,
    bg: Color,
) {
    Text(
        text,
        Modifier.clip(RoundedCornerShape(20.dp))
            .background(bg, RoundedCornerShape(20.dp))
            .padding(horizontal = 10.dp, vertical = 4.dp),
        color = fg,
        fontFamily = appFontFamily(),
        fontSize = 12.sp,
        fontWeight = FontWeight.SemiBold,
    )
}

@Composable
fun PaletteChip(
    selected: Boolean,
    label: String,
    onClick: () -> Unit,
) {
    FilterChip(
        selected = selected,
        onClick = onClick,
        label = {
            Text(
                label,
                fontFamily = appFontFamily(),
                fontSize = 14.sp,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
            )
        },
        shape = RoundedCornerShape(10.dp),
        colors =
            FilterChipDefaults.filterChipColors(
                containerColor = SoftSurface,
                labelColor = DeepTeal,
                selectedContainerColor = DeepTeal,
                selectedLabelColor = Color.White,
                selectedLeadingIconColor = PaleGreen,
            ),
        border =
            FilterChipDefaults.filterChipBorder(
                enabled = true,
                selected = selected,
                borderColor = ControlOutline,
                selectedBorderColor = DeepTeal,
                borderWidth = 1.dp,
                selectedBorderWidth = 1.dp,
            ),
    )
}

@Composable
fun paletteTextFieldColors() =
    OutlinedTextFieldDefaults.colors(
        focusedBorderColor = DeepTeal,
        unfocusedBorderColor = ControlOutline,
        focusedLabelColor = DeepTeal,
        unfocusedLabelColor = Muted,
        cursorColor = DeepTeal,
        focusedContainerColor = CardBg,
        unfocusedContainerColor = SoftSurface,
        errorBorderColor = BurntOrange,
        errorLabelColor = BurntOrange,
        errorCursorColor = BurntOrange,
    )
