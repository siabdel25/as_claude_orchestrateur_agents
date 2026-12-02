<template>
  <span class="badge" :class="info.cls">{{ info.label }}</span>
</template>

<script setup>
import { computed } from "vue";
import { MISSION_STATUS, SUBTASK_STATUS } from "../format";

const props = defineProps({ status: String, kind: { type: String, default: "subtask" } });
const info = computed(() => {
  const table = props.kind === "mission" ? MISSION_STATUS : SUBTASK_STATUS;
  return table[props.status] || { label: props.status, cls: "text-bg-secondary" };
});
</script>
