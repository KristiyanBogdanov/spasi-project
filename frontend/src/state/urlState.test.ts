import { describe, expect, it } from "vitest";
import {
  carry,
  checkMembership,
  COMMON,
  parseParams,
  PATTERNS,
  serializeParams,
  toSearch,
  type Schema,
} from "./urlState";

const SCHEMA = {
  ...COMMON,
  level: { kind: "enum", values: ["district", "municipality"], default: "district" },
  sport: { kind: "list", pattern: PATTERNS.sport, max: 3 },
  region: { kind: "id", pattern: PATTERNS.region },
  context: { kind: "bool", default: false },
} as const satisfies Schema;

describe("urlState", () => {
  it("reads typed values and falls back to defaults", () => {
    const { values, invalid } = parseParams(
      SCHEMA,
      new URLSearchParams("level=municipality&sport=s205,s101&region=SOF46&context=true&snapshot=2026-09-25"),
    );
    expect(values).toEqual({
      snapshot: "2026-09-25",
      revision: null,
      level: "municipality",
      sport: ["s101", "s205"],
      region: "SOF46",
      context: true,
    });
    expect(invalid).toEqual([]);
    expect(parseParams(SCHEMA, new URLSearchParams("")).values).toEqual({
      snapshot: null,
      revision: null,
      level: "district",
      sport: [],
      region: null,
      context: false,
    });
  });

  it("ignores invalid values and reports their names instead of guessing", () => {
    const { values, invalid } = parseParams(
      SCHEMA,
      new URLSearchParams(
        "level=village&sport=s101,DROP TABLE&region=<script>&context=maybe&revision=latest&snapshot=2026-13",
      ),
    );
    expect(values.level).toBe("district");
    expect(values.sport).toEqual(["s101"]);
    expect(values.region).toBeNull();
    expect(values.context).toBe(false);
    expect(values.revision).toBeNull();
    expect(values.snapshot).toBeNull();
    expect(invalid.sort()).toEqual(["context", "level", "region", "revision", "snapshot", "sport"]);
  });

  it("limits the length of lists and removes duplicates", () => {
    const { values, invalid } = parseParams(SCHEMA, new URLSearchParams("sport=s104,s103,s102,s101,s101"));
    expect(values.sport).toEqual(["s101", "s102", "s103"]);
    expect(invalid).toEqual(["sport"]);
  });

  it("never writes defaults and writes lists sorted, comma separated", () => {
    const sp = serializeParams(SCHEMA, {
      snapshot: null,
      revision: null,
      level: "district",
      sport: ["s205", "s101"],
      region: null,
      context: false,
    });
    expect(sp.toString()).toBe("sport=s101%2Cs205");
    expect(
      toSearch(SCHEMA, {
        level: "municipality",
        context: true,
        revision: "r-0123456789ab",
        snapshot: "2022-04",
        sport: [],
        region: "PDV",
      }),
    ).toBe("?snapshot=2022-04&revision=r-0123456789ab&level=municipality&region=PDV&context=true");
    expect(toSearch(SCHEMA, {})).toBe("");
  });

  it("round-trips: what is written is read back unchanged", () => {
    const values = {
      snapshot: "2025-01",
      revision: "r-aaaaaaaaaaaa",
      level: "municipality",
      sport: ["s101", "s160"],
      region: "BGS04",
      context: true,
    };
    expect(parseParams(SCHEMA, serializeParams(SCHEMA, values)).values).toEqual(values);
  });

  it("drops identifiers that do not exist in the data and names the parameter", () => {
    const known = { sport: new Set(["s101"]), region: new Set(["SOF"]), snapshot: new Set(["2026-09-25"]) };
    const { values, invalid } = checkMembership(
      { sport: ["s101", "s999"], region: "XXX", snapshot: "2026-09-25" },
      known,
    );
    expect(values).toEqual({ sport: ["s101"], region: null, snapshot: "2026-09-25" });
    expect(invalid.sort()).toEqual(["region", "sport"]);
    // while the reference list is still loading nothing is judged
    expect(checkMembership({ sport: ["s999"] }, { sport: undefined }).invalid).toEqual([]);
  });

  it("carries only the compatible filters to another page", () => {
    expect(
      carry({ snapshot: "2022-04", revision: "", sport: ["s205", "s101"], q: "secret text" }, [
        "snapshot",
        "revision",
        "sport",
      ]),
    ).toBe("?snapshot=2022-04&sport=s101%2Cs205");
    expect(carry({}, ["snapshot"])).toBe("");
  });
});
