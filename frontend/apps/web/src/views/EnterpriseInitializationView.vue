<template>
  <main class="enterprise-initialization-view">
    <ScCard appearance="main-surface">
      <ScenarioActivationPanel />
    </ScCard>
  </main>
</template>

<script setup lang="ts">
import ScCard from '../components/design-system/ScCard.vue';
import ScenarioActivationPanel from '../components/scene/ScenarioActivationPanel.vue';
</script>

<style scoped>
.enterprise-initialization-view {
  width: min(1200px, 100%);
  margin: 0 auto;
  padding: 20px;
}
</style>
