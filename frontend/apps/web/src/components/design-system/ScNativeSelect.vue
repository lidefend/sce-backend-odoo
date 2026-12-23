<template>
  <select class="sc-native-select" data-focus-ring-owner="global">
    <slot />
  </select>
</template>

<style scoped>
.sc-native-select {
  min-height: 28px;
  border: 1px solid var(--sc-border-secondary);
  border-radius: 4px;
  background: var(--sc-bg-primary);
  color: inherit;
}
</style>
