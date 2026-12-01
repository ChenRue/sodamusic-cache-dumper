<script setup lang="ts">
import type { ClassValue } from "clsx";
import { cn } from "@/lib/utils";

const props = defineProps<{ class?: ClassValue }>();

const classes = cn(
  "rounded-[var(--radius-md)] bg-white border border-zinc-200 shadow-sm",
  props.class
);
</script>

<template>
  <div :class="classes">
    <slot />
  </div>
</template>
