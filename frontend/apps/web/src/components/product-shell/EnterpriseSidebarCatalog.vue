<template>
  <slot :menu-search-nodes="menuSearchNodes" :has-navigation="navigation.length > 0" />
</template>

<script setup lang="ts">
import { computed } from 'vue';
import type { CanonicalNavigationNode } from '@sc/schema';
import { filterCanonicalNavigationByText } from '../../app/canonicalNavigation';

const props = defineProps<{
  navigation: CanonicalNavigationNode[];
  search: string;
}>();

const menuSearchNodes = computed(() => filterCanonicalNavigationByText(props.navigation, props.search));
</script>
