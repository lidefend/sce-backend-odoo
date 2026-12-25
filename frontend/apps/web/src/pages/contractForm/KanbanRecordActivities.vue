<template>
  <ScDialog open :title="`待办 · ${recordTitle}`" :dismissible="!posting" @close="emit('close')">
    <ScInlineState v-if="error" state="error" :label="error" />
    <ProfessionalCollaborationTimeline
      scope="todo"
      empty-label="暂无待办"
      :entries="timeline"
      :activity-updating-ids="activityUpdatingIds"
      :attachment-deleting-ids="[]"
      :message-deleting-ids="[]"
      attachment-view-label=""
      :timeline-has-more="timelineHasMore"
      :timeline-loading="loading"
      @update-activity="update"
      @load-more="loadMoreTimeline"
    />
    <ProfessionalCollaborationComposer
      v-if="activeMode === 'activity'"
      v-model:activity-assignee-id="activityAssigneeId"
      v-model:activity-summary="activitySummary"
      v-model:activity-deadline="activityDeadline"
      v-model:activity-note="activityNote"
      activity
      :posting="posting"
      :users-loading="usersLoading"
      :user-search-enabled="Boolean(searchIntent)"
      :notification-recipients-enabled="false"
      activity-assignee-enabled
      :attachment-upload-enabled="false"
      message-attachment-upload-label=""
      :message-attachment-accepted-types="[]"
      :message-attachments="[]"
      draft=""
      :reply-target="null"
      placeholder=""
      submit-label="保存待办"
      posting-label="保存中"
      :submit-disabled="posting || !activitySummary.trim()"
      collaboration-user-query=""
      :selected-mention-users="[]"
      :collaboration-user-choices="[]"
      :activity-assignee-options="userOptions"
      activity-assignee-label="负责人"
      activity-summary-label="事项"
      activity-deadline-label="截止日期"
      activity-note-label="备注"
      activity-summary-placeholder="请输入事项"
      activity-note-placeholder="请输入备注"
      @submit="submit"
      @cancel="closeComposer"
    />
    <template v-if="action?.enabled && !unavailable && !activeMode" #actions>
      <ScButton variant="primary" @click="openAction(action)">{{ action.label }}</ScButton>
    </template>
  </ScDialog>
</template>

<script setup lang="ts">
import { computed, onMounted } from 'vue';
import type { ChatterTimelineEntry } from '../../api/chatter';
import ScButton from '../../components/design-system/ScButton.vue';
import ScDialog from '../../components/design-system/ScDialog.vue';
import ScInlineState from '../../components/design-system/ScInlineState.vue';
import ProfessionalCollaborationComposer from './ProfessionalCollaborationComposer.vue';
import ProfessionalCollaborationTimeline from './ProfessionalCollaborationTimeline.vue';
import {
  nativeChatterActionsFromContract,
  resolveNativeChatterContract,
  resolveNativeCollaborationUserSearchIntent,
  resolveNativeTimelineContract,
} from './collaborationContract';
import { useNativeChatterRuntime } from './useNativeChatterRuntime';

const props = defineProps<{
  recordId: number;
  recordTitle: string;
  model: string;
  collaboration: unknown;
}>();
const emit = defineEmits<{ close: []; changed: [] }>();
const action = computed(() => nativeChatterActionsFromContract(
  resolveNativeChatterContract(props.collaboration),
  { model: props.model, recordId: props.recordId },
).find((item) => item.mode === 'activity') || null);
const searchIntent = computed(() => resolveNativeCollaborationUserSearchIntent(props.collaboration));
const timelineContract = computed(() => {
  const contract = resolveNativeTimelineContract(props.collaboration);
  return contract?.scopes.includes('todo') ? { ...contract, defaultScope: 'todo' as const } : null;
});

const {
  activeMode, activityAssigneeId, activityDeadline, activityNote, activitySummary,
  activityUpdatingIds, error, loading, posting, timeline, timelineHasMore, unavailable,
  userOptions, usersLoading, closeComposer, loadMoreTimeline, loadTimeline, openAction, send, updateActivity,
} = useNativeChatterRuntime({
  model: () => props.model,
  recordId: () => props.recordId,
  surfaceIdentity: () => `${props.model}:${props.recordId}`,
  activeChatterAction: () => action.value,
  timelineContract: () => timelineContract.value,
  followerContract: () => null,
  eventsContract: () => null,
  attachmentContract: () => null,
  canUploadMessageAttachment: () => false,
  uploadAttachment: async () => { throw new Error('待办不接收附件'); },
  userSearchIntent: () => searchIntent.value,
});

onMounted(() => void loadTimeline(props.recordId, props.model, false, 'todo'));

async function submit() {
  if (posting.value || !activitySummary.value.trim()) return;
  await send();
  if (!error.value && !activitySummary.value) {
    closeComposer();
    emit('changed');
  }
}

async function update(entry: ChatterTimelineEntry, operation: 'done' | 'cancel') {
  await updateActivity(entry, operation);
  if (!error.value) emit('changed');
}
</script>
