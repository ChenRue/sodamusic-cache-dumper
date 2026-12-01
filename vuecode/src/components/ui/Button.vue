<script setup lang="ts">
import { computed, useAttrs } from "vue";
import { cn } from "@/lib/utils";

defineOptions({ inheritAttrs: false });

const props = withDefaults(
  defineProps<{
    variant?: "primary" | "secondary" | "ghost" | "danger";
    size?: "sm" | "md" | "lg";
    isLoading?: boolean;
    type?: "button" | "submit" | "reset";
    disabled?: boolean;
  }>(),
  {
    variant: "secondary",
    size: "md",
    isLoading: false,
    type: "button",
    disabled: false,
  }
);

const attrs = useAttrs();

const restAttrs = computed(() => {
  const { class: _class, ...rest } = attrs;
  return rest;
});

const classes = computed(() =>
  cn(
    "inline-flex items-center justify-center gap-2 font-medium transition-colors",
    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-500/30 focus-visible:ring-offset-2",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    {
      "bg-emerald-600 text-white hover:bg-emerald-700": props.variant === "primary",
      "bg-white text-zinc-800 border border-zinc-200 hover:border-zinc-300 hover:bg-zinc-50":
        props.variant === "secondary",
      "bg-transparent text-zinc-600 hover:text-zinc-900 hover:bg-zinc-100":
        props.variant === "ghost",
      "bg-red-600 text-white hover:bg-red-700": props.variant === "danger",
    },
    {
      "h-8 px-3 text-xs rounded-[var(--radius-sm)]": props.size === "sm",
      "h-10 px-4 text-sm rounded-[var(--radius-md)]": props.size === "md",
      "h-12 px-6 text-base rounded-[var(--radius-md)]": props.size === "lg",
    },
    attrs.class as string
  )
);
</script>

<template>
  <button
    v-bind="restAttrs"
    :type="type"
    :disabled="disabled || isLoading"
    :class="classes"
  >
    <span
      v-if="isLoading"
      class="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent"
    />
    <slot />
  </button>
</template>
