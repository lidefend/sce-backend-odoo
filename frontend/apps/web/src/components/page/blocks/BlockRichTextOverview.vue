<template>
  <article
    class="block block-rich-text-overview"
    data-semantic-component="BlockRichTextOverview"
    :data-state="phase"
    :data-editable="canEdit ? 'true' : 'false'"
  >
    <ScCard class="block-card" :bordered="false" :title="block.title || titleFallback">
      <template #actions>
        <ScButton
          v-if="canEdit && phase === 'idle'"
          size="small"
          variant="secondary"
          data-action="begin-edit"
          @click="beginEdit"
        >
          {{ copy.edit }}
        </ScButton>
      </template>

      <ScRichText
        v-if="phase === 'idle' || (phase === 'saved' && !reloadRequired)"
        class="block-rich-text-overview__content"
        data-state="readonly"
        policy="restricted"
        :content="view.content"
      />
      <p
        v-if="(phase === 'idle' || (phase === 'saved' && !reloadRequired)) && !hasContent"
        class="block-rich-text-overview__hint"
        data-empty
      >
        {{ emptyMessage }}
      </p>

      <p
        v-if="phase === 'saved' && savedMessage"
        class="block-rich-text-overview__notice"
        data-state="saved"
        role="status"
      >
        {{ savedMessage }}
        <ScButton
          v-if="reloadRequired"
          size="small"
          variant="ghost"
          :disabled="reloading"
          data-action="reload-saved"
          @click="reloadBaseline"
        >{{ reloading ? copy.reloading : copy.reload }}</ScButton>
        <ScButton
          v-else
          size="small"
          variant="ghost"
          class="block-rich-text-overview__link"
          data-action="dismiss-saved"
          @click="resetEditor"
        >
          {{ copy.dismiss }}
        </ScButton>
      </p>

      <p v-if="reloadError" class="block-rich-text-overview__notice" data-state="error" role="alert">{{ reloadError }}</p>

      <div v-if="session" class="block-rich-text-overview__editor" data-state="editing">
        <div v-if="reviewBaseline" class="block-rich-text-overview__notice" data-state="baseline">
          <p>当前已保存内容</p>
          <ScRichText v-if="hasContent" policy="restricted" :content="view.content" />
          <span v-else>{{ emptyMessage }}</span>
        </div>
        <RestrictedHtmlEditor
          v-model="draft"
          :max-length="view.maxLength"
          :character-count="characterCount"
          :disabled="saving || reloading || !canEdit"
        />
        <p v-if="session.state === 'error' || session.state === 'conflict'" class="block-rich-text-overview__notice" data-state="error" role="alert">
          {{ session.errorMessage }}
          <ScButton
            v-if="conflicting"
            size="small"
            variant="ghost"
            class="block-rich-text-overview__link"
            data-action="reload-baseline"
            :disabled="reloading"
            @click="reloadBaseline"
          >
            {{ reloading ? copy.reloading : copy.reload }}
          </ScButton>
        </p>
        <div class="block-rich-text-overview__actions">
          <ScButton
            size="small"
            data-action="save"
            :disabled="!canSubmit"
            @click="submitDraft"
          >
            {{ saving ? copy.saving : copy.save }}
          </ScButton>
          <ScButton
            size="small"
            variant="secondary"
            :disabled="saving"
            data-action="cancel"
            @click="resetEditor"
          >
            {{ copy.cancel }}
          </ScButton>
        </div>
      </div>
    </ScCard>
  </article>
</template>

<script setup lang="ts">
import { computed, onDeactivated } from 'vue';
import { useOverviewRichTextEditing } from '../../../app/action_runtime/useOverviewRichTextEditing';
import type { PageOrchestrationBlock } from '../../../app/pageOrchestration';
import ScButton from '../../design-system/ScButton.vue';
import ScCard from '../../design-system/ScCard.vue';
import ScRichText from '../../content/ScRichText.vue';
import RestrictedHtmlEditor from '../../editor/RestrictedHtmlEditor.vue';

const props = defineProps<{
  block: PageOrchestrationBlock;
  zoneKey: string;
  dataset: unknown;
}>();

const copy = {
  edit: '编辑', save: '保存', saving: '保存中…', cancel: '取消',
  reload: '重新加载', reloading: '重新加载中…', dismiss: '知道了',
};
const titleFallback = '内容说明';
const emptyMessage = computed(() => {
  const source = (props.dataset && typeof props.dataset === 'object' ? props.dataset : {}) as Record<string, unknown>;
  const data = (source.data && typeof source.data === 'object' ? source.data : {}) as Record<string, unknown>;
  return typeof data.empty_message === 'string' && data.empty_message.trim()
    ? data.empty_message
    : '暂无可展示的内容。';
});
const {
  view, canEdit, session, draft, characterCount, phase, savedMessage, reloadRequired, reloadError,
  reloading, saving, conflicting, reviewBaseline, canSubmit, beginEdit, resetEditor,
  submitDraft, reloadBaseline,
} = useOverviewRichTextEditing({
  dataset: () => props.dataset,
  blockIdentity: () => JSON.stringify([props.zoneKey, props.block.key, props.block.data_source]),
});
const hasContent = computed(() => Boolean(view.value.content.trim()));
onDeactivated(resetEditor);
</script>

<style scoped>
.block { min-width: 0; }
.block-card { min-width: 0; height: 100%; }
.block-rich-text-overview {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}



.block-rich-text-overview__content {
  font-size: 14px;
  line-height: 1.7;
  color: var(--sc-semantic-text-primary);
  overflow-wrap: break-word;
}

.block-rich-text-overview__content :deep(h1),
.block-rich-text-overview__content :deep(h2),
.block-rich-text-overview__content :deep(h3) {
  margin: 0.6em 0 0.3em;
}

.block-rich-text-overview__content :deep(ul),
.block-rich-text-overview__content :deep(ol) {
  padding-left: 1.4em;
  margin: 0.3em 0;
}

.block-rich-text-overview__content :deep(table) {
  border-collapse: collapse;
}

.block-rich-text-overview__content :deep(td),
.block-rich-text-overview__content :deep(th) {
  border: 1px solid var(--sc-semantic-border-default);
  padding: 4px 8px;
}

.block-rich-text-overview__hint {
  margin: 0;
  color: var(--sc-semantic-text-secondary);
  font-size: 13px;
}

.block-rich-text-overview__notice {
  margin: 0;
  font-size: 13px;
  color: var(--sc-semantic-text-secondary);
}

.block-rich-text-overview__notice[data-state='error'] {
  color: var(--sc-semantic-state-danger-text);
}

.block-rich-text-overview__link {
  margin-left: 6px;
  font-size: 13px;
}

.block-rich-text-overview__editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.block-rich-text-overview__actions {
  display: flex;
  gap: 8px;
}
</style>
