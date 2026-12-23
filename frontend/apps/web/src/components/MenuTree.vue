<template>
  <TDesignMenu
    class="sc-navigation-menu"
    :class="{ 'sc-navigation-menu--collapsed': collapsed }"
    data-semantic-component="MenuTree"
    data-semantic-driver="tdesign-menu"
    :data-state="nodes.length ? 'ready' : 'empty'"
    theme="light"
    expand-type="normal"
    :expand-mutex="false"
    :value="activeKey"
    :collapsed="collapsed"
    :expanded="effectiveExpandedKeys"
    @change="onChange"
    @expand="onExpand"
  >
    <CanonicalNavigationMenuNode
      v-for="node in nodes"
      :key="node.key"
      :node="node"
      :depth="0"
    />
  </TDesignMenu>
</template>

<script setup lang="ts">
import { computed, provide, watchEffect } from 'vue';
import type { CanonicalNavigationNode } from '@sc/schema';
import { TDesignMenu } from './design-system/tdesignPrimitiveBridge';
import CanonicalNavigationMenuNode from './product-shell/CanonicalNavigationMenuNode.vue';

const props = withDefaults(defineProps<{
  nodes: CanonicalNavigationNode[];
  activeMenuId?: number;
  expandedKeys?: string[];
  searchActive?: boolean;
  collapsed?: boolean;
}>(), {
  activeMenuId: undefined,
  expandedKeys: () => [],
  searchActive: false,
  collapsed: false,
});

const emit = defineEmits<{
  (event: 'select', node: CanonicalNavigationNode): void;
  (event: 'toggle', key: string): void;
  (event: 'ensure-expanded', keys: string[]): void;
}>();

const flatNodes = computed(() => flatten(props.nodes));
const nodeByKey = computed(() => new Map(flatNodes.value.map((node) => [node.key, node])));
const activeNode = computed(() => flatNodes.value.find((node) => node.menuId === props.activeMenuId));
const activeKey = computed(() => activeNode.value?.key || '');
const effectiveExpandedKeys = computed(() => props.searchActive
  ? flatNodes.value.filter((node) => node.children.length).map((node) => node.key)
  : props.expandedKeys);
let lastAppliedActiveKey = '';
let appliedDefaultExpansion = false;

provide('canonical-navigation-active-key', activeKey);

function flatten(nodes: CanonicalNavigationNode[]): CanonicalNavigationNode[] {
  return nodes.flatMap((node) => [node, ...flatten(node.children)]);
}

function onChange(value: string | number) {
  const node = nodeByKey.value.get(String(value));
  if (node && node.state !== 'disabled' && node.state !== 'container') emit('select', node);
}

function onExpand(values: Array<string | number>) {
  if (props.searchActive) return;
  const previous = new Set(props.expandedKeys);
  const next = new Set(values.map(String));
  for (const key of new Set([...previous, ...next])) {
    if (previous.has(key) !== next.has(key)) emit('toggle', key);
  }
}

watchEffect(() => {
  const required = new Set<string>();
  const activePathKey = activeNode.value?.key || '';
  if (activePathKey && activePathKey !== lastAppliedActiveKey) {
    for (const parent of activeNode.value?.parentChain || []) required.add(parent.key);
    lastAppliedActiveKey = activePathKey;
  }
  if (!appliedDefaultExpansion) {
    for (const node of flatNodes.value) {
      if (node.children.length && node.source.meta?.default_expanded === true) required.add(node.key);
    }
    appliedDefaultExpansion = true;
  }
  const expanded = new Set(props.expandedKeys);
  const missing = [...required].filter((key) => !expanded.has(key));
  if (missing.length) emit('ensure-expanded', missing);
});
</script>

<style scoped>
.sc-navigation-menu.t-default-menu {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  display: block;
  overflow: visible !important;
  max-height: none !important;
  border-right: 0;
  background: transparent;
}

.sc-navigation-menu :deep([data-navigation-node='canonical']) {
  --sc-navigation-node-indent: 56px;
}

.sc-navigation-menu :deep([data-navigation-depth='0']) {
  --sc-navigation-node-indent: 8px;
}

.sc-navigation-menu :deep([data-navigation-depth='1']) {
  --sc-navigation-node-indent: 20px;
}

.sc-navigation-menu :deep([data-navigation-depth='2']) {
  --sc-navigation-node-indent: 32px;
}

.sc-navigation-menu :deep([data-navigation-depth='3']) {
  --sc-navigation-node-indent: 44px;
}

.sc-navigation-menu:not(.sc-navigation-menu--collapsed) :deep([data-navigation-node='canonical'].t-menu__item),
.sc-navigation-menu:not(.sc-navigation-menu--collapsed) :deep([data-navigation-node='canonical'] > .t-menu__item) {
  min-block-size: 36px;
  block-size: auto;
  padding-block: 6px;
  padding-inline-start: var(--sc-navigation-node-indent);
  padding-inline-end: 8px;
}

.sc-navigation-menu:not(.sc-navigation-menu--collapsed) :deep(.t-menu__icon) {
  margin-inline-end: 6px;
}

.sc-navigation-menu:not(.sc-navigation-menu--collapsed) :deep(.t-menu__content) {
  min-inline-size: 0;
}

.sc-navigation-menu:not(.sc-navigation-menu--collapsed) :deep(.navigation-node__label) {
  overflow-wrap: anywhere;
  white-space: normal;
}

</style>
