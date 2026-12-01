<script setup lang="ts">
import type { ClassValue } from "clsx";
import { cn } from "@/lib/utils";
import { PhMusicNotesSimple } from "@phosphor-icons/vue";

const props = defineProps<{
  title: string;
  description?: string;
  class?: ClassValue;
}>();

const classes = cn(
  "flex flex-col items-center justify-center py-12 text-center",
  props.class
);
</script>

<template>
  <div :class="classes">
    <div
      class="mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-zinc-100 text-zinc-400"
    >
      <slot name="icon">
        <PhMusicNotesSimple :size="28" weight="light" />
      </slot>
    </div>
    <h4 class="text-base font-semibold text-zinc-900">{{ title }}</h4>
    <p v-if="description" class="mt-1 max-w-[40ch] text-sm text-zinc-500">
      {{ description }}
    </p>
    <div v-if="$slots.action" class="mt-4">
      <slot name="action" />
    </div>
  </div>
</template>
