<script setup lang="ts">
import { ref } from "vue";
import { PhCaretDown, PhCaretUp, PhWrench } from "@phosphor-icons/vue";
import Card from "@/components/ui/Card.vue";
import Collapsible from "@/components/ui/Collapsible.vue";
import { useExportConfig } from "@/stores/exportConfig";

const expanded = ref(false);
const config = useExportConfig();
</script>

<template>
  <Card class="p-5">
    <button
      :aria-expanded="expanded"
      class="flex w-full items-center justify-between focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/30 focus-visible:ring-offset-2"
      @click="expanded = !expanded"
    >
      <div class="flex items-center gap-2">
        <PhWrench :size="18" class="text-zinc-500" />
        <span class="font-medium text-zinc-900">高级选项</span>
      </div>
      <PhCaretUp v-if="expanded" :size="18" class="text-zinc-400" />
      <PhCaretDown v-else :size="18" class="text-zinc-400" />
    </button>

    <Collapsible :open="expanded">
      <div class="mt-4 flex flex-wrap gap-4 border-t border-zinc-100 pt-4">
        <label class="flex cursor-pointer items-center gap-2 text-sm text-zinc-700">
          <input
            v-model="config.dryRun"
            type="checkbox"
            class="h-4 w-4 rounded border-zinc-300 text-emerald-600"
          />
          Dry run
        </label>
        <label class="flex cursor-pointer items-center gap-2 text-sm text-zinc-700">
          <input
            v-model="config.verifyAudio"
            type="checkbox"
            class="h-4 w-4 rounded border-zinc-300 text-emerald-600"
          />
          验证音频
        </label>
      </div>
    </Collapsible>
  </Card>
</template>
