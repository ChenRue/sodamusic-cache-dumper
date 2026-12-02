<script setup lang="ts">
import { computed } from "vue";
import Select from "@/components/ui/Select.vue";
import { formatBytes, formatDuration } from "@/lib/format";
import { ALLOWED_FORMATS, EXPORT_FORMAT_LABELS } from "@/lib/constants";
import type { SourceRow } from "@/lib/api";

const props = defineProps<{
  row: SourceRow;
  disabled: boolean;
  mp3TranscoderFound: boolean;
  defaultFormat: string;
}>();

const emit = defineEmits<{
  toggle: [checked: boolean];
  versionChange: [cacheUuid: string];
  formatChange: [format: string];
}>();

const candidates = computed(() => {
  if (props.row.cachedCandidates?.length) return props.row.cachedCandidates;
  if (!props.row.cacheUuid) return [];
  return [
    {
      cacheUuid: props.row.cacheUuid,
      quality: props.row.quality,
      bitrate: props.row.bitrate,
      extension: props.row.extension,
      codecType: props.row.codecType,
      sourceSize: props.row.sourceSize,
      encrypted: props.row.encrypted,
    },
  ];
});

const warning = computed(() =>
  props.row.uncachedBest
    ? `索引有 ${props.row.uncachedBest.quality}${
        props.row.uncachedBest.codecType ? `/${props.row.uncachedBest.codecType}` : ""
      } 未缓存`
    : ""
);

const duration = computed(() => formatDuration(props.row.durationMs));

function needsTranscoder(fmt: string) {
  return (fmt === "mp3" || fmt === "flac") && !props.mp3TranscoderFound;
}
</script>

<template>
  <li class="flex items-start gap-3 p-3" :class="row.selected ? 'bg-emerald-50/30' : ''">
    <input
      type="checkbox"
      :checked="row.selected && !!row.cacheUuid"
      :disabled="disabled"
      class="mt-1 h-4 w-4 rounded border-zinc-300 text-emerald-600 focus:ring-emerald-500/20 disabled:opacity-40"
      @change="emit('toggle', ($event.target as HTMLInputElement).checked)"
    />
    <div class="min-w-0 flex-1">
      <p class="truncate font-medium text-zinc-900">{{ row.title || "Unknown Track" }}</p>
      <p class="truncate text-xs text-zinc-500">
        {{ row.artists || "Unknown Artist" }}
        {{ duration ? ` · ${duration}` : "" }}
      </p>
      <p v-if="warning" class="mt-0.5 text-xs text-amber-600">{{ warning }}</p>
    </div>
    <div class="flex flex-col items-end gap-1 sm:flex-row sm:items-center">
      <Select
        :model-value="row.cacheUuid || ''"
        :disabled="disabled || candidates.length <= 1"
        class="w-48 text-xs"
        :title="`${row.quality} / ${row.codecType || row.extension}`"
        @update:model-value="emit('versionChange', $event)"
      >
        <option v-for="c in candidates" :key="c.cacheUuid" :value="c.cacheUuid">
          {{ `${c.quality} / ${c.codecType || c.extension}` }}
          {{ c.sourceSize ? ` · ${formatBytes(c.sourceSize)}` : "" }}
        </option>
        <option v-if="candidates.length === 0" value="">无缓存</option>
      </Select>
      <Select
        :model-value="row.format || defaultFormat"
        :disabled="disabled"
        class="w-36 text-xs"
        @update:model-value="emit('formatChange', $event)"
      >
        <option
          v-for="fmt in ALLOWED_FORMATS"
          :key="fmt"
          :value="fmt"
          :disabled="needsTranscoder(fmt)"
        >
          {{ EXPORT_FORMAT_LABELS[fmt] }}{{ needsTranscoder(fmt) ? "（需 ffmpeg）" : "" }}
        </option>
      </Select>
    </div>
  </li>
</template>
