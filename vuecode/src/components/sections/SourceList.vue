<script setup lang="ts">
import { computed, ref } from "vue";
import {
  PhCaretDown,
  PhCaretUp,
  PhChecks,
  PhInfo,
  PhMagnifyingGlass,
  PhX,
} from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";
import Button from "@/components/ui/Button.vue";
import Input from "@/components/ui/Input.vue";
import Select from "@/components/ui/Select.vue";
import EmptyState from "@/components/EmptyState.vue";
import Collapsible from "@/components/ui/Collapsible.vue";
import SourceItem from "@/components/sections/SourceItem.vue";
import { normalizeText } from "@/lib/constants";
import type { SourceFilter, SourceState } from "@/composables/useSources";

const props = defineProps<{
  state: SourceState;
  mp3TranscoderFound: boolean;
  jobRunning: boolean;
  defaultFormat: string;
}>();

const expanded = ref(true);

const qualityOptions = computed(() => {
  const qualities = Array.from(
    new Set(props.state.rows.map((row) => normalizeText(row.quality || "unknown")))
  ).sort();
  return [
    { value: "all", label: "全部质量" },
    ...qualities.map((q) => ({ value: q, label: q === "unknown" ? "未知" : q })),
  ];
});

const sortValue = computed({
  get: () => props.state.filter.sort,
  set: (value: string) => props.state.setFilter({ sort: value as SourceFilter["sort"] }),
});
</script>

<template>
  <Card class="p-5">
    <button
      :aria-expanded="expanded"
      class="flex w-full items-center justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/30 focus-visible:ring-offset-2"
      @click="expanded = !expanded"
    >
      <div class="text-left">
        <h3 class="font-semibold text-zinc-900">已选择 {{ state.selected }} 首</h3>
        <p class="text-sm text-zinc-500">
          共 {{ state.exportable }} 首可导出{{ state.selected === 0 ? "，未选择时将导出全部" : "" }}
        </p>
      </div>
      <div>
        <PhCaretUp v-if="expanded" :size="18" class="text-zinc-400" />
        <PhCaretDown v-else :size="18" class="text-zinc-400" />
      </div>
    </button>

    <Collapsible :open="expanded">
      <div class="mt-4 border-t border-zinc-100 pt-4">
        <div class="flex flex-col gap-3 sm:flex-row">
          <div class="relative flex-1">
            <PhMagnifyingGlass
              class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400"
              :size="18"
            />
            <Input
              class="pl-9"
              placeholder="搜索歌曲或艺人"
              :model-value="state.filter.search"
              @update:model-value="state.setFilter({ search: $event })"
            />
          </div>
          <Select
            :model-value="state.filter.quality"
            class="w-full sm:w-36"
            @update:model-value="state.setFilter({ quality: $event })"
          >
            <option v-for="opt in qualityOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </option>
          </Select>
          <Select v-model="sortValue" class="w-full sm:w-36">
            <option value="artist">艺人排序</option>
            <option value="title">歌曲排序</option>
            <option value="quality">质量优先</option>
            <option value="size">大小优先</option>
          </Select>
          <div class="flex gap-2">
            <Button
              variant="secondary"
              size="sm"
              @click="state.setRowsByPredicate((row) => Boolean(row.cacheUuid), true)"
            >
              <PhChecks :size="16" />
              全选
            </Button>
            <Button
              variant="ghost"
              size="sm"
              @click="state.setRowsByPredicate(() => true, false)"
            >
              <PhX :size="16" />
              取消
            </Button>
          </div>
        </div>

        <div class="mt-2 flex items-start gap-1.5 text-xs text-zinc-500">
          <PhInfo :size="14" class="mt-0.5 shrink-0" />
          <span>每首歌可单独选择缓存版本或导出格式；留空则使用上方全局设置。</span>
        </div>

        <div class="mt-3 max-h-80 overflow-auto rounded-[var(--radius-md)] border border-zinc-100">
          <div v-if="state.loading" class="space-y-2 p-4">
            <div
              v-for="i in 5"
              :key="i"
              class="h-12 animate-pulse rounded-lg bg-zinc-100"
            />
          </div>
          <EmptyState v-else-if="state.error" title="扫描失败" :description="state.error" />
          <EmptyState
            v-else-if="state.filtered.length === 0"
            title="没有匹配结果"
            description="调整搜索或筛选条件后再试。"
          />
          <ul v-else class="divide-y divide-zinc-100">
            <SourceItem
              v-for="{ row, index } in state.filtered"
              :key="`${row.trackId}-${index}`"
              :row="row"
              :disabled="!row.cacheUuid || jobRunning"
              :mp3-transcoder-found="mp3TranscoderFound"
              :default-format="defaultFormat"
              @toggle="state.updateRow(index, { selected: $event })"
              @version-change="state.applyCandidate(index, $event)"
              @format-change="state.updateRow(index, { format: $event })"
            />
          </ul>
        </div>
      </div>
    </Collapsible>
  </Card>
</template>
