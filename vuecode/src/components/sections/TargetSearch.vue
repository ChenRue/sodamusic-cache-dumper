<script setup lang="ts">
import { computed } from "vue";
import { PhMagnifyingGlass, PhPlayCircle } from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";
import Button from "@/components/ui/Button.vue";
import Input from "@/components/ui/Input.vue";
import Select from "@/components/ui/Select.vue";
import Badge from "@/components/ui/Badge.vue";
import { formatDuration } from "@/lib/format";
import { sortedTargetVersions, targetVersionLabel } from "@/lib/constants";
import type { TargetSearchState } from "@/composables/useTargetSearch";
import type { TargetSummary } from "@/lib/api";

const props = defineProps<{
  state: TargetSearchState;
  indexedQualities: string[];
  cacheDir: string;
  query: string;
  artist: string;
  target: string;
  timeout: number;
  jobRunning: boolean;
}>();

const emit = defineEmits<{
  "update:query": [value: string];
  "update:artist": [value: string];
  "update:target": [value: string];
  "update:timeout": [value: number];
  search: [];
  start: [];
}>();

const versionOptions = computed(() =>
  sortedTargetVersions([
    ...props.indexedQualities,
    "lossless/flac",
    "hi_res/aac",
    "spatial/aac",
    "highest/aac",
    "higher/aac",
    "medium/aac",
  ]).map((value) => ({ value, label: targetVersionLabel(value) }))
);

const timeoutValue = computed({
  get: () => String(props.timeout),
  set: (value: string) => emit("update:timeout", Number(value)),
});

function matchStatus(match: TargetSummary) {
  if (match.targetCached) return { label: "已缓存", tone: "success" as const };
  if (match.targetIndexed) return { label: "索引有", tone: "warning" as const };
  return { label: "未见目标品质", tone: "neutral" as const };
}
</script>

<template>
  <div class="animate-fade-in-up">
    <Card class="p-5">
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label class="mb-1.5 block text-xs font-medium text-zinc-600">歌曲关键词</label>
          <Input
            placeholder="歌名 / trackId"
            :model-value="query"
            @update:model-value="emit('update:query', $event)"
            @keydown.enter="emit('search')"
          />
        </div>
        <div>
          <label class="mb-1.5 block text-xs font-medium text-zinc-600">艺人（可选）</label>
          <Input
            placeholder="艺人名"
            :model-value="artist"
            @update:model-value="emit('update:artist', $event)"
            @keydown.enter="emit('search')"
          />
        </div>
        <div>
          <label class="mb-1.5 block text-xs font-medium text-zinc-600">目标版本</label>
          <Select
            :model-value="target"
            @update:model-value="emit('update:target', $event)"
          >
            <option v-for="opt in versionOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </Select>
        </div>
        <div>
          <label class="mb-1.5 block text-xs font-medium text-zinc-600">等待超时</label>
          <Select v-model="timeoutValue">
            <option value="0">一直等待</option>
            <option value="60">1 分钟</option>
            <option value="300">5 分钟</option>
            <option value="900">15 分钟</option>
          </Select>
        </div>
      </div>

      <div class="mt-4 flex flex-wrap items-center gap-2">
        <Button
          variant="secondary"
          :disabled="state.loading || jobRunning || !cacheDir"
          :is-loading="state.loading"
          @click="emit('search')"
        >
          <PhMagnifyingGlass :size="18" />
          搜索匹配
        </Button>
        <Button
          variant="primary"
          :disabled="jobRunning || !state.selectedTrackId || !cacheDir"
          @click="emit('start')"
        >
          <PhPlayCircle weight="fill" :size="18" />
          等待并导出
        </Button>
        <span v-if="state.hint" class="text-xs text-zinc-500">{{ state.hint }}</span>
      </div>

      <p v-if="state.error" class="mt-3 text-sm text-red-600">{{ state.error }}</p>

      <div v-if="state.matches.length > 0" class="mt-4 space-y-2 animate-fade-in-up">
        <p class="text-xs font-medium text-zinc-500">匹配到 {{ state.matches.length }} 首</p>
        <button
          v-for="match in state.matches"
          :key="match.trackId"
          class="w-full rounded-[var(--radius-md)] border p-3 text-left transition-colors"
          :class="
            state.selectedTrackId === match.trackId
              ? 'border-emerald-400 bg-emerald-50/50'
              : 'border-zinc-200 bg-white hover:border-zinc-300'
          "
          @click="state.select(match.trackId)"
        >
          <div class="flex items-start justify-between gap-3">
            <div class="min-w-0">
              <p class="truncate font-medium text-zinc-900">
                {{ match.artists || "Unknown Artist" }} - {{ match.title || match.trackId }}
              </p>
              <p class="text-xs text-zinc-500">
                {{ match.trackId
                }}{{ formatDuration(match.durationMs) ? ` · ${formatDuration(match.durationMs)}` : "" }}
              </p>
            </div>
            <Badge :tone="matchStatus(match).tone">{{ matchStatus(match).label }}</Badge>
          </div>
          <p class="mt-1.5 truncate text-xs text-zinc-400">
            索引: {{ (match.indexedLabels || []).join(", ") || "none" }} · 缓存:
            {{ (match.cachedLabels || []).join(", ") || "none" }}
          </p>
        </button>
      </div>
    </Card>
  </div>
</template>
