<script setup lang="ts">
import { PhListDashes, PhMagnifyingGlass } from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";

const props = defineProps<{ showTarget: boolean }>();

const emit = defineEmits<{ toggle: [] }>();

function selectMode(targetMode: boolean, event?: KeyboardEvent) {
  if (event) {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
  }
  if (props.showTarget !== targetMode) emit("toggle");
}
</script>

<template>
  <div class="grid grid-cols-1 gap-4 sm:grid-cols-2" role="group" aria-label="操作模式">
    <Card
      role="button"
      tabindex="0"
      :aria-pressed="!showTarget"
      :class="[
        'cursor-pointer p-4 transition-colors hover:border-emerald-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/30 focus-visible:ring-offset-2',
        showTarget ? 'border-zinc-200' : 'border-emerald-200 bg-emerald-50/20',
      ]"
      @click="selectMode(false)"
      @keydown="selectMode(false, $event)"
    >
      <div class="flex items-center gap-3">
        <div
          class="flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-md)]"
          :class="showTarget ? 'bg-zinc-100 text-zinc-700' : 'bg-emerald-100 text-emerald-600'"
        >
          <PhListDashes weight="bold" :size="20" />
        </div>
        <div>
          <h3 class="font-semibold text-zinc-900">浏览全部缓存</h3>
          <p class="text-xs text-zinc-500">查看并选择要导出的歌曲</p>
        </div>
      </div>
    </Card>

    <Card
      role="button"
      tabindex="0"
      :aria-pressed="showTarget"
      :class="[
        'cursor-pointer p-4 transition-colors hover:border-emerald-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/30 focus-visible:ring-offset-2',
        showTarget ? 'border-emerald-200 bg-emerald-50/20' : 'border-zinc-200',
      ]"
      @click="selectMode(true)"
      @keydown="selectMode(true, $event)"
    >
      <div class="flex items-center gap-3">
        <div
          class="flex h-10 w-10 shrink-0 items-center justify-center rounded-[var(--radius-md)]"
          :class="showTarget ? 'bg-emerald-100 text-emerald-600' : 'bg-zinc-100 text-zinc-700'"
        >
          <PhMagnifyingGlass weight="bold" :size="20" />
        </div>
        <div>
          <h3 class="font-semibold text-zinc-900">搜索指定歌曲</h3>
          <p class="text-xs text-zinc-500">等待缓存出现后导出目标歌曲</p>
        </div>
      </div>
    </Card>
  </div>
</template>
