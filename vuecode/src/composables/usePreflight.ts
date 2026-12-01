import { onBeforeUnmount, onMounted, reactive } from "vue";
import { getPreflightStatus, type PreflightStatusPayload } from "@/lib/api";

export type PreflightState = {
  data: PreflightStatusPayload | null;
  loading: boolean;
  error: string | null;
  refetch: (force?: boolean) => Promise<void>;
};

export function usePreflight(pollInterval = 5000): PreflightState {
  const state = reactive<PreflightState>({
    data: null,
    loading: true,
    error: null,
    refetch,
  });

  let timer: ReturnType<typeof setInterval> | null = null;

  async function refetch(force = false) {
    try {
      state.loading = true;
      const payload = await getPreflightStatus(force);
      state.data = payload;
      state.error = null;
    } catch (err) {
      state.error = err instanceof Error ? err.message : "预检失败";
    } finally {
      state.loading = false;
    }
  }

  function startTimer() {
    if (timer) return;
    timer = setInterval(() => void refetch(), pollInterval);
  }

  function stopTimer() {
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  function handleVisibility() {
    if (document.visibilityState === "visible") {
      void refetch();
      startTimer();
    } else {
      stopTimer();
    }
  }

  onMounted(() => {
    void refetch();
    if (document.visibilityState === "visible") {
      startTimer();
    }
    document.addEventListener("visibilitychange", handleVisibility);
  });

  onBeforeUnmount(() => {
    stopTimer();
    document.removeEventListener("visibilitychange", handleVisibility);
  });

  return state;
}
