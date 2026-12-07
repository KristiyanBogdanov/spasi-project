import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { classOf, divergingScale, niceFloor, niceRound, sequentialScale } from "./classBreaks";
import { colors } from "./colors";
import { fmtDate, fmtInt, fmtLabel, fmtPct, fmtSigned, fmtSignedPct, trend } from "./format";
import { composeFigure, esc, mapBody, mapLegend } from "./svgExport";

const nbsp = (s: string) => s.replace(new RegExp("[\\u00a0\\u202f]", "g"), " ");

describe("format (bg-BG, display only)", () => {
  it("formats integers and percents; missing values are a dash, never 0", () => {
    expect(nbsp(fmtInt(132036))).toBe("132 036");
    expect(fmtInt(0)).toBe("0");
    expect(fmtInt(null)).toBe("–");
    expect(fmtPct(17.154046997)).toBe("17,2%");
    expect(fmtPct(null)).toBe("–");
  });

  it("carries the direction in the sign and in words", () => {
    expect(fmtSigned(657)).toBe("+657");
    expect(fmtSigned(-12)).toBe("−12");
    expect(fmtSigned(0)).toBe("0");
    expect(fmtSignedPct(-3.14)).toBe("−3,1%");
    expect(trend(5)).toEqual({ symbol: "▲", word: "увеличение" });
    expect(trend(-5)).toEqual({ symbol: "▼", word: "намаление" });
    expect(trend(null).word).toBe("няма данни");
  });

  it("shows month precision as MM.YYYY and never invents a day", () => {
    expect(fmtLabel("2026-09-25")).toBe("25.09.2026");
    expect(fmtLabel("2022-04")).toBe("04.2022");
    expect(fmtLabel("2024")).toBe("2024");
    expect(fmtDate("2021-11-26T19:10:17Z")).toBe("26.11.2021");
  });
});

describe("classBreaks", () => {
  it("rounds to nice numbers", () => {
    expect([1, 4, 7, 23, 99, 640].map(niceFloor)).toEqual([1, 2, 5, 20, 50, 500]);
    expect([4, 16, 66, 265].map(niceRound)).toEqual([5, 20, 50, 300]);
  });

  it("builds at most five contiguous classes with round limits; zero is not a class", () => {
    const values = [0, 0, 1, 1, 2, 3, 3, 5, 8, 12, 20, 33, 60, 90, 250, 1070];
    const scale = sequentialScale(values);
    expect(scale.classes.length).toBeGreaterThan(1);
    expect(scale.classes.length).toBeLessThanOrEqual(5);
    expect(scale.classes[0].min).toBe(1);
    expect(scale.classes[scale.classes.length - 1].max).toBe(1070);
    scale.classes.forEach((c, i) => {
      if (i > 0) expect(c.min).toBe(scale.classes[i - 1].max + 1);
    });
    expect(classOf(scale, 0)).toBeNull();
    expect(classOf(scale, 1070)?.color).toBe(colors.sequential[4]);
    for (const v of values.filter((x) => x > 0)) expect(classOf(scale, v)).not.toBeNull();
  });

  it("uses one class per value for small ranges and nothing for no data", () => {
    expect(sequentialScale([0, 1, 2, 3]).classes.map((c) => c.label)).toEqual(["1", "2", "3"]);
    expect(sequentialScale([0, 0]).classes).toEqual([]);
  });

  it("gives the same limits to compared maps when they share the union of values", () => {
    const a = [1, 5, 9, 40];
    const b = [2, 7, 300];
    expect(sequentialScale([...a, ...b])).toEqual(sequentialScale([...b, ...a]));
  });

  it("keeps the diverging scale symmetric with a neutral middle", () => {
    const scale = divergingScale([-120, -3, 0, 2, 14, 219]);
    expect(scale.classes).toHaveLength(5);
    expect(scale.classes[2]).toMatchObject({ min: 0, max: 0, color: colors.diverging[2] });
    expect(scale.classes[1].min).toBe(-scale.classes[3].max);
    expect(classOf(scale, -500)?.color).toBe(colors.diverging[0]);
    expect(classOf(scale, 500)?.color).toBe(colors.diverging[4]);
    expect(classOf(scale, 0)?.label).toBe("0");
    expect(divergingScale([0, 0]).classes).toHaveLength(1);
  });
});

describe("svgExport", () => {
  it("escapes every piece of text", () => {
    expect(esc(`<script>alert("x")</script> & 'y'`)).toBe(
      "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; &#39;y&#39;",
    );
    expect(esc("a\u0000b\u0008c")).toBe("abc");
    const doc = composeFigure(
      {
        title: `Заглавие <img src=x onerror=alert(1)>`,
        lines: ["Единица: <b>брой</b>"],
        notes: ["бележка & още"],
        source: [`Източник: "ММС"`],
      },
      { inner: "<rect width='10' height='10'/>", width: 300, height: 100 },
      [{ label: "</text><script>x</script>", color: colors.series[0] }],
    );
    expect(doc.svg.startsWith("<?xml")).toBe(true);
    expect(doc.svg).not.toContain("<script>");
    expect(doc.svg).not.toContain("<img");
    expect(doc.svg).toContain("&lt;img src=x onerror=alert(1)&gt;");
    expect(doc.svg).toContain("&lt;/text&gt;&lt;script&gt;");
    expect(new DOMParser().parseFromString(doc.svg, "image/svg+xml").querySelector("parsererror")).toBeNull();
  });

  it("draws the map from the same GeoJSON and classes, with hatch for zero and attribution in the document", () => {
    const features = [
      {
        properties: { code: "A", name: `Първа "<област>"` },
        geometry: {
          type: "Polygon",
          coordinates: [
            [
              [23, 42],
              [24, 42],
              [24, 43],
              [23, 43],
              [23, 42],
            ],
          ],
        },
      },
      {
        properties: { code: "B", name: "Втора" },
        geometry: {
          type: "MultiPolygon",
          coordinates: [
            [
              [
                [24, 42],
                [25, 42],
                [25, 43],
                [24, 43],
                [24, 42],
              ],
            ],
          ],
        },
      },
    ];
    const cls = { min: 1, max: 5, color: colors.sequential[2], label: "1–5" };
    const body = mapBody(features, (code) => (code === "A" ? { kind: "class", cls } : { kind: "zero" }), 400, "A");
    expect(body.inner.match(/<path /g)).toHaveLength(2);
    expect(body.inner).toContain(colors.sequential[2]);
    expect(body.inner).toContain("url(#exp-hatch)");
    expect(body.inner).toContain("&quot;&lt;област&gt;&quot;");
    expect(body.height).toBeGreaterThan(100);
    const doc = composeFigure(
      { title: "Карта", lines: [], notes: [], source: ["Граници: НСИ, версия 2024.1"] },
      body,
      mapLegend([cls], "0 – няма вписване", null),
    );
    expect(doc.svg).toContain("Граници: НСИ, версия 2024.1");
    expect(doc.svg).toContain("0 – няма вписване");
  });
});

describe("colour scheme", () => {
  it("is defined in one place only: no other source file holds a hex colour", () => {
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (
          /\.(ts|tsx|css)$/.test(name) &&
          !path.endsWith("lib/colors.ts") &&
          !path.endsWith("schema.d.ts") &&
          !name.includes(".test.")
        ) {
          if (/#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b/.test(readFileSync(path, "utf-8"))) offenders.push(path);
        }
      }
    };
    walk(join(process.cwd(), "src"));
    expect(offenders).toEqual([]);
  });

  it("keeps the documented roles", () => {
    expect(colors.atlas[7]).toBe("#0a6565");
    expect(colors.series).toHaveLength(5);
    expect(colors.sequential).toHaveLength(5);
    expect(colors.diverging[2]).toBe("#e3e6e9");
  });
});
