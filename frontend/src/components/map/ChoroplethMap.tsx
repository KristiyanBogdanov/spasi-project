/**
 * Choropleth map: plain Leaflet WITHOUT a tile layer - only the official boundaries served by our own API on
 * a neutral background. Shapes are not in the tab order; keyboard users pick a region from the
 * "focus region" field or from the table, which always shows the same values.
 */
import type { Feature } from "geojson";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import type { GeoCollection } from "../../api/types";
import { colors } from "../../lib/colors";
import type { MapClass } from "../../lib/classBreaks";
import { mapBody, type FeatureStyle, type MapFeature } from "../../lib/svgExport";

export const HATCH_ID = "sa-hatch";

/** Pattern used for "zero" territories; rendered once in the layout so every map can refer to it. */
export function HatchDefs() {
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true" focusable="false">
      <defs>
        <pattern id={HATCH_ID} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="6" height="6" fill={colors.surface} />
          <line x1="0" y1="0" x2="0" y2="6" stroke={colors.zeroHatch} strokeWidth="2" />
        </pattern>
      </defs>
    </svg>
  );
}

export interface MapHandle {
  figure: () => { inner: string; width: number; height: number } | null;
}

interface Props {
  geo: GeoCollection;
  styleOf: (code: string) => FeatureStyle;
  tooltipOf: (code: string, name: string) => string;
  selected: string | null;
  onSelect?: (code: string) => void;
  ariaLabel: string;
  height?: number;
}

function pathStyle(style: FeatureStyle, selected: boolean): L.PathOptions {
  const fill = style.kind === "class" ? style.cls.color : style.kind === "zero" ? `url(#${HATCH_ID})` : colors.noData;
  return {
    fillColor: fill,
    fillOpacity: 1,
    color: selected ? colors.selected : colors.surface,
    weight: selected ? 2 : 1,
    opacity: 1,
  };
}

export const ChoroplethMap = forwardRef<MapHandle, Props>(function ChoroplethMap(
  { geo, styleOf, tooltipOf, selected, onSelect, ariaLabel, height = 440 },
  ref,
) {
  const box = useRef<HTMLDivElement | null>(null);
  const holder = useRef<HTMLDivElement | null>(null);
  const layer = useRef<L.GeoJSON | null>(null);
  const map = useRef<L.Map | null>(null);
  const latest = useRef({ styleOf, tooltipOf, selected, onSelect });
  latest.current = { styleOf, tooltipOf, selected, onSelect };
  const key = useMemo(() => `${geo.features.length}:${geo.features[0]?.properties.code ?? ""}`, [geo]);

  // Leaflet is used directly (no wrapper library): one map per component, no tile layer at all
  useEffect(() => {
    if (!holder.current) return;
    const instance = L.map(holder.current, {
      center: [42.7, 25.4],
      zoom: 7,
      minZoom: 5,
      maxZoom: 12,
      zoomSnap: 0.25,
      attributionControl: false,
      scrollWheelZoom: false,
      keyboard: false,
    });
    map.current = instance;
    // a map that was hidden (narrow screens show either the map or the table) must re-measure itself
    const observer = new ResizeObserver(() => {
      if (!box.current || box.current.clientWidth === 0) return;
      instance.invalidateSize({ animate: false });
      const bounds = layer.current?.getBounds();
      if (bounds?.isValid()) instance.fitBounds(bounds, { padding: [8, 8], animate: false });
    });
    if (box.current) observer.observe(box.current);
    return () => {
      observer.disconnect();
      instance.remove();
      map.current = null;
      layer.current = null;
    };
  }, []);

  // the shapes are (re)created only when the geometry itself changes
  useEffect(() => {
    const instance = map.current;
    if (!instance) return;
    layer.current?.remove();
    const created = L.geoJSON(geo as unknown as GeoJSON.GeoJsonObject, {
      style: (f) =>
        pathStyle(
          latest.current.styleOf(String(f?.properties?.code ?? "")),
          f?.properties?.code === latest.current.selected,
        ),
      onEachFeature: (f, l) => {
        const code = String(f.properties?.code ?? "");
        l.bindTooltip(textNode(latest.current.tooltipOf(code, String(f.properties?.name ?? ""))), {
          sticky: true,
          direction: "top",
          opacity: 1,
        });
        l.on("click", () => latest.current.onSelect?.(code));
        l.on("mouseover", () => (l as L.Path).setStyle({ weight: 2, color: colors.selected }));
        l.on("mouseout", () =>
          (l as L.Path).setStyle(pathStyle(latest.current.styleOf(code), code === latest.current.selected)),
        );
      },
    }).addTo(instance);
    layer.current = created;
    const bounds = created.getBounds();
    if (bounds.isValid()) instance.fitBounds(bounds, { padding: [8, 8], animate: false });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `key` identifies the geometry
  }, [key]);

  // values, classes or the selection changed: restyle in place
  useEffect(() => {
    layer.current?.eachLayer((l) => {
      const f = (l as L.Path & { feature?: Feature }).feature;
      const code = String(f?.properties?.code ?? "");
      (l as L.Path).setStyle(pathStyle(styleOf(code), code === selected));
      if (code === selected) (l as L.Path).bringToFront();
      const tip = (l as L.Layer).getTooltip();
      if (tip) tip.setContent(textNode(tooltipOf(code, String(f?.properties?.name ?? ""))));
    });
  }, [styleOf, tooltipOf, selected, key]);

  useImperativeHandle(
    ref,
    () => ({
      figure: () =>
        mapBody(geo.features as unknown as MapFeature[], latest.current.styleOf, 760, latest.current.selected),
    }),
    [geo],
  );

  return (
    <div
      ref={box}
      className="sa-map"
      role="group"
      aria-label={ariaLabel}
      data-testid="choropleth-map"
      style={{ height }}
    >
      <div ref={holder} style={{ height: "100%", width: "100%" }} />
    </div>
  );
});

/** Tooltip content as a text node: names never pass through innerHTML. */
function textNode(text: string): HTMLElement {
  const el = document.createElement("div");
  el.style.whiteSpace = "pre-line";
  el.textContent = text;
  return el;
}

export function MapLegend({
  title,
  classes,
  zeroLabel,
  noDataLabel,
}: {
  title: string;
  classes: MapClass[];
  zeroLabel: string | null;
  noDataLabel?: string | null;
}) {
  return (
    <div data-testid="map-legend" style={{ fontSize: 13 }}>
      <div style={{ fontWeight: 600, marginBottom: 4 }}>{title}</div>
      <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexWrap: "wrap", gap: "4px 14px" }}>
        {classes.map((c) => (
          <li key={c.label} data-legend-class>
            <span className="sa-swatch" style={{ background: c.color }} />
            {c.label}
          </li>
        ))}
        {zeroLabel && (
          <li>
            <span className="sa-swatch sa-swatch-hatch" />
            {zeroLabel}
          </li>
        )}
        {noDataLabel && (
          <li>
            <span className="sa-swatch" style={{ background: colors.noData }} />
            {noDataLabel}
          </li>
        )}
      </ul>
    </div>
  );
}
