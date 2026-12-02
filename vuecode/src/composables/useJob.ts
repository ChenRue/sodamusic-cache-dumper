import { onBeforeUnmount, onMounted, reactive, watch } from "vue";
import { getJob, getLatestJob, type JobSnapshot } from "@/lib/api";

export type JobState = {
  job: JobSnapshot | null;
  loading: boolean;
  error: string | null;
  start: (snapshot: JobSnapshot) => void;
  restore: () => Promise<void>;
  clear: () => void;
};

export function useJob(pollInterval = 1200): JobState {
  const state = reactive<JobState>({
    job: null,
    loading: false,
    error: null,
    start,
    restore,
    clear,
  });

  let timer: ReturnType<typeof setInterval> | null = null;

  function start(snapshot: JobSnapshot) {
    state.job = snapshot;
    state.error = null;
  }

  async function restore() {
    // 刷新页面后从服务端取回最近一次任务，避免进度卡片凭空消失
    if (state.job) return;
    try {
      const latest = await getLatestJob();
      if (!state.job && latest.job) {
        state.job = latest.job;
      }
    } catch {
      // 恢复失败不影响正常发起新任务
    }
  }

  function clear() {
    state.job = null;
    state.loading = false;
    state.error = null;
  }

  async function poll() {
    if (!state.job || state.job.status !== "running") return;
    try {
      state.loading = true;
      state.job = await getJob(state.job.id);
    } catch (err) {
      state.error = err instanceof Error ? err.message : "任务轮询失败";
    } finally {
      state.loading = false;
    }
  }

  function stopTimer() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  watch(
    () => state.job?.status,
    (status) => {
      stopTimer();
      if (status === "running") {
        timer = setInterval(() => void poll(), pollInterval);
      }
    },
    { immediate: true }
  );

  onBeforeUnmount(stopTimer);

  onMounted(() => {
    void restore();
  });

  return state;
}
