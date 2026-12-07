/** Short aliases for the generated OpenAPI types. */
import type { components } from "./schema";

type S = components["schemas"];
export type Capabilities = S["Capabilities"];
export type StatusOut = S["StatusOut"];
export type MetadataOut = S["MetadataOut"];
export type SnapshotsOut = S["SnapshotsOut"];
export type SnapshotRow = S["SnapshotRow"];
export type SnapshotRef = S["SnapshotRef"];
export type DimensionsOut = S["DimensionsOut"];
export type OverviewOut = S["OverviewOut"];
export type RegionsOut = S["RegionsOut"];
export type RegionRow = S["RegionRow"];
export type RegionProfileOut = S["RegionProfileOut"];
export type HistoryOut = S["HistoryOut"];
export type HistoryData = S["HistoryData"];
export type Series = S["Series"];
export type Point = S["Point"];
export type TransitionOut = S["TransitionOut"];
export type TransitionData = S["TransitionData"];
export type TransitionsConsecutiveOut = S["TransitionsConsecutiveOut"];
export type EventsOut = S["EventsOut"];
export type CompareOut = S["CompareOut"];
export type CompareRow = S["CompareRow"];
export type CategoryListOut = S["CategoryListOut"];
export type CategoryRow = S["CategoryRow"];
export type CategoryProfileOut = S["CategoryProfileOut"];
export type ClubsOut = S["ClubsOut"];
export type ApiWarning = S["Warning"];
export type Source = S["Source"];
export type RankRow = S["RankRow"];
export type GapInterval = S["GapInterval"];
export type RunOut = S["RunOut"];

export interface GeoFeature {
  type: "Feature";
  properties: { code: string; name: string };
  geometry: { type: string; coordinates: unknown };
}
export interface GeoCollection {
  type: "FeatureCollection";
  features: GeoFeature[];
}
export type Level = "district" | "municipality";
export type Metric = "registrations" | "entities" | "diversity" | "reach_municipalities" | "reach_districts";
