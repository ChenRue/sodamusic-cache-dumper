<script setup lang="ts">
import { computed } from "vue";
import type { ClassValue } from "clsx";
import { cn } from "@/lib/utils";

const props = defineProps<{ open: boolean; class?: ClassValue }>();

const classes = computed(() =>
  cn(
    "grid transition-[grid-template-rows] duration-300 ease-in-out",
    props.open ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
    props.class
  )
);
</script>

<template>
  <div :class="classes">
    <div class="overflow-hidden">
      <slot />
    </div>
  </div>
</template>
