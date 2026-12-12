import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import 'leaflet.markercluster'
import 'leaflet.markercluster/dist/MarkerCluster.css'
import { feature } from 'topojson-client'
import cities from '../places.json'
import borders from 'world-atlas/countries-50m.json?url'
import { Scan } from 'lucide-react'
import { useI18n } from '../i18n'
import type { Severity } from '../types'

export interface Point {
  id: string
  label: string
  latitude: number | null
  longitude: number | null
  accuracy: number | null
  area_id: string | null
  at: string | null
}
export interface RequestPoint extends Point {
  type: string
  state: string
  severity: Severity | null
  reviewed: boolean
  categories: string[]
  missions: number
  assigned: boolean
  submitted: string
  landmark: string | null
  quality: string
}
export function located(point: Point): point is Point & { latitude: number; longitude: number } {
  return (
    point.latitude !== null &&
    point.longitude !== null &&
    Number.isFinite(point.latitude) &&
    Number.isFinite(point.longitude)
  )
}

type Props = {
  cases: RequestPoint[]
  warehouses: Point[]
  areas: Point[]
  selected?: string
  onSelect: (id: string) => void
}

// Render locally bundled boundaries and a geographic grid. The browser never
// requests third-party tiles for a view centered on a household.
function basemap(map: L.Map, signal: AbortSignal) {
  const grid = L.layerGroup().addTo(map)
  function redraw() {
    grid.clearLayers()
    const bounds = map.getBounds()
    const width = bounds.getEast() - bounds.getWest()
    if (!Number.isFinite(width) || width <= 0) return
    const step = 10 ** Math.floor(Math.log10(width / 2))
    const spacing = width / step > 9 ? step * 2 : step
    const start = (n: number) => Math.ceil(n / spacing) * spacing
    const line = { color: '#71978f', weight: 1, opacity: 0.22, interactive: false }
    for (let x = start(bounds.getWest()); x < bounds.getEast(); x += spacing) {
      L.polyline(
        [
          [bounds.getSouth(), x],
          [bounds.getNorth(), x],
        ],
        line,
      ).addTo(grid)
    }
    for (let y = start(bounds.getSouth()); y < bounds.getNorth(); y += spacing) {
      L.polyline(
        [
          [y, bounds.getWest()],
          [y, bounds.getEast()],
        ],
        line,
      ).addTo(grid)
    }
  }
  map.on('moveend resize', redraw)
  redraw()
  return fetch(borders, { signal })
    .then((r) => r.json())
    .then((topology) => {
      if (signal.aborted) return
      const land = feature(topology, topology.objects.countries)
      L.geoJSON(land, {
        interactive: false,
        style: { color: '#8eb3a8', weight: 1.2, fillColor: '#f5f4e7', fillOpacity: 1 },
        attribution: 'Natural Earth',
      })
        .addTo(map)
        .bringToBack()
    })
}

// Natural Earth 1:10m Populated Places (public domain), by scale rank and population.
// Includes ranks 0–4 and all settlements in Algeria. Labels stay beneath operational markers.
// https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-populated-places/
function placeLabels(map: L.Map, arabic: boolean) {
  const labels = L.layerGroup().addTo(map)
  function draw() {
    labels.clearLayers()
    const bounds = map.getBounds()
    const size = map.getSize()
    const pins = Array.from(map.getPane('markerPane')!.children).map((node) =>
      map.layerPointToContainerPoint(L.DomUtil.getPosition(node as HTMLElement)),
    )
    const occupied: L.Point[] = []
    for (const [lat, lng, en, ar] of cities as [number, number, string, string][]) {
      const position = L.latLng(lat, lng)
      if (!bounds.contains(position)) continue
      const point = map.latLngToContainerPoint(position)
      if (point.x < 36 || point.x > size.x - 36) continue
      const crowded = pins.some((p) => Math.abs(p.x - point.x) < 58 && Math.abs(p.y - point.y) < 26)
      if (crowded) point.y += 32
      if (occupied.some((p) => Math.abs(p.x - point.x) < 108 && Math.abs(p.y - point.y) < 28)) continue
      occupied.push(point)
      const icon = L.divIcon({
        className: 'place-label',
        html: textNode(arabic ? ar : en),
        iconSize: [106, 24],
        iconAnchor: [53, crowded ? -20 : 12],
      })
      L.marker(position, { icon, interactive: false, keyboard: false, pane: 'overlayPane' }).addTo(labels)
    }
  }
  let frame = 0
  function schedule() {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(draw)
  }
  const observer = new MutationObserver(schedule)
  observer.observe(map.getPane('markerPane')!, { childList: true })
  map.on('moveend resize', schedule)
  schedule()
  return () => {
    observer.disconnect()
    cancelAnimationFrame(frame)
    map.off('moveend resize', schedule)
    labels.remove()
  }
}

function textNode(text: string) {
  const node = document.createElement('bdi')
  node.textContent = text
  return node
}

export default function RequestMap({ cases, warehouses, areas, selected, onSelect }: Props) {
  const { t, lang } = useI18n()
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map>()
  const group = useRef<L.MarkerClusterGroup>()
  const markers = useRef(new Map<string, L.Marker>())
  const bounds = useRef<L.LatLngBounds>()
  const [baseError, setBaseError] = useState(false)
  const [center, setCenter] = useState('')
  const [focus, setFocus] = useState(0)
  const onPick = useRef(onSelect)
  onPick.current = onSelect

  useEffect(() => {
    const map = L.map(container.current!, {
      minZoom: 2,
      maxZoom: 19,
      zoomControl: false,
      scrollWheelZoom: false,
      maxBounds: [
        [-85, -180],
        [85, 180],
      ],
      attributionControl: false,
      preferCanvas: true,
    })
    mapRef.current = map
    L.control.attribution({ prefix: false }).addTo(map)
    L.control.scale({ imperial: false }).addTo(map)
    map.on('moveend', () => {
      const c = map.getCenter()
      setCenter(c.lat.toFixed(4) + ', ' + c.lng.toFixed(4))
    })
    map.setView([31, 3], 5)
    const ctl = new AbortController()
    basemap(map, ctl.signal).catch(() => {
      if (!ctl.signal.aborted) setBaseError(true)
    })
    let width = container.current!.clientWidth
    const observer = new ResizeObserver(() => {
      map.invalidateSize()
      const next = map.getSize().x
      if (bounds.current?.isValid() && Math.abs(next - width) > 100) {
        map.fitBounds(bounds.current, { padding: [42, 42], maxZoom: 12, animate: false })
      }
      width = next
    })
    observer.observe(container.current!)
    return () => {
      ctl.abort()
      observer.disconnect()
      map.remove()
      mapRef.current = undefined
    }
  }, [])

  useEffect(() => {
    const map = mapRef.current!
    const removeLabels = placeLabels(map, lang === 'ar')
    const controls = L.control.zoom({ zoomInTitle: t('map.zoomIn'), zoomOutTitle: t('map.zoomOut') }).addTo(map)
    return () => {
      controls.remove()
      removeLabels()
    }
  }, [t, lang])

  useEffect(() => {
    const map = mapRef.current!
    const overlays = L.layerGroup().addTo(map)
    const extent = L.latLngBounds([])
    const cluster = L.markerClusterGroup({
      maxClusterRadius: 42,
      showCoverageOnHover: false,
      animate: false,
      iconCreateFunction: (c) =>
        L.divIcon({ className: 'group-pin', html: String(c.getChildCount()), iconSize: [38, 38] }),
    }).addTo(map)
    group.current = cluster
    const byId = new Map<string, L.Marker>()
    markers.current = byId
    for (const p of cases) {
      if (!located(p)) continue
      const latlng = L.latLng(p.latitude, p.longitude)
      const symbol =
        p.severity === 'critical' ? '!!' : p.severity === 'high' ? '!' : p.severity === 'normal' ? '•' : '?'
      const icon = L.divIcon({
        className: 'case-pin ' + (p.severity ?? 'unreviewed') + (p.missions ? ' active' : ''),
        html: symbol,
        iconSize: [30, 30],
      })
      const marker = L.marker(latlng, { icon, title: p.label }).on('click', () => onPick.current(p.id))
      marker.bindTooltip(textNode(p.label))
      byId.set(p.id, marker)
      extent.extend(latlng)
    }
    cluster.addLayers([...byId.values()])
    for (const p of warehouses) {
      if (!located(p)) continue
      const position = L.latLng(p.latitude, p.longitude)
      L.marker(position, {
        title: p.label,
        icon: L.divIcon({ className: 'site-pin', html: '◆', iconSize: [27, 27] }),
        zIndexOffset: -500,
      })
        .bindTooltip(textNode(p.label))
        .bindPopup(textNode(p.label))
        .addTo(overlays)
      extent.extend(position)
    }
    for (const p of areas) {
      if (!located(p)) continue
      const position = L.latLng(p.latitude, p.longitude)
      const style = { color: '#93531f', fillColor: '#e7af8b', fillOpacity: 0.35, weight: 2, dashArray: '5,4' }
      const circle = p.accuracy
        ? L.circle(position, { ...style, radius: p.accuracy })
        : L.circleMarker(position, { ...style, radius: 10 })
      circle.bindTooltip(textNode(p.label)).addTo(overlays)
      extent.extend(circle instanceof L.Circle ? circle.getBounds() : position)
    }
    const previous = bounds.current
    bounds.current = extent
    if (!extent.isValid() && previous?.isValid()) map.setView([31, 3], 5, { animate: false })
    if (extent.isValid() && (!previous?.isValid() || !previous.equals(extent))) {
      map.fitBounds(extent, { padding: [42, 42], maxZoom: 12, animate: false })
    }
    return () => {
      cluster.remove()
      overlays.remove()
    }
  }, [cases, areas, warehouses])

  useEffect(() => {
    const marker = selected ? markers.current.get(selected) : undefined
    if (!marker) return
    const map = mapRef.current!
    const item = cases.find((r) => r.id === selected)
    const ring = item?.accuracy
      ? L.circle(marker.getLatLng(), {
          radius: item.accuracy,
          color: '#023e4a',
          weight: 1,
          interactive: false,
        }).addTo(map)
      : null
    const highlight = () => marker.getElement()?.classList.add('picked')
    const cluster = group.current!
    marker.on('add', highlight)
    if (!map.getBounds().contains(marker.getLatLng())) map.panTo(marker.getLatLng(), { animate: false })
    if (cluster.getVisibleParent(marker) !== marker) {
      map.setView(marker.getLatLng(), map.getMaxZoom(), { animate: false })
      const parent = cluster.getVisibleParent(marker)
      if (parent instanceof L.MarkerCluster) parent.spiderfy()
    }
    highlight()
    return () => {
      marker.off('add', highlight)
      marker.getElement()?.classList.remove('picked')
      marker.closeTooltip()
      ring?.remove()
    }
  }, [selected, cases, areas, warehouses])

  useEffect(() => {
    if (!focus) return
    if (bounds.current?.isValid()) mapRef.current?.fitBounds(bounds.current, { padding: [42, 42], maxZoom: 12 })
    else mapRef.current?.setView([31, 3], 5)
  }, [focus])

  return (
    <div className="map-shell">
      <div ref={container} aria-label={t('map.title')} role="region" className="request-map" dir="ltr" />
      <button
        className="fit secondary"
        aria-label={t('map.center')}
        title={t('map.center')}
        onClick={() => setFocus((v) => v + 1)}
      >
        <Scan size={19} />
      </button>
      <bdi className="center" dir="ltr">
        {center}
      </bdi>
      {baseError && (
        <span className="map-message" role="alert">
          {t('common.offline')}
        </span>
      )}
      {!baseError && !cases.some(located) && <span className="map-message">{t('space.noFix')}</span>}
    </div>
  )
}
