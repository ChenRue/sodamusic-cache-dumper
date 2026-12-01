import { computed, reactive, ref } from "vue";
import {
  scanSources,
  type SourceCandidate,
  type SourceRow,
  type SourcesResponse,
} from "@/lib/api";
import {
  compareText,
  normalizeText,
  qualityScore,
} from "@/lib/constants";

export type SourceFilter = {
  search: string;
  quality: string;
  sourceFormat: string;
  selected: "all" | "selected" | "unselected" | "exportable" | "uncached";
  sort: "artist" | "title" | "quality" | "size";
};

export type SourceState = {
  rows: SourceRow[];
  filtered: { row: SourceRow; index: number }[];
  filter: SourceFilter;
  loading: boolean;
  error: string | null;
  refetch: (cacheDir: string) => Promise<void>;
  setFilter: (patch: Partial<SourceFilter>) => void;
  updateRow: (index: number, patch: Partial<SourceRow>) => void;
  applyCandidate: (index: number, cacheUuid: string) => void;
  setRowsByPredicate: (
    predicate: (row: SourceRow, index: number) => boolean,
    selected: boolean
  ) => void;
  applyPreferredVersion: (version: string, indexes: Set<number>) => void;
  total: number;
  exportable: number;
  selected: number;
  uncached: number;
};

function sourceFormatKey(row: SourceRow): string {
  const extension = normalizeText(row.extension || "source");
  const codec = normalizeText(row.codecType);
  return codec ? `${extension}/${codec}` : extension;
}

function sourceQualityKey(row: SourceRow): string {
  return normalizeText(row.quality || "unknown");
}

function sourceSearchText(row: SourceRow): string {
  const uncached = row.uncachedBest
    ? `索引有 ${row.uncachedBest.quality}${
        row.uncachedBest.codecType
          ? `/${row.uncachedBest.codecType}`
          : ""
      } 未缓存`
    : "";
  return [
    row.title,
    row.artists,
    row.album,
    row.quality,
    row.extension,
    row.codecType,
    uncached,
  ]
    .map(normalizeText)
    .join(" ");
}

function applyCandidateToRow(
  row: SourceRow,
  candidate: SourceCandidate | undefined
): SourceRow {
  if (!candidate || candidate.cacheUuid === row.cacheUuid) return row;
  return {
    ...row,
    cacheUuid: candidate.cacheUuid,
    quality: candidate.quality,
    bitrate: candidate.bitrate,
    extension: candidate.extension,
    codecType: candidate.codecType,
    sourceSize: candidate.sourceSize,
    encrypted: candidate.encrypted,
  };
}

export function useSources(): SourceState {
  const response = ref<SourcesResponse | null>(null);
  const rows = ref<SourceRow[]>([]);
  const loading = ref(false);
  const error = ref<string | null>(null);
  const filter = reactive<SourceFilter>({
    search: "",
    quality: "all",
    sourceFormat: "all",
    selected: "all",
    sort: "artist",
  });

  async function refetch(cacheDir: string) {
    try {
      loading.value = true;
      const payload = await scanSources(cacheDir);
      response.value = payload;
      rows.value = payload.rows.map((row) => ({
        ...row,
        selected: false,
        format: row.format || "",
      }));
      error.value = null;
    } catch (err) {
      error.value = err instanceof Error ? err.message : "扫描失败";
    } finally {
      loading.value = false;
    }
  }

  function setFilter(patch: Partial<SourceFilter>) {
    Object.assign(filter, patch);
  }

  function updateRow(index: number, patch: Partial<SourceRow>) {
    const row = rows.value[index];
    if (!row) return;
    rows.value[index] = { ...row, ...patch };
  }

  function applyCandidate(index: number, cacheUuid: string) {
    const row = rows.value[index];
    if (!row) return;
    const candidate = row.cachedCandidates?.find((c) => c.cacheUuid === cacheUuid);
    rows.value[index] = applyCandidateToRow(row, candidate);
  }

  function setRowsByPredicate(
    predicate: (row: SourceRow, index: number) => boolean,
    selected: boolean
  ) {
    rows.value = rows.value.map((row, index) =>
      predicate(row, index)
        ? { ...row, selected: Boolean(selected && row.cacheUuid) }
        : row
    );
  }

  function applyPreferredVersion(version: string, indexes: Set<number>) {
    const [quality, codec] = version.split("/");
    rows.value = rows.value.map((row, index) => {
      if (!indexes.has(index) || !row.cachedCandidates) return row;
      const candidate = row.cachedCandidates.find(
        (c) =>
          normalizeText(c.quality) === normalizeText(quality) &&
          normalizeText(c.codecType || c.extension) === normalizeText(codec)
      );
      return applyCandidateToRow(row, candidate);
    });
  }

  const filtered = computed(() => {
    const query = normalizeText(filter.search);
    const entries = rows.value
      .map((row, index) => ({ row, index }))
      .filter(({ row }) => {
        if (query && !sourceSearchText(row).includes(query)) return false;
        if (filter.quality !== "all" && sourceQualityKey(row) !== filter.quality)
          return false;
        if (
          filter.sourceFormat !== "all" &&
          sourceFormatKey(row) !== filter.sourceFormat
        )
          return false;
        if (filter.selected === "selected" && !(row.selected && row.cacheUuid))
          return false;
        if (filter.selected === "unselected" && row.selected && row.cacheUuid)
          return false;
        if (filter.selected === "exportable" && !row.cacheUuid) return false;
        if (filter.selected === "uncached" && !row.uncachedBest) return false;
        return true;
      });

    entries.sort((left, right) => {
      const a = left.row;
      const b = right.row;
      if (filter.sort === "title") {
        return compareText(a.title, b.title) || compareText(a.artists, b.artists);
      }
      if (filter.sort === "quality") {
        return (
          qualityScore(b.quality) - qualityScore(a.quality) ||
          Number(b.bitrate || 0) - Number(a.bitrate || 0) ||
          Number(b.sourceSize || 0) - Number(a.sourceSize || 0) ||
          compareText(a.artists, b.artists)
        );
      }
      if (filter.sort === "size") {
        return (
          Number(b.sourceSize || 0) - Number(a.sourceSize || 0) ||
          Number(b.bitrate || 0) - Number(a.bitrate || 0) ||
          compareText(a.artists, b.artists)
        );
      }
      return compareText(a.artists, b.artists) || compareText(a.title, b.title);
    });

    return entries;
  });

  const selected = computed(
    () => rows.value.filter((row) => row.selected && row.cacheUuid).length
  );

  return reactive({
    rows,
    filtered,
    filter,
    loading,
    error,
    refetch,
    setFilter,
    updateRow,
    applyCandidate,
    setRowsByPredicate,
    applyPreferredVersion,
    total: computed(() => response.value?.total ?? 0),
    exportable: computed(() => response.value?.exportable ?? 0),
    selected,
    uncached: computed(() => response.value?.uncachedHigher ?? 0),
  }) as SourceState;
}
