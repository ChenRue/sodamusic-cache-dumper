<script setup lang="ts">
import { computed } from "vue";
import { PhCheckCircle, PhFolderOpen, PhWarningCircle } from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";
import Badge from "@/components/ui/Badge.vue";
import Button from "@/components/ui/Button.vue";
import type { PreflightStatusPayload } from "@/lib/api";

const props = defineProps<{
  data: PreflightStatusPayload | null;
  loading: boolean;
}>();

const emit = defineEmits<{ openOutput: [] }>();

const ready = computed(() => props.data?.ready ?? false);
const scanning = computed(() => props.data?.sources?.scanning ?? false);
const exportable = computed(() => props.data?.sources?.exportable ?? 0);
const outputDir = computed(() => props.data?.outputDir ?? "");
const firstError = computed(
  () => props.data?.errors?.[0] || props.data?.warnings?.[0] || ""
);
const failedCheck = computed(() => props.data?.checks?.find((c) => !c.ok));

const title = computed(() =>
  props.loading ? "正在检测环境…" : ready.value ? "已就绪" : "未就绪"
);

const description = computed(() => {
  if (props.loading) return "正在校验缓存目录与解密模块。";
  if (ready.value) {
    return scanning.value
      ? "环境可用，正在后台统计本地缓存歌曲…"
      : `检测到 ${exportable.value} 首可导出歌曲。`;
  }
  return firstError.value || failedCheck.value?.detail || "请检查环境依赖是否安装完整。";
});
</script>

<template>
  <Card class="p-6">
    <div class="flex items-start gap-4">
      <div
        class="flex h-12 w-12 shrink-0 items-center justify-center rounded-[var(--radius-md)]"
        :class="ready ? 'bg-emerald-50 text-emerald-600' : 'bg-amber-50 text-amber-600'"
      >
        <PhCheckCircle v-if="ready" weight="fill" :size="26" />
        <PhWarningCircle v-else weight="fill" :size="26" />
      </div>
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-lg font-semibold text-zinc-900">{{ title }}</h2>
          <Badge :tone="ready ? 'success' : loading ? 'neutral' : 'warning'">
            {{ loading ? "检测中" : ready ? (scanning ? "统计缓存" : "可导出") : "需处理" }}
          </Badge>
        </div>
        <p class="mt-1 text-sm text-zinc-500">{{ description }}</p>
        <div v-if="outputDir" class="mt-3 flex items-center gap-2">
          <Button variant="ghost" size="sm" @click="emit('openOutput')">
            <PhFolderOpen :size="16" />
            打开输出目录
          </Button>
          <span class="truncate text-xs text-zinc-400" :title="outputDir">
            {{ outputDir }}
          </span>
        </div>
      </div>
    </div>
  </Card>
</template>
