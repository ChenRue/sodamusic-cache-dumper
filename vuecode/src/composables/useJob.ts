import { onBeforeUnmount, reactive, watch } from "vue";
import { getJob, type JobSnapshot } from "@/lib/api";

export type JobState = {
  job: JobSnapshot | null;
  loading: boolean;
  error: string | null;
  start: (snapshot: JobSnapshot) => void;
  clear: () => void;
};

export function useJob(pollInterval = 1200): JobState {
  const state = reactive<JobState>({
    job: null,
    loading: false,
    error: null,
    start,
    clear,
  });

  let timer: ReturnType<typeof setInterval> | null = null;

  function start(snapshot: JobSnapshot) {
    state.job = snapshot;
    state.error = null;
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

  return state;
}
