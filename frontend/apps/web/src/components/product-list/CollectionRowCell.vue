<template>
  <ScIconButton
    v-if="kind === 'favorite'"
    data-semantic-component="CollectionRowCell"
    class="favorite-toggle"
    appearance="favorite-toggle"
    :class="{ active: favoriteActive }"
    :label="favoriteDescription"
    :disabled="!favoriteWritable"
    :aria-pressed="favoriteActive"
    @click.stop="$emit('toggle-favorite')"
  >
    <ScIcon class="favorite-star" :name="favoriteActive ? 'star' : 'star-outline'" :size="16" />
  </ScIconButton>
  <span
    v-else-if="kind === 'activity-exception'"
    data-semantic-component="CollectionRowCell"
    class="collection-row-cell"
  >
    <span v-if="text" class="status-badge" :class="`tone-${tone}`" :title="`${label}：${text}`">
      <ScIcon :name="activityIconName" :size="14" />
      {{ text }}
    </span>
  </span>
  <span v-else-if="kind === 'status'" data-semantic-component="CollectionRowCell" class="collection-row-cell status-badge" :class="`tone-${tone}`">
    {{ text }}
  </span>
  <div v-else-if="kind === 'primary'" data-semantic-component="CollectionRowCell" class="collection-row-cell cell-primary" :title="text">
    <ScButton type="button" class="cell-primary-link" data-semantic-cell-kind="primary" appearance="auth-link" variant="ghost" size="small" :title="text" :aria-label="text" @click.stop="$emit('open-record')">
      {{ text }}
    </ScButton>
    <span v-if="secondaryText" class="secondary"> · {{ secondaryText }}</span>
  </div>
  <span v-else-if="kind === 'attachments'" data-semantic-component="CollectionRowCell" class="attachment-links">
    <a
      v-for="link in links"
      :key="`${link.name}-${link.url}`"
      href="#"
      target="_blank"
      rel="noopener"
      @click.prevent.stop="$emit('open-attachment', link)"
    >
      {{ link.name }}
    </a>
  </span>
  <ScButton
    v-else-if="kind === 'attachment-count'"
    data-semantic-component="CollectionRowCell"
    type="button"
    class="attachment-count-link"
    appearance="auth-link"
    variant="ghost"
    size="small"
    @click.prevent.stop="$emit('open-attachment-count')"
  >
    {{ text }}
  </ScButton>
  <span
    v-else-if="kind === 'relation-tags'"
    data-semantic-component="CollectionRowCell"
    data-semantic-cell-kind="relation-tags"
    class="collection-row-cell relation-tags"
  >
    <span v-for="item in relationItems" :key="item.id" class="relation-tag" :title="item.label">{{ item.label }}</span>
  </span>
  <span v-else data-semantic-component="CollectionRowCell" class="collection-row-cell collection-row-cell--text" :title="text">{{ text }}</span>
</template>

<script setup lang="ts">
import ScIcon from '../design-system/ScIcon.vue';
import ScButton from '../design-system/ScButton.vue';
import { computed } from 'vue';
import ScIconButton from '../design-system/ScIconButton.vue';

export type CollectionRowCellKind = 'favorite' | 'activity-exception' | 'status' | 'primary' | 'attachments' | 'attachment-count' | 'relation-tags' | 'text';
export type CollectionAttachmentLink = { name: string; url: string };
export type CollectionRelationDisplayItem = { id: number; label: string };

const props = withDefaults(defineProps<{
  kind: CollectionRowCellKind;
  text: string;
  tone?: string;
  label?: string;
  activityIcon?: string;
  favoriteActive?: boolean;
  favoriteHint?: string;
  favoriteWritable?: boolean;
  secondaryText?: string;
  links?: CollectionAttachmentLink[];
  relationItems?: CollectionRelationDisplayItem[];
}>(), {
  tone: 'neutral',
  label: '',
  activityIcon: '',
  favoriteActive: false,
  favoriteHint: '',
  favoriteWritable: false,
  secondaryText: '',
  links: () => [],
  relationItems: () => [],
});

const activityIconName = computed(() => {
  if (props.activityIcon === 'fa-clock-o') return 'calendar';
  if (props.activityIcon === 'fa-bell') return 'bell';
  return 'help-circle';
});

const favoriteDescription = computed(() => (
  [props.label, props.favoriteActive ? '已收藏' : '未收藏', props.favoriteHint].filter(Boolean).join('，')
));

defineEmits<{
  'open-record': [];
  'toggle-favorite': [];
  'open-attachment': [link: CollectionAttachmentLink];
  'open-attachment-count': [];
}>();
</script>

<style scoped src="./CollectionRowCell.css"></style>
