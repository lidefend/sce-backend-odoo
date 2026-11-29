<template>
  <section
    class="native-chatter-compose"
    data-professional-collaboration-component="composer"
    data-semantic-component="ProfessionalCollaborationComposer"
    :data-state="posting ? 'loading' : submitDisabled ? 'disabled' : 'ready'"
    :data-composer-mode="activity ? 'activity' : 'comment'"
  >
    <template v-if="activity">
      <label v-if="activityAssigneeEnabled && userSearchEnabled" class="native-chatter-field">
        <span>{{ activityAssigneeLabel }}</span>
        <ScSelect
          :model-value="activityAssigneeId || ''"
          :disabled="posting || usersLoading"
          placeholder="当前用户"
          :options="activityAssigneeOptions.map((user) => ({ value: user.id, label: collaborationUserLabel(user) }))"
          @update:model-value="emitActivityAssignee"
        />
      </label>
      <label class="native-chatter-field">
        <span>{{ activitySummaryLabel }}</span>
        <ScInput type="text" :model-value="activitySummary" :placeholder="activitySummaryPlaceholder" :disabled="posting" @update:model-value="emit('update:activitySummary', $event)" />
      </label>
      <label class="native-chatter-field">
        <span>{{ activityDeadlineLabel }}</span>
        <ScInput type="date" :model-value="activityDeadline" :disabled="posting" @update:model-value="emit('update:activityDeadline', $event)" />
      </label>
      <label class="native-chatter-field">
        <span>{{ activityNoteLabel }}</span>
        <ScTextarea class="native-chatter-input" appearance="form-field" :model-value="activityNote" :placeholder="activityNotePlaceholder" :disabled="posting" :loading="posting" @update:model-value="emit('update:activityNote', $event)" />
      </label>
    </template>
    <template v-else>
      <div v-if="replyTarget" class="native-chatter-reply-target">
        <ScIcon class="native-chatter-reply-icon" name="reply" :size="18" />
        <div class="native-chatter-reply-content">
          <span class="native-chatter-reply-author">回复 {{ replyTarget.author }}</span>
          <span class="native-chatter-reply-body" :title="replyTarget.body">{{ replyTarget.body }}</span>
        </div>
      </div>
      <div v-if="attachmentUploadEnabled" class="native-chatter-field">
        <span>{{ messageAttachmentUploadLabel }}</span>
        <ScFileField
          :disabled="posting"
          :choose-label="messageAttachmentUploadLabel"
          empty-label=""
          multiple
          :accept="messageAttachmentAcceptedTypes.join(',')"
          @change="onMessageFilesSelected"
        />
        <div v-if="messageAttachments.length" class="native-collab-selected">
          <ScButton
            v-for="attachment in messageAttachments"
            :key="attachment.key"
            size="small"
            :disabled="posting"
            @click="emit('remove-message-attachment', attachment.key)"
          >
            {{ attachment.name }} · {{ formatAttachmentSize(attachment.size) }} x
          </ScButton>
        </div>
      </div>
      <label v-if="notificationRecipientsEnabled && userSearchEnabled" class="native-chatter-field">
        <span>提醒对象</span>
        <ScInput type="search" :model-value="collaborationUserQuery" :disabled="posting || usersLoading" :loading="usersLoading" placeholder="搜索姓名或账号" @update:model-value="emitCollaborationUserQuery" />
      </label>
      <div v-if="notificationRecipientsEnabled && selectedMentionUsers.length" class="native-collab-selected">
        <ScButton v-for="user in selectedMentionUsers" :key="`mention-selected-${user.id}`" size="small" :disabled="posting" @click="emit('remove-mention-user', user.id)">
          @{{ collaborationUserLabel(user) }} x
        </ScButton>
      </div>
      <div v-if="notificationRecipientsEnabled && collaborationUserChoices.length" class="native-collab-options">
        <ScButton v-for="user in collaborationUserChoices.slice(0, 6)" :key="`mention-choice-${user.id}`" variant="ghost" size="small" :disabled="posting" @click="emit('select-mention-user', user)">
          @{{ collaborationUserLabel(user) }}
        </ScButton>
      </div>
      <ScTextarea class="native-chatter-input" appearance="form-field" :model-value="draft" :placeholder="placeholder" :disabled="posting" :loading="posting" @update:model-value="emit('update:draft', $event)" />
    </template>
    <div class="native-chatter-compose-actions">
      <ScButton variant="primary" :disabled="submitDisabled" :loading="posting" :loading-label="postingLabel" @click="emit('submit')">{{ posting ? postingLabel : submitLabel }}</ScButton>
      <ScButton variant="ghost" :disabled="posting" @click="emit('cancel')">取消</ScButton>
    </div>
  </section>
</template>

<script setup lang="ts">
import type { CollaborationUserOption } from '../../api/chatter';
import ScButton from '../../components/design-system/ScButton.vue';
import ScFileField from '../../components/design-system/ScFileField.vue';
import ScInput from '../../components/design-system/ScInput.vue';
import ScIcon from '../../components/design-system/ScIcon.vue';
import ScSelect from '../../components/design-system/ScSelect.vue';
import ScTextarea from '../../components/design-system/ScTextarea.vue';
import type { PendingMessageAttachment } from './useNativeChatterRuntime';

defineProps<{
  activity: boolean;
  posting: boolean;
  usersLoading: boolean;
  userSearchEnabled: boolean;
  notificationRecipientsEnabled: boolean;
  activityAssigneeEnabled: boolean;
  attachmentUploadEnabled: boolean;
  messageAttachmentUploadLabel: string;
  messageAttachmentAcceptedTypes: string[];
  messageAttachments: PendingMessageAttachment[];
  draft: string;
  replyTarget: { id: number; author: string; body: string; intent: 'chatter.post' } | null;
  placeholder: string;
  submitLabel: string;
  postingLabel: string;
  submitDisabled: boolean;
  collaborationUserQuery: string;
  selectedMentionUsers: CollaborationUserOption[];
  collaborationUserChoices: CollaborationUserOption[];
  activityAssigneeOptions: CollaborationUserOption[];
  activityAssigneeId: number;
  activityAssigneeLabel: string;
  activitySummary: string;
  activityDeadline: string;
  activityNote: string;
  activitySummaryLabel: string;
  activityDeadlineLabel: string;
  activityNoteLabel: string;
  activitySummaryPlaceholder: string;
  activityNotePlaceholder: string;
}>();

const emit = defineEmits<{
  'update:draft': [value: string];
  'update:collaborationUserQuery': [value: string];
  'load-users': [query: string];
  'select-mention-user': [user: CollaborationUserOption];
  'remove-mention-user': [id: number];
  'select-message-attachment': [file: File | null];
  'remove-message-attachment': [key: string];
  'select-activity-assignee': [id: number];
  'update:activitySummary': [value: string];
  'update:activityDeadline': [value: string];
  'update:activityNote': [value: string];
  submit: [];
  cancel: [];
}>();

function emitCollaborationUserQuery(value: string) {
  emit('update:collaborationUserQuery', value);
  emit('load-users', value);
}

function emitActivityAssignee(rawValue: string) {
  const value = Number(rawValue || 0);
  emit('select-activity-assignee', Number.isFinite(value) && value > 0 ? value : 0);
}

function onMessageFilesSelected(files: File[] | FileList | null) {
  if (!files) return;
  for (const file of Array.from(files)) emit('select-message-attachment', file);
}

function formatAttachmentSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function collaborationUserLabel(user: CollaborationUserOption) {
  return String(user.name || user.login || user.email || user.id || '').trim();
}
</script>

<style scoped src="./NativeCollaborationPanel.css"></style>
