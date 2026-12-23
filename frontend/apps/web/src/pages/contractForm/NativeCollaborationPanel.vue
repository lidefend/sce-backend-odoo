<template>
  <section
    class="native-chatter-block"
    data-professional-collaboration-component="panel"
    :data-comment-readiness="capabilityReadiness.comment"
    :data-attachment-readiness="capabilityReadiness.attachment"
    :data-activity-readiness="capabilityReadiness.activity"
    :data-follower-readiness="capabilityReadiness.follower"
    :data-user-search-readiness="userSearchEnabled ? 'ready' : 'fail_closed'"
  >
    <header class="native-chatter-heading" data-collaboration-section-heading>
      <h3>
        <ScButton
          type="button"
          variant="ghost"
          appearance="structured-content"
          class="native-chatter-toggle"
          :aria-expanded="expanded"
          :aria-controls="contentId"
          @click="expanded = !expanded"
        >
          <ScIcon :name="expanded ? 'chevron-down' : 'chevron-right'" :size="16" />
          <span>{{ title }}</span>
          <span v-if="activityCount !== undefined" class="native-chatter-count">动态 {{ activityCount }}</span>
        </ScButton>
      </h3>
    </header>
    <div v-show="expanded" :id="contentId" class="native-chatter-content">
      <ScInlineState v-if="unavailableMessage" class="native-chatter-empty" state="empty" :label="unavailableMessage" />
      <div v-else-if="!readonly" class="chips">
        <ScButton
          v-for="action in actions"
          :key="`chatter-${action.key}`"
          size="small"
          :disabled="busy || posting || !action.enabled"
          :title="action.hint"
          @click="$emit('open-action', action)"
        >
          {{ action.label }}
        </ScButton>
      </div>
      <ProfessionalCollaborationComposer
        v-if="!readonly && !unavailableMessage && activeMode"
        :activity="activeIsActivity"
        :posting="posting"
        :users-loading="usersLoading"
        :user-search-enabled="userSearchEnabled"
        :notification-recipients-enabled="notificationRecipientsEnabled"
        :activity-assignee-enabled="activityAssigneeEnabled"
        :attachment-upload-enabled="attachmentUploadEnabled"
        :message-attachment-upload-label="messageAttachmentUploadLabel"
        :message-attachment-accepted-types="messageAttachmentAcceptedTypes"
        :message-attachments="messageAttachmentFiles"
        :draft="chatterDraft"
        :reply-target="replyTarget"
        :placeholder="activePlaceholder"
        :submit-label="activeSubmitLabel"
        :posting-label="activePostingLabel"
        :submit-disabled="submitDisabled"
        :collaboration-user-query="collaborationUserQuery"
        :selected-mention-users="selectedMentionUsers"
        :collaboration-user-choices="collaborationUserChoices"
        :activity-assignee-options="activityAssigneeOptions"
        :activity-assignee-id="activityAssigneeId"
        :activity-assignee-label="activityAssigneeLabel"
        :activity-summary="activitySummary"
        :activity-deadline="activityDeadline"
        :activity-note="activityNote"
        :activity-summary-label="activitySummaryLabel"
        :activity-deadline-label="activityDeadlineLabel"
        :activity-note-label="activityNoteLabel"
        :activity-summary-placeholder="activitySummaryPlaceholder"
        :activity-note-placeholder="activityNotePlaceholder"
        @update:draft="$emit('update:chatterDraft', $event)"
        @update:collaboration-user-query="$emit('update:collaborationUserQuery', $event)"
        @load-users="$emit('load-users', $event)"
        @select-mention-user="$emit('select-mention-user', $event)"
        @remove-mention-user="$emit('remove-mention-user', $event)"
        @select-message-attachment="$emit('select-message-attachment', $event)"
        @remove-message-attachment="$emit('remove-message-attachment', $event)"
        @select-activity-assignee="$emit('select-activity-assignee', $event)"
        @update:activity-summary="$emit('update:activitySummary', $event)"
        @update:activity-deadline="$emit('update:activityDeadline', $event)"
        @update:activity-note="$emit('update:activityNote', $event)"
        @submit="$emit('send-chatter')"
        @cancel="$emit('close-composer')"
      />
      <ScInlineState v-if="chatterError" class="validation-error native-chatter-message" state="error" :label="chatterError" />
      <ProfessionalFollowerManager
        :enabled="followerEnabled"
        :label="followerLabel"
        :items="followers"
        :count="followerCount"
        :loading="followersLoading"
        :error="followerError"
        :can-follow="canFollow"
        :can-unfollow="canUnfollow"
        :follow-label="followLabel"
        :unfollow-label="unfollowLabel"
        @update="$emit('update-follower', $event)"
      />
      <ScTabs
        v-if="scopeViews.length && !unavailableMessage"
        class="native-collaboration-scope-tabs"
        data-professional-collaboration-views
        :model-value="activeTimelineScope || ''"
        :items="scopeTabItems"
        size="small"
        :lazy="false"
        :destroy-on-hide="false"
        @update:model-value="selectScope"
      >
        <template #panel="{ item }">
          <section
            v-if="scopeViews.some((view) => view.scope === item.value)"
            class="native-collaboration-scope-view"
            data-professional-collaboration-view
            :data-collaboration-scope="item.value"
            :data-collaboration-scope-count="scopeCount(item.value)"
          >
            <ProfessionalAttachmentManager
              v-if="item.value === 'attachments'"
              :editable="!readonly"
              :enabled="attachmentUploadEnabled"
              :uploading="attachmentUploading"
              :upload-label="attachmentUploadLabel"
              :uploading-label="attachmentUploadingLabel"
              :error="attachmentError"
              :pending="pendingAttachments"
              :accepted-types="attachmentAcceptedTypes"
              @selected="$emit('attachment-selected', $event)"
              @remove="$emit('remove-pending-attachment', $event)"
            />
            <ProfessionalAuditTimeline
              v-if="item.value === 'audit'"
              :events="auditEvents"
              declared
              summary="操作记录"
            />
            <ProfessionalCollaborationTimeline
              v-if="item.value !== 'audit'"
              :scope="item.value"
              :empty-label="scopeEmptyLabel(item.value)"
              :entries="visibleTimeline"
              :activity-updating-ids="activityUpdatingIds"
              :attachment-deleting-ids="attachmentDeletingIds"
              :message-deleting-ids="messageDeletingIds"
              :attachment-view-label="attachmentViewLabel"
              :timeline-has-more="timelineHasMore"
              :timeline-loading="timelineLoading"
              @update-activity="forwardActivityUpdate"
              @open-attachment="$emit('open-attachment', $event)"
              @delete-attachment="$emit('delete-attachment', $event)"
              @delete-message="$emit('delete-message', $event)"
              @reply="$emit('reply', $event)"
              @load-more="$emit('load-more-timeline')"
            />
          </section>
        </template>
      </ScTabs>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, useId } from 'vue';
import ScIcon from '../../components/design-system/ScIcon.vue';
import type { ChatterTimelineEntry, CollaborationFollower, CollaborationUserOption } from '../../api/chatter';
import type { ContractV2CollaborationTimelineScope } from '../../app/contracts/v2/types';
import type { NativeChatterAction } from './types';
import ScTabs, { type ScTabItem } from '../../components/design-system/ScTabs.vue';
import ProfessionalAuditTimeline from './ProfessionalAuditTimeline.vue';
import { resolveProfessionalAuditEvents } from './professionalAuditModel';
import ProfessionalCollaborationTimeline from './ProfessionalCollaborationTimeline.vue';
import ProfessionalCollaborationComposer from './ProfessionalCollaborationComposer.vue';
import {
  collaborationCapabilityReadiness,
  collaborationTimelineScopePresentation,
  collaborationTimelineScopeViews,
  visibleCollaborationTimeline,
} from './professionalCollaborationModel';
import ProfessionalAttachmentManager, { type PendingProfessionalAttachment } from './ProfessionalAttachmentManager.vue';
import type { PendingMessageAttachment } from './useNativeChatterRuntime';
import ProfessionalFollowerManager from './ProfessionalFollowerManager.vue';
import ScButton from '../../components/design-system/ScButton.vue';
import ScInlineState from '../../components/design-system/ScInlineState.vue';

export type NativeCollaborationPanelProps = {
  readonly?: boolean;
  showAuditTimeline?: boolean;
  /**
   * The contract declares the audit sub-region for this identity.  A declared
   * region renders its own empty state instead of disappearing while the
   * timeline is empty; it never depends on runtime event data.
   */
  auditDeclared?: boolean;
  title: string;
  unavailableMessage: string;
  actions: NativeChatterAction[];
  busy: boolean;
  posting: boolean;
  usersLoading: boolean;
  userSearchEnabled: boolean;
  notificationRecipientsEnabled: boolean;
  activityAssigneeEnabled: boolean;
  messageAttachmentUploadLabel: string;
  messageAttachmentAcceptedTypes: string[];
  messageAttachmentFiles: PendingMessageAttachment[];
  activeMode: string;
  activeIsActivity: boolean;
  activePlaceholder: string;
  activeSubmitLabel: string;
  activePostingLabel: string;
  chatterDraft: string;
  replyTarget: { id: number; author: string; body: string; intent: 'chatter.post' } | null;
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
  submitDisabled: boolean;
  chatterError: string;
  hasAttachments: boolean;
  attachmentUploading: boolean;
  attachmentDeletingIds: number[];
  messageDeletingIds: number[];
  attachmentUploadEnabled: boolean;
  attachmentAcceptedTypes: string[];
  attachmentUploadLabel: string;
  attachmentUploadingLabel: string;
  attachmentViewLabel: string;
  attachmentError: string;
  pendingAttachments: PendingProfessionalAttachment[];
  followerEnabled: boolean;
  followerLabel: string;
  followers: CollaborationFollower[];
  followerCount: number;
  followersLoading: boolean;
  followerError: string;
  canFollow: boolean;
  canUnfollow: boolean;
  followLabel: string;
  unfollowLabel: string;
  timeline: ChatterTimelineEntry[];
  timelineScopes: ContractV2CollaborationTimelineScope[];
  activeTimelineScope: ContractV2CollaborationTimelineScope | null;
  timelineScopeCounts?: Partial<Record<ContractV2CollaborationTimelineScope, number>>;
  timelineHasMore: boolean;
  timelineLoading: boolean;
  activityUpdatingIds: number[];
};

export type NativeCollaborationPanelListeners = {
  'open-action': (action: NativeChatterAction) => void;
  'update:chatterDraft': (value: string) => void;
  'update:collaborationUserQuery': (value: string) => void;
  'load-users': (query: string) => void;
  'select-mention-user': (user: CollaborationUserOption) => void;
  'remove-mention-user': (id: number) => void;
  'select-message-attachment': (file: File | null) => void;
  'remove-message-attachment': (key: string) => void;
  'select-activity-assignee': (id: number) => void;
  'update:activitySummary': (value: string) => void;
  'update:activityDeadline': (value: string) => void;
  'update:activityNote': (value: string) => void;
  'send-chatter': () => void;
  'close-composer': () => void;
  'attachment-selected': (file: File | null) => void;
  'remove-pending-attachment': (key: string) => void;
  'update-activity': (entry: ChatterTimelineEntry, action: 'done' | 'cancel') => void;
  'open-attachment': (attachment: NonNullable<ChatterTimelineEntry['attachment']>) => void;
  'delete-attachment': (entry: ChatterTimelineEntry) => void;
  'delete-message': (entry: ChatterTimelineEntry) => void;
  'load-more-timeline': () => void;
  reply: (entry: ChatterTimelineEntry) => void;
  'update-follower': (action: 'follow' | 'unfollow') => void;
  'select-timeline-scope': (scope: ContractV2CollaborationTimelineScope) => void;
};

const props = defineProps<NativeCollaborationPanelProps>();
const expanded = ref(false);
const contentId = useId();
const activityCount = computed(() => props.timelineScopes.includes('activity')
  ? props.timelineScopeCounts?.activity
  : undefined);
const visibleTimeline = computed(() => visibleCollaborationTimeline(props.timeline));
const auditEvents = computed(() => resolveProfessionalAuditEvents(props.timeline));
const scopeViews = computed(() => collaborationTimelineScopeViews({
  scopes: props.timelineScopes,
  auditAuthorized: props.showAuditTimeline !== false && props.auditDeclared === true,
  counts: props.timelineScopeCounts,
}));
const scopeTabItems = computed<ScTabItem[]>(() => scopeViews.value.map((view) => ({
  value: view.scope,
  label: typeof view.count === 'number' ? `${view.label} ${view.count}` : view.label,
  labelAttributes: {
    'data-collaboration-scope-tab': view.scope,
  },
})));
const capabilityReadiness = computed(() => collaborationCapabilityReadiness({
  hasCommentAction: props.actions.some((action) => action.mode !== 'activity' && action.enabled),
  hasAttachmentAuthority: props.hasAttachments,
  hasActivityAction: props.actions.some((action) => action.mode === 'activity' && action.enabled),
  hasFollowerAuthority: props.followerEnabled,
}));


const emit = defineEmits<{
  'open-action': [action: NativeChatterAction];
  'update:chatterDraft': [value: string];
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
  'send-chatter': [];
  'close-composer': [];
  'attachment-selected': [file: File | null];
  'remove-pending-attachment': [key: string];
  'update-activity': [entry: ChatterTimelineEntry, action: 'done' | 'cancel'];
  'open-attachment': [attachment: NonNullable<ChatterTimelineEntry['attachment']>];
  'delete-attachment': [entry: ChatterTimelineEntry];
  'delete-message': [entry: ChatterTimelineEntry];
  'load-more-timeline': [];
  reply: [entry: ChatterTimelineEntry];
  'update-follower': [action: 'follow' | 'unfollow'];
  'select-timeline-scope': [scope: ContractV2CollaborationTimelineScope];
}>();

function forwardActivityUpdate(entry: ChatterTimelineEntry, action: 'done' | 'cancel') {
  emit('update-activity', entry, action);
}

function selectScope(value: string | number) {
  const scope = String(value) as ContractV2CollaborationTimelineScope;
  if (!scopeViews.value.some((view) => view.scope === scope)) return;
  emit('select-timeline-scope', scope);
}

function scopeCount(scope: string | number) {
  const value = props.timelineScopeCounts?.[scope as ContractV2CollaborationTimelineScope];
  return typeof value === 'number' ? value : undefined;
}

function scopeEmptyLabel(scope: string | number) {
  return collaborationTimelineScopePresentation(scope as ContractV2CollaborationTimelineScope)?.emptyLabel || '';
}


</script>

<style scoped src="./NativeCollaborationPanel.css"></style>
