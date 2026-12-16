import { request } from "./client";

export type ProfilePoint = { r: number; y: number; evidence: string };
export type ShapeMeasurement = { value: number | null; source: string };
export type Metric =
  "heightBellyRatio" | "mouthBellyRatio" | "footBellyRatio" | "bellyPosition";

export interface Profile {
  artifactId: string | null;
  unit: "mm" | "relative";
  scaleSource: string | null;
  outerProfile: ProfilePoint[];
  sideProfile: ProfilePoint[] | null;
  innerProfile: ProfilePoint[];
  nonRotationalParts: { type: string; evidence: string }[];
  sectionModel: "rotational" | "elliptical";
  measurements: Record<string, ShapeMeasurement>;
  fingerprint: {
    values: Record<string, number>;
    labels: Record<string, string>;
  };
  correctedPreview?: string;
  sourceImage?: string;
  perspectiveCorrection?: {
    axisTiltDeg: number;
    estimatedPitchDeg: number | null;
    corrected: boolean;
    rimFraction: number;
    footFraction: number;
  };
  views?: { role: "front" | "side"; name: string; dataUrl: string }[];
  evidenceCoverage?: { photo: number; prior: number; unobserved: number };
  elapsedMs?: number;
  warnings?: string[];
}

export interface CatalogueItem {
  id: string;
  name: string;
  category: string;
  dynasty: string;
  institution?: string;
  date?: string;
  kiln?: string;
  measurementsText?: string;
  sourceUrl?: string;
  imageUrl?: string;
  modelUrl?: string;
  license?: string;
  qc: string;
  position: [number, number];
  metrics: Record<Metric, number>;
}

export interface SearchResult {
  position: [number, number];
  matches: (CatalogueItem & { similarity: number })[];
}

export interface ProfileResult {
  profile: Profile;
  diagram: { svg: string; dxf: string };
  modelUrl?: string;
  evidenceUrl?: string;
  search: SearchResult;
  item?: CatalogueItem;
}

export interface ProfileCatalogue {
  items: CatalogueItem[];
  explainedVariance: number[];
  metadata: {
    sources?: string[];
    review?: { protocol: string; completed: number };
  };
}

export interface EvolutionGroup {
  category: string;
  series: {
    dynasty: string;
    n: number;
    metrics: Partial<
      Record<
        Metric,
        { mean: number; sd: number | null; interval: [number, number] | null }
      >
    >;
  }[];
}

export interface ProfileLesson {
  id: string;
  title: string;
  type: "era" | "rank" | "compare";
  prompt: string;
  shape?: ProfilePoint[];
  ids?: string[];
  options: { label: string; value: string }[];
}

export interface Explanation {
  answer: string | null;
  facts: { metric: string; left: number; right: number | null; delta: number | null }[];
  citations: {
    number: number;
    kind: "catalogue" | "measurement" | "neighbor" | "reading";
    name: string;
    url?: string;
    date?: string;
    measurements?: string;
    excerpt?: string;
  }[];
}

export interface GeometryScore {
  method: string;
  samples: number;
  radialMaePct: number;
  bellyRatioMae: number;
  bellyRatioRelativePct?: number | null;
  rimRatioRelativePct?: number | null;
  bellyHeightErrorPp?: number | null;
  symmetryPct?: number | null;
  chamferL1: number;
  fscore1?: number | null;
  fscore2: number;
  elapsedMs: number | null;
}

interface ExperimentSample {
  label: string;
  traces: { name: string; points: ProfilePoint[] }[];
}

export interface ExperimentResult {
  geometry: GeometryScore[];
  independentGeometry?: GeometryScore[];
  byPitch?: { pitch: number; samples: number; radialMaePct: number }[];
  classification: {
    task: string;
    method: string;
    samples: number;
    accuracy: number;
    macroF1: number;
    labels: string[];
    matrix: number[][];
  }[];
  sample?: ExperimentSample;
  independentSamples?: ExperimentSample[];
  status?: { label: string; note: string }[];
}

export const getProfileCatalogue = () =>
  request<ProfileCatalogue>("/profiles/catalog");
export const getProfile = (id: string) =>
  request<ProfileResult>(`/profiles/catalog/${encodeURIComponent(id)}`);
export const getEvolution = () =>
  request<{ groups: EvolutionGroup[] }>("/profiles/evolution");
export const getProfileLessons = () =>
  request<{ items: ProfileLesson[] }>("/profiles/lessons");
export const getProfileExperiments = () =>
  request<ExperimentResult>("/profiles/experiments");
export const createProfile = (form: FormData) =>
  request<ProfileResult>("/profiles/reconstruct", {
    method: "POST",
    body: form,
  });

function post<T>(path: string, value: object) {
  return request<T>(`/profiles${path}`, {
    method: "POST",
    body: JSON.stringify(value),
  });
}

export const searchByOutline = (points: number[][]) =>
  post<SearchResult>("/search", { points });
export const explainProfiles = (ids: [string] | [string, string], question: string) =>
  post<Explanation>("/compare/explain", { ids, question });
export const gradeProfileLesson = (task: string, choices: string[]) =>
  post<{ correct: boolean; expected: string[]; note: string }>(
    "/lessons/answer",
    { task, choices },
  );
