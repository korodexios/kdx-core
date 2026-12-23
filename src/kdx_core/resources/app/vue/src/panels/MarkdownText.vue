<script setup lang="ts">
import { onMounted, ref, watch } from "vue";

import { drawMarkdown } from "../kdx";

// A text nobody has checked, drawn as DOM nodes and never as HTML (src/kdx/markdown.js).
const props = defineProps<{ text: string }>();
const box = ref<HTMLElement>();
const draw = () => box.value?.replaceChildren(drawMarkdown(props.text));
onMounted(draw);
watch(() => props.text, draw);
</script>

<template><div ref="box" class="md"></div></template>
