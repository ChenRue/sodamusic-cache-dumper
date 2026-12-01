<script setup lang="ts">
import { computed } from "vue";
import { PhCheckCircle, PhFolderOpen } from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";
import Button from "@/components/ui/Button.vue";
import Input from "@/components/ui/Input.vue";
import { useExportConfig } from "@/stores/exportConfig";
import {
  ALLOWED_FORMATS,
  DEFAULT_MP3_BITRATE,
  EXPORT_FORMAT_DESCRIPTIONS,
  EXPORT_FORMAT_LABELS,
} from "@/lib/constants";
import { openPath } from "@/lib/api";

const props = defineProps<{
  mp3TranscoderFound: boolean;
  outputDir: string;
  exportable: number;
  selected: number;
  ready: boolean;
  jobRunning: boolean;
}>();

const emit = defineEmits<{ export: [] }>();

const config = useExportConfig();

const exportLabel = computed(() =>
  props.selected > 0 ? `导出已选 ${props.selected} 首` : `导出全部 ${props.exportable} 首`
);

const bitrate = computed({
  get: () => config.mp3Bitrate,
  set: (value: string) => {
    config.mp3Bitrate = Number(value) || DEFAULT_MP3_BITRATE;
  },
});

function isDisabled(fmt: (typeof ALLOWED_FORMATS)[number]) {
  return (fmt === "mp3" || fmt === "flac") && !props.mp3TranscoderFound;
}
</script>

<template>
  <Card class="p-5">
    <div class="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
      <div class="flex-1 space-y-4">
        <div>
          <label class="mb-2 block text-xs font-medium text-zinc-600">导出格式</label>
          <div class="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <button
              v-for="fmt in ALLOWED_FORMATS"
              :key="fmt"
              type="button"
              :disabled="isDisabled(fmt)"
              class="relative rounded-[var(--radius-md)] border p-3 text-left transition-colors"
              :class="
                config.outputFormat === fmt
                  ? 'border-emerald-500 bg-emerald-50/40'
                  : isDisabled(fmt)
                    ? 'border-zinc-100 bg-zinc-50 opacity-60 cursor-not-allowed'
                    : 'border-zinc-200 bg-white hover:border-zinc-300'
              "
              @click="config.outputFormat = fmt"
            >
              <div class="flex items-start justify-between">
                <span class="font-semibold text-zinc-900">{{ EXPORT_FORMAT_LABELS[fmt] }}</span>
                <PhCheckCircle
                  v-if="config.outputFormat === fmt"
                  weight="fill"
                  :size="16"
                  class="text-emerald-600"
                />
              </div>
              <p class="mt-1 text-xs text-zinc-500">{{ EXPORT_FORMAT_DESCRIPTIONS[fmt] }}</p>
              <p v-if="isDisabled(fmt)" class="mt-1 text-xs text-amber-600">
                需要安装 ffmpeg
              </p>
            </button>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-4 text-sm">
          <div v-if="config.outputFormat === 'mp3'" class="flex items-center gap-2">
            <label class="text-xs font-medium text-zinc-600">MP3 码率</label>
            <Input
              v-model="bitrate"
              type="number"
              :min="64"
              :max="320"
              :step="32"
              class="w-20"
            />
            <span class="text-xs text-zinc-400">kbps</span>
          </div>

          <label class="flex cursor-pointer items-center gap-2 text-zinc-700">
            <input
              v-model="config.requireOutputMatch"
              type="checkbox"
              class="h-4 w-4 rounded border-zinc-300 text-emerald-600"
            />
            输出匹配
          </label>

          <label class="flex cursor-pointer items-center gap-2 text-zinc-700">
            <input
              v-model="config.overwrite"
              type="checkbox"
              class="h-4 w-4 rounded border-zinc-300 text-emerald-600"
            />
            覆盖已有文件
          </label>
        </div>
      </div>

      <div class="flex flex-col items-start gap-3 lg:items-end lg:pt-6">
        <Button v-if="outputDir" variant="ghost" size="sm" @click="openPath(outputDir, true)">
          <PhFolderOpen :size="16" />
          <span class="max-w-[16rem] truncate" :title="outputDir">{{ outputDir }}</span>
        </Button>
        <Button
          variant="primary"
          size="md"
          class="min-w-[10rem]"
          :disabled="!ready || jobRunning || exportable === 0"
          :is-loading="jobRunning"
          @click="emit('export')"
        >
          {{ jobRunning ? "任务运行中" : exportLabel }}
        </Button>
      </div>
    </div>
  </Card>
</template>
