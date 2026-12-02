<template>
  <span v-if="basket" class="basket-tag" :class="`basket-${basket}`">{{ label }}</span>
</template>

<script setup>
import { computed } from "vue";
import { BASKETS } from "../format";

const props = defineProps({ basket: String });
const label = computed(() => BASKETS.find((b) => b.key === props.basket)?.label || props.basket);
</script>
