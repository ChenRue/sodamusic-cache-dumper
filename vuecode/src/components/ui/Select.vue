<script setup lang="ts">
import { computed, useAttrs } from "vue";
import { cn } from "@/lib/utils";

defineOptions({ inheritAttrs: false });

const props = withDefaults(
  defineProps<{
    modelValue?: string | number;
  }>(),
  { modelValue: "" }
);

const emit = defineEmits<{
  "update:modelValue": [value: string];
}>();

const attrs = useAttrs();

const restAttrs = computed(() => {
  const { class: _class, ...rest } = attrs;
  return rest;
});

const classes = computed(() =>
  cn(
    "w-full h-10 px-3 pr-8 text-sm rounded-[var(--radius-md)] appearance-none",
    "bg-white border border-zinc-200 text-zinc-900",
    "transition-colors",
    "focus-visible:outline-none focus-visible:border-emerald-500/60 focus-visible:ring-4 focus-visible:ring-emerald-500/10",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    attrs.class as string
  )
);

const chevronStyle = {
  backgroundImage:
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 24 24' fill='none' stroke='%236b7280' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")",
  backgroundRepeat: "no-repeat",
  backgroundPosition: "right 12px center",
};

// v-model keeps the native select in sync after its options are mounted.
const selected = computed({
  get: () => props.modelValue,
  set: (value: string) => emit("update:modelValue", value),
});
</script>

<template>
  <select v-model="selected" v-bind="restAttrs" :class="classes" :style="chevronStyle">
    <slot />
  </select>
</template>
