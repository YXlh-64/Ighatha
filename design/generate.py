"""Generate small platform-native token declarations. --check verifies committed outputs."""

import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
tokens = json.loads((root / "design/tokens.json").read_text())
names = dict(
    primary="Pine",
    text="Ink",
    surface="Paper",
    muted="Muted",
    border="Line",
    accent="Mint",
    orange="Orange",
    peach="Peach",
    danger="Brick",
    warning="Warning",
    success="Success",
    info="Info",
)
css = {
    "primary": "brand",
    "text": "ink",
    "surface": "bg",
    "border": "line",
    "danger": "crit",
    "warning": "high",
    "success": "normal",
}
styles = [f"  --{css.get(k, k)}: {v};" for k, v in tokens["color"].items()]
styles += [f"  --radius: {tokens['radius']}px;", f"  --touch: {tokens['touch']['web']}px;"]
kotlin = ["package dz.connectedrelief.app", "", "import androidx.compose.ui.graphics.Color", ""]
for group in ("spacing", "type"):
    styles.extend(
        f"  --{group}-{key}: {value}{'px' if group == 'spacing' else 'rem'};"
        for key, value in ((k, v if group == "spacing" else v / 16) for k, v in tokens[group].items())
    )
styles.append(f"  --elevation: {tokens['elevation']}px;")
kotlin.extend(["import androidx.compose.ui.unit.dp", "import androidx.compose.ui.unit.sp", ""])
for group, unit in (("spacing", "dp"), ("type", "sp")):
    kotlin.extend(
        f"val {group.capitalize()}{key.capitalize()} = {v}.{unit}" for key, v in tokens[group].items()
    )
kotlin.extend(
    [
        f"val CornerRadius = {tokens['radius']}.dp",
        f"val TouchTarget = {tokens['touch']['android']}.dp",
        f"val SurfaceElevation = {tokens['elevation']}.dp",
        "",
    ]
)
kotlin += [f"val {names[k]} = Color(0xff{v[1:]})" for k, v in tokens["color"].items()]
for family, shades in tokens["palette"].items():
    for key, value in shades.items():
        styles.append(f"  --{family}-{key}: {value};")
        suffix = "".join(part.capitalize() for part in key.split("-"))
        kotlin.append(f"val {family.capitalize()}{suffix} = Color(0xff{value[1:]})")
for key, alias in tokens["aliases"].items():
    value = alias if alias.startswith("#") else f"var(--{alias})"
    styles.append(f"  --{key}: {value};")
for key, font in tokens["fonts"].items():
    suffix = "" if key == "quran" else " Variable"
    styles.append(f"  --font-{key}: '{font}{suffix}';")
for key, sizes in tokens["sizes"].items():
    styles.append(f"  --{key}: {sizes[0] / 16}rem;")
mobile = ["@media (max-width: 640px) {", "  :root {"]
for key, sizes in tokens["sizes"].items():
    if sizes[0] != sizes[1]:
        mobile.append(f"    --{key}: {sizes[1] / 16}rem;")
mobile.extend(["  }", "}"])
files = {
    "track-a-web/web/src/tokens.css": ":root {\n" + "\n".join(styles) + "\n}\n" + "\n".join(mobile) + "\n",
    "track-b-mobile/mobile/app/src/main/java/dz/connectedrelief/app/Tokens.kt": "\n".join(kotlin) + "\n",
}
for name, content in files.items():
    if "--check" in sys.argv:
        if (root / name).read_text() != content:
            sys.exit(f"Token drift in {name}")
    else:
        (root / name).write_text(content)
