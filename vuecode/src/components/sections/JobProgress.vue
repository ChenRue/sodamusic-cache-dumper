<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import {
  PhCaretDown,
  PhCaretUp,
  PhCheckCircle,
  PhFileText,
  PhFolderOpen,
  PhXCircle,
} from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";
import Button from "@/components/ui/Button.vue";
import Badge from "@/components/ui/Badge.vue";
import Collapsible from "@/components/ui/Collapsible.vue";
import { formatElapsed, formatPercent } from "@/lib/format";
import { openPath } from "@/lib/api";
import type { JobState } from "@/composables/useJob";

const props = defineProps<{ state: JobState }>();

const logsOpen = ref(false);
const logsRef = ref<HTMLPreElement | null>(null);
const cardRef = ref<HTMLDivElement | null>(null);
const scrolled = ref(false);

const job = computed(() => props.state.job);

const elapsed = computed(() => {
  const current = job.value;
  if (!current) return "0s";
  if (current.status === "running") {
    return formatElapsed(Date.now() / 1000 - current.startedAt);
  }
  return current.finishedAt ? formatElapsed(current.finishedAt - current.startedAt) : "0s";
});

const progressScale = computed(() => {
  const metrics = job.value?.metrics;
  if (!metrics || metrics.total <= 0) return 0;
  return metrics.current / metrics.total;
});

const statusMessage = computed(() => {
  const current = job.value;
  if (!current) return "";
  if (current.status === "completed") return "任务已完成";
  if (current.status === "failed") return current.error || "任务失败";
  return current.metrics.message || "处理中";
});

async function scrollLogsToEnd() {
  await nextTick();
  if (logsRef.value) logsRef.value.scrollTop = logsRef.value.scrollHeight;
}

watch(() => job.value?.logs, () => (logsOpen.value ? scrollLogsToEnd() : undefined));

watch(logsOpen, (open) => (open ? scrollLogsToEnd() : undefined));

watch(
  () => job.value?.id,
  async (id) => {
    if (!id) {
      scrolled.value = false;
      return;
    }
    if (scrolled.value) return;
    scrolled.value = true;
    await nextTick();
    cardRef.value?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
);
</script>

<template>
  <div v-if="job" ref="cardRef" class="animate-fade-in-up">
    <Card class="p-5">
      <div class="flex items-start justify-between gap-4">
        <div>
          <div class="flex items-center gap-2">
            <h3 class="font-semibold text-zinc-900">任务进度</h3>
            <Badge v-if="job.status === 'running'" tone="success">运行中</Badge>
            <Badge v-else-if="job.status === 'completed'" tone="success">
              <PhCheckCircle weight="fill" :size="12" class="mr-1" />
              完成
            </Badge>
            <Badge v-else tone="danger">
              <PhXCircle weight="fill" :size="12" class="mr-1" />
              失败
            </Badge>
          </div>
          <p class="mt-0.5 text-sm text-zinc-500">{{ statusMessage }}</p>
        </div>
        <Button
          v-if="job.outputDir"
          variant="ghost"
          size="sm"
          @click="openPath(job.outputDir, true)"
        >
          <PhFolderOpen :size="16" />
          打开目录
        </Button>
      </div>

      <div class="mt-4">
        <div class="flex items-center justify-between text-sm">
          <span class="text-zinc-600">
            {{ formatPercent(job.metrics.current, job.metrics.total) }}
          </span>
          <span class="font-mono text-xs text-zinc-400">
            {{ job.metrics.current }} / {{ job.metrics.total }}
          </span>
        </div>
        <div
          class="mt-2 h-2 overflow-hidden rounded-full bg-zinc-100"
          role="progressbar"
          :aria-valuenow="job.metrics.current"
          aria-valuemin="0"
          :aria-valuemax="job.metrics.total"
          aria-label="导出进度"
        >
          <div
            class="h-full origin-left rounded-full bg-emerald-500 transition-transform duration-500 ease-out"
            :style="{ transform: `scaleX(${progressScale})` }"
          />
        </div>
      </div>

      <div class="mt-4 grid grid-cols-4 gap-3">
        <div class="rounded-[var(--radius-md)] bg-zinc-50 px-3 py-2 text-center">
          <p class="text-xs text-zinc-500">已导出</p>
          <p class="mt-0.5 font-mono text-sm font-semibold text-zinc-900">
            {{ job.metrics.exported }}
          </p>
        </div>
        <div class="rounded-[var(--radius-md)] bg-zinc-50 px-3 py-2 text-center">
          <p class="text-xs text-zinc-500">跳过</p>
          <p class="mt-0.5 font-mono text-sm font-semibold text-zinc-900">
            {{ job.metrics.skipped }}
          </p>
        </div>
        <div class="rounded-[var(--radius-md)] bg-zinc-50 px-3 py-2 text-center">
          <p class="text-xs text-zinc-500">总计</p>
          <p class="mt-0.5 font-mono text-sm font-semibold text-zinc-900">
            {{ job.metrics.total }}
          </p>
        </div>
        <div class="rounded-[var(--radius-md)] bg-zinc-50 px-3 py-2 text-center">
          <p class="text-xs text-zinc-500">耗时</p>
          <p class="mt-0.5 font-mono text-sm font-semibold text-zinc-900">{{ elapsed }}</p>
        </div>
      </div>

      <div class="mt-4">
        <button
          :aria-expanded="logsOpen"
          class="flex items-center gap-1 text-xs font-medium text-zinc-500 hover:text-zinc-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/30 focus-visible:ring-offset-2"
          @click="logsOpen = !logsOpen"
        >
          <PhFileText :size="14" />
          {{ logsOpen ? "隐藏日志" : "查看日志" }}
          <PhCaretUp v-if="logsOpen" :size="14" />
          <PhCaretDown v-else :size="14" />
        </button>
        <Collapsible :open="logsOpen">
          <pre
            ref="logsRef"
            role="log"
            aria-live="polite"
            class="mt-2 h-48 overflow-auto rounded-[var(--radius-md)] bg-zinc-950 p-3 font-mono text-xs leading-relaxed text-zinc-300"
            >{{ job.logs?.length ? job.logs.join("\n") : "暂无日志。" }}<span
              v-if="job.error"
              class="block text-red-400"
              >{{ job.error }}</span
            ></pre
          >
        </Collapsible>
      </div>
    </Card>
  </div>
</template>
