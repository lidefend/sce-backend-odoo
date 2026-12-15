<template>
  <details>
    <summary data-disclosure-trigger>{{ title }}</summary>
    <slot />
  </details>
</template>

<script setup lang="ts">
defineProps<{ title: string }>();
</script>

<style scoped>
summary { cursor: pointer; width: fit-content; }
</style>
