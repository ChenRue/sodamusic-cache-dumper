<script setup lang="ts">
import type { ClassValue } from "clsx";
import { cn } from "@/lib/utils";

const props = withDefaults(
  defineProps<{
    tone?: "neutral" | "success" | "warning" | "danger";
    class?: ClassValue;
  }>(),
  { tone: "neutral" }
);

const classes = cn(
  "inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold",
  {
    "bg-zinc-100 text-zinc-700": props.tone === "neutral",
    "bg-emerald-100 text-emerald-800": props.tone === "success",
    "bg-amber-100 text-amber-800": props.tone === "warning",
    "bg-red-100 text-red-800": props.tone === "danger",
  },
  props.class
);
</script>

<template>
  <span :class="classes">
    <slot />
  </span>
</template>
