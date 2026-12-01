import { reactive } from "vue";
import { searchTargets, type TargetSummary } from "@/lib/api";

export type TargetSearchState = {
  matches: TargetSummary[];
  selectedTrackId: string;
  loading: boolean;
  error: string | null;
  hint: string;
  search: (payload: {
    cacheDir: string;
    query?: string;
    artist?: string;
    target: string;
  }) => Promise<void>;
  select: (trackId: string) => void;
  reset: () => void;
};

export function useTargetSearch(): TargetSearchState {
  const matches = reactive<TargetSummary[]>([]);
  const state = {
    selectedTrackId: "",
    loading: false,
    error: null as string | null,
    hint: "",
  };

  async function search(payload: {
    cacheDir: string;
    query?: string;
    artist?: string;
    target: string;
  }) {
    if (!payload.query && !payload.artist) {
      state.hint = "先输入歌曲关键词或艺人，必要时用 trackId。";
      state.error = null;
      return;
    }
    state.loading = true;
    state.error = null;
    state.hint = "正在搜索本地索引。";
    state.selectedTrackId = "";
    try {
      const result = await searchTargets({
        ...payload,
        limit: 20,
      });
      matches.splice(0, matches.length, ...result.matches);
      if (result.matches.length === 1) {
        state.selectedTrackId = result.matches[0].trackId;
        state.hint = "已锁定唯一匹配。";
      } else if (result.matches.length > 1) {
        state.hint = "请选择一首目标歌曲，避免同名误匹配。";
      } else {
        state.hint = "没有匹配本地索引；先在官方客户端搜索或播放目标歌曲。";
      }
    } catch (err) {
      matches.splice(0, matches.length);
      state.selectedTrackId = "";
      state.error = err instanceof Error ? err.message : "搜索失败";
      state.hint = "";
    } finally {
      state.loading = false;
    }
  }

  function select(trackId: string) {
    state.selectedTrackId = trackId;
  }

  function reset() {
    matches.splice(0, matches.length);
    state.selectedTrackId = "";
    state.error = null;
    state.hint = "";
  }

  return reactive({
    matches,
    ...state,
    search,
    select,
    reset,
  }) as TargetSearchState;
}
