<script setup lang="ts">
import { computed, useAttrs } from "vue";
import { cn } from "@/lib/utils";

defineOptions({ inheritAttrs: false });

const props = withDefaults(
  defineProps<{
    modelValue?: string | number;
    type?: string;
  }>(),
  { modelValue: "", type: "text" }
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
    "w-full h-10 px-4 text-sm rounded-[var(--radius-md)]",
    "bg-white border border-zinc-200 text-zinc-900 placeholder:text-zinc-400",
    "transition-colors",
    "focus-visible:outline-none focus-visible:border-emerald-500/60 focus-visible:ring-4 focus-visible:ring-emerald-500/10",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    attrs.class as string
  )
);

function handleInput(event: Event) {
  emit("update:modelValue", (event.target as HTMLInputElement).value);
}
</script>

<template>
  <input
    v-bind="restAttrs"
    :type="type"
    :value="modelValue"
    :class="classes"
    @input="handleInput"
  />
</template>
