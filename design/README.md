# وابل · Wabel design system

## Browser previews

These browser captures use the local Wabel database. The people, associations, locations and activities are synthetic. Names inspired by Algerian community organizations do not imply affiliation.

| View | Desktop | Phone |
| --- | --- | --- |
| Public homepage | [Arabic](previews/home-ar.png) | [English](previews/home-en-mobile.png) |
| Administrator | [English](previews/admin-en.png) | [Arabic menu](previews/admin-ar-mobile.png) |
| Coordinator map | [English](previews/coordinator-en.png) | [Arabic](previews/operations-ar-mobile.png) |
| Sign-in and navigation | | [Sign in](previews/login-en-mobile.png) · [Arabic field team menu](previews/navigation-ar-mobile.png) |

## Brand and type

The [light logo](../track-a-web/web/public/wabel.png) and [dark logo](../track-a-web/web/public/wabel_dark.png) are the supplied PNGs from images 6 and 7. The palette, semantic colors and type scales in [tokens.json](tokens.json) come from image 14. Regenerate CSS and Kotlin with `python3 design/generate.py` from the repository root and verify them with `python3 design/generate.py --check`.

Markazi Text sets the headings and Alan Sans sets the body and controls. Fontsource supplies the web fonts, including Amiri Quran for the [responsive SVG verse](../track-a-web/web/src/pages/Ayah.tsx). The Arabic excerpt from Al-Baqarah 2:265 ends at «أَصَابَهَا وَابِلٌ» and scales as one centered line. Its English translation sits below it and wraps on narrow screens. Rain streaks and drops are drawn locally. Android bundles the Latin and Arabic font subsets and [licenses](../track-b-mobile/mobile/app/src/main/assets/).

## Navigation

Visitors can request help without an account. The three ways to contribute select a preference. Only the account creation action starts registration. A single sign-in form opens the first workspace authorized for the account. An association application starts separately and requires administrator review. The white sidebar follows the writing direction and becomes a modal drawer on narrow screens. The workspace picker sits below the navigation on desktop and at the top of the drawer on phones. Accounts with only one workspace see no picker.

## Coordinator map

Leaflet renders [Natural Earth](https://www.naturalearthdata.com/) country boundaries from the `world-atlas` package and [populated places](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-populated-places/) from [places.json](../track-a-web/web/src/places.json). These public-domain data provide regional context. No third-party tile service receives the map viewport.

The city file contains latitude, longitude, English name and Arabic name. It uses the 1:10m dataset, sorted by scale rank and then descending maximum population. It includes all Algerian entries and other entries through rank four. Settlement labels are independent of the case data. They never supply a missing location.

Operational markers use the authenticated geography API. Reports without a fix remain in the queue. A dashed circle represents a collective field observation. Its radius uses the reported location accuracy when available. It does not describe the extent of damage. A mission ring indicates an active assignment at the reported location. No volunteer route is inferred.
