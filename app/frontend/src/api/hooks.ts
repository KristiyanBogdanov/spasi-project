// TanStack Query hooks; query keys include v and b (spec §10.2).
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { getJson, type Params } from './client';

export interface Overview {
  v: string; b: string; clubs: number; clubs_b: number; sports: number; sports_b: number; federations: number; federations_b: number;
  municipalities_with_club: number; municipalities_with_club_b: number; legal_entities: number;
}
export interface MapUnit { code: string; name: string; district: string | null; clubs: number; clubs_b: number; sports?: number; clubs_all?: number }
export interface MapData { v: string; b: string; level: 'm' | 'd'; sport: string | null; units: MapUnit[] }
export interface SeriesPoint { label: string; clubs: number }
export interface Place {
  v: string; b: string; code: string; name: string; kind: 'municipality' | 'district';
  clubs: number; clubs_b: number; sports: number; sports_b: number; rank: number; rank_of: number;
  district?: { code: string; name: string };
  district_totals?: { code: string; name: string; clubs: number; clubs_b: number; sports: number };
  municipalities_count?: number;
  national: { clubs: number; clubs_b: number; sports: number };
  by_sport: { slug: string; clubs: number; clubs_b: number }[];
  series: SeriesPoint[];
}
export interface ClubItem { name: string; sport: string | null; federation: string | null; settlement: string | null; municipality: string | null; registration_month: string | null }
export interface ClubList { v: string; total: number; items: ClubItem[] }
export interface SportRow { slug: string; name: string; short: string; clubs: number; clubs_b: number; municipalities_with_club: number | null; municipalities_with_club_b: number | null }
export interface SportsData { v: string; b: string; kind: string; items: SportRow[] }
export interface Heatmap { v: string; sports: string[]; sport_names: { slug: string; name: string; short: string }[]; rows: { district: string; name: string; clubs: number; values: number[] }[] }
export interface SportProfileData {
  v: string; b: string; slug: string; name: string; short: string; federations: { name: string; clubs: number }[];
  clubs: number; clubs_b: number; municipalities_with_club: number; municipalities_with_club_b: number;
  districts_with_club: number; districts_with_club_b: number; share: number;
  by_municipality: { code: string; clubs: number; clubs_b: number }[];
  by_district: { code: string; clubs: number; clubs_b: number }[];
  series: SeriesPoint[];
}
export interface TrendsData { v: string; b: string; series: { label: string; as_of: string; clubs: number; added: number | null; removed: number | null }[]; window: { added: number; removed: number } }
export interface DeletionsData {
  v: string; by: string; keys: { key: string; label: string; name: string }[];
  years: { year: number; total: number; values: number[]; partial_until?: string }[]; without_date: number;
}

function q<T>(key: unknown[], path: string, params: Params, enabled = true) {
  return useQuery({ queryKey: [path, ...key], queryFn: () => getJson<T>(path, params), enabled, placeholderData: keepPreviousData });
}

export const useOverview = (v: string, b: string) => q<Overview>([v, b], 'overview', { v, b });
export const useMapData = (v: string, b: string, level: string, sport: string) =>
  q<MapData>([v, b, level, sport], 'map', { v, b, level, sport: sport || undefined });
export const usePlace = (code: string, v: string, b: string, enabled = true) => q<Place>([code, v, b], `places/${code}`, { v, b }, enabled && !!code);
export const usePlaceClubs = (code: string, v: string, sport: string, query: string, limit: number) =>
  q<ClubList>([code, v, sport, query, limit], `places/${code}/clubs`, { v, sport: sport || undefined, q: query || undefined, limit });
export const useSports = (v: string, b: string, kind: string) => q<SportsData>([v, b, kind], 'sports', { v, b, kind });
export const useHeatmap = (v: string, enabled = true) => q<Heatmap>([v], 'sports/heatmap', { v }, enabled);
export const useSport = (slug: string, v: string, b: string) => q<SportProfileData>([slug, v, b], `sports/${slug}`, { v, b });
export const useSportClubs = (slug: string, v: string, district: string, limit: number) =>
  q<ClubList>([slug, v, district, limit], `sports/${slug}/clubs`, { v, district: district || undefined, limit });
export const useTrends = (v: string, b: string) => q<TrendsData>([v, b], 'trends', { v, b });
export const useDeletions = (v: string, by: string) => q<DeletionsData>([v, by], 'deletions', { v, by });

export function useGeo(name: 'municipalities' | 'districts') {
  return useQuery({ queryKey: ['geo', name], queryFn: () => getJson<GeoJSON>(`geo/${name}`), staleTime: Infinity });
}
export interface GeoJSON { type: 'FeatureCollection'; features: { type: 'Feature'; properties: { code: string; name: string; district?: string }; geometry: unknown }[] }
