# وابل · Wabel design system

## Browser previews

These Chromium screenshots use a disposable demo database. All reports and locations in the examples are synthetic.

| View | Desktop | Phone |
| --- | --- | --- |
| Public homepage | [Arabic](previews/home-ar.png) | [English](previews/home-en-mobile.png) |
| Coordinator map | [English](previews/coordinator-en.png) | [Arabic](previews/operations-ar-mobile.png) |

## Brand and type

The originals in `screenshots/` are the source of truth. Image 6 is the logo for light surfaces, including the Android app. Image 7 is the logo for dark surfaces. Both are copied without modification. Images 4 and 8 inform the page layout, recurring geometric motif and palette. The web assets are [wabel.png](../track-a-web/web/public/wabel.png) and [wabel_dark.png](../track-a-web/web/public/wabel_dark.png).

Edit [tokens.json](tokens.json) to change shared colors, spacing, type sizes and corner radii. Run `python3 design/generate.py` from the repository root to refresh CSS and Kotlin, then `python3 design/generate.py --check` to verify both. The web app bundles Noto Sans Arabic and DM Sans via Fontsource. Android includes local regular and bold fonts and the [font licenses](../track-b-mobile/mobile/app/src/main/assets/).

## Coordinator map

Leaflet renders [Natural Earth](https://www.naturalearthdata.com/) country boundaries from the `world-atlas` package and [populated places](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-populated-places/) from [places.json](../track-a-web/web/src/places.json). These public-domain data provide regional context. No third-party tile service receives the map viewport.

The city file contains latitude, longitude, English name and Arabic name. It uses the 1:10m dataset, sorted by scale rank and then descending maximum population. It includes all Algerian entries and other entries through rank four. Settlement labels are independent of the case data. They never supply a missing location.

Operational markers use the authenticated geography API. Reports without a fix remain in the queue. A dashed circle represents a collective field observation. Its radius uses the reported location accuracy when available. It does not describe the extent of damage. A mission ring indicates an active assignment at the reported location. No volunteer route is inferred.

## Homepage illustration

The [volunteer illustration](../track-a-web/web/public/volunteers.png) was made with the built-in image generation tool in transparent mode. The final prompt was

> Landscape transparent editorial illustration of two Algerian relief volunteers, a young woman in a flowing deep teal hijab and burnt orange volunteer vest and a young man with short dark hair in a teal vest, smiling gently as they carry a shared box of supplies with folded blankets and water, beside a small aid tent, distant layered mint mountains and olive branches. A warm sun in peach. Refined flat screen print, fine grain, expressive human faces, restrained palette of deep teal, soft mint, burnt orange and cream. One cohesive, wide, organic vignette with all edges contained, transparent surrounding negative space. No text, logos, symbols, frames or gradients.
