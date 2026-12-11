import { computed, type ComputedRef, type Ref } from 'vue';
import {
  resolveContractV2Collaboration, resolveContractV2EffectiveFormCapabilities, resolveContractV2PageAccessVerdict,
  type ContractV2NormalizedStore,
} from '../../app/contracts/v2';
import { hasRecordFormOperation } from '../../../../../packages/schema/src/recordFormCapabilities';
import type { ContractV2CollaborationTimelineScope } from '../../app/contracts/v2/types';
import type { NativeChatterAction } from './types';
import type { ChatterTimelineEntry, CollaborationFollower, CollaborationUserOption } from '../../api/chatter';
import type { PendingNativeAttachment } from './useNativeAttachmentRuntime';
import type { PendingMessageAttachment } from './useNativeChatterRuntime';
import type { NativeCollaborationPanelListeners, NativeCollaborationPanelProps } from './NativeCollaborationPanel.vue';
import {
  collaborationActionAllowsNotificationRecipients,
  collaborationActionDeclaresField,
} from './professionalCollaborationModel';
import {
  activeChatterPlaceholder as activeChatterPlaceholderFromMode,
  activeChatterPostingLabel as activeChatterPostingLabelFromMode,
  activeChatterSubmitLabel as activeChatterSubmitLabelFromMode,
  nativeActivityFieldLabel,
  nativeAttachmentAcceptedTypes as nativeAttachmentAcceptedTypesFromContract,
  nativeAttachmentContractOrNull,
  nativeAttachmentLabel,
  nativeAttachmentLabelsFromContract,
  nativeAttachmentMaxBytes as nativeAttachmentMaxBytesFromContract,
  nativeAttachmentUploadEnabled as nativeAttachmentUploadEnabledFromContract,
  nativeChatterActionsFromContract,
  nativeCollaborationUnavailableMessage as nativeCollaborationUnavailableMessageFromState,
  resolveNativeAttachmentContract,
  resolveNativeFollowerContract,
  resolveNativeTimelineContract,
  resolveNativeCollaborationUserSearchIntent,
  resolveNativeChatterContract,
} from './collaborationContract';

type MutableRef<T = unknown> = Ref<T>;

export function useRecordCollaborationPresentation(context: {
  v2ContractStore: Ref<ContractV2NormalizedStore | null>;
  recordId: ComputedRef<number | null>;
  model: ComputedRef<string>;
  renderProfile: ComputedRef<string>;
  saveLabel: ComputedRef<string>;
  configurationPreview?: ComputedRef<boolean>;
  busy: ComputedRef<boolean>;
  activeChatterMode: MutableRef<string>;
  activeChatterLabel: MutableRef<string>;
  chatterDraft: MutableRef<string>;
  replyTarget: MutableRef<{ id: number; author: string; body: string; intent: 'chatter.post' } | null>;
  activitySummary: MutableRef<string>;
  activityDeadline: MutableRef<string>;
  activityNote: MutableRef<string>;
  collaborationUserQuery: MutableRef<string>;
  collaborationUserOptions: MutableRef<CollaborationUserOption[]>;
  collaborationUserChoices: ComputedRef<CollaborationUserOption[]>;
  collaborationUsersLoading: MutableRef<boolean>;
  selectedMentionUsers: ComputedRef<CollaborationUserOption[]>;
  activityAssigneeId: MutableRef<number>;
  chatterPosting: MutableRef<boolean>;
  chatterError: MutableRef<string>;
  chatterUnavailable: MutableRef<boolean>;
  chatterTimeline: MutableRef<ChatterTimelineEntry[]>;
  activeTimelineScope: MutableRef<ContractV2CollaborationTimelineScope | null>;
  timelineScopeCounts: ComputedRef<Partial<Record<ContractV2CollaborationTimelineScope, number>>>;
  chatterTimelineHasMore: MutableRef<boolean>;
  chatterTimelineLoading: MutableRef<boolean>;
  activityUpdatingIds: MutableRef<number[]>;
  messageDeletingIds: MutableRef<number[]>;
  followers: MutableRef<CollaborationFollower[]>;
  followerCount: MutableRef<number>;
  isFollowing: MutableRef<boolean>;
  canFollow: MutableRef<boolean>;
  canUnfollow: MutableRef<boolean>;
  followersLoading: MutableRef<boolean>;
  followerError: MutableRef<string>;
  attachmentError: MutableRef<string>;
  attachmentUploading: MutableRef<boolean>;
  attachmentDeletingIds: MutableRef<number[]>;
  pendingNativeAttachments: MutableRef<PendingNativeAttachment[]>;
  messageAttachmentFiles: MutableRef<PendingMessageAttachment[]>;
  onNativeAttachmentSelected: NativeCollaborationPanelListeners['attachment-selected'];
  closeNativeChatterComposer: NativeCollaborationPanelListeners['close-composer'];
  loadCollaborationUsers: NativeCollaborationPanelListeners['load-users'];
  openNativeChatterAction: NativeCollaborationPanelListeners['open-action'];
  openNativeAttachment: NativeCollaborationPanelListeners['open-attachment'];
  deleteNativeAttachment: NativeCollaborationPanelListeners['delete-attachment'];
  deleteNativeMessage: NativeCollaborationPanelListeners['delete-message'];
  removeMentionUser: NativeCollaborationPanelListeners['remove-mention-user'];
  selectMessageAttachment: NativeCollaborationPanelListeners['select-message-attachment'];
  removeMessageAttachment: NativeCollaborationPanelListeners['remove-message-attachment'];
  removePendingNativeAttachment: NativeCollaborationPanelListeners['remove-pending-attachment'];
  selectMentionUser: NativeCollaborationPanelListeners['select-mention-user'];
  sendNativeChatter: NativeCollaborationPanelListeners['send-chatter'];
  replyNativeChatter: NativeCollaborationPanelListeners['reply'];
  updateNativeActivity: NativeCollaborationPanelListeners['update-activity'];
  loadMoreNativeChatterTimeline: NativeCollaborationPanelListeners['load-more-timeline'];
  selectTimelineScope: NativeCollaborationPanelListeners['select-timeline-scope'];
  updateNativeFollower: NativeCollaborationPanelListeners['update-follower'];
}) {
  const runtimeCollaborationContract = computed(() => resolveContractV2Collaboration(context.v2ContractStore.value));
  const nativeChatterContract = computed(() => resolveNativeChatterContract(runtimeCollaborationContract.value));
  const nativeAttachmentContract = computed(() => resolveNativeAttachmentContract(runtimeCollaborationContract.value));
  const nativeFollowerContract = computed(() => resolveNativeFollowerContract(runtimeCollaborationContract.value));
  const nativeTimelineContract = computed(() => resolveNativeTimelineContract(runtimeCollaborationContract.value));
  const nativeUserSearchIntent = computed(() => resolveNativeCollaborationUserSearchIntent(runtimeCollaborationContract.value));
  const nativeChatterActions = computed<NativeChatterAction[]>(() => nativeChatterActionsFromContract(nativeChatterContract.value, {
    recordId: context.recordId.value,
    model: context.model.value,
  }));
  const nativeAttachments = computed(() => nativeAttachmentContractOrNull(nativeAttachmentContract.value));
  const nativeChatterTitle = computed(() => String(nativeChatterContract.value?.label || '').trim());
  const nativeCollaborationTitle = computed(() => nativeChatterTitle.value || '协作日志');
  const nativeCollaborationUnavailableMessage = computed(() => nativeCollaborationUnavailableMessageFromState({
    recordId: context.recordId.value,
    model: context.model.value,
    renderProfile: context.renderProfile.value,
    hasAttachments: Boolean(nativeAttachments.value),
    saveLabel: context.saveLabel.value,
    authorityDenied: context.chatterUnavailable.value,
  }));
  const activeChatterSubmitLabel = computed(() => activeChatterSubmitLabelFromMode(context.activeChatterMode.value, context.activeChatterLabel.value));
  const activeChatterPostingLabel = computed(() => activeChatterPostingLabelFromMode(context.activeChatterMode.value));
  const activeChatterPlaceholder = computed(() => activeChatterPlaceholderFromMode(context.activeChatterMode.value));
  const activeChatterIsActivity = computed(() => context.activeChatterMode.value === 'activity');
  const activeChatterAction = computed(() => nativeChatterActions.value.find((item) => (
    item.mode === context.activeChatterMode.value
    && item.label === context.activeChatterLabel.value
  )) || null);
  const activeActivityAction = computed(() => activeChatterAction.value?.mode === 'activity'
    ? activeChatterAction.value
    : null);
  const messageAction = computed(() => nativeChatterActions.value.find((item) => item.mode === 'message' && item.enabled) || null);
  const activityFieldLabel = (name: string, fallback: string) => nativeActivityFieldLabel(activeActivityAction.value, name, fallback);
  const activitySummaryLabel = computed(() => activityFieldLabel('summary', '摘要'));
  const activityDeadlineLabel = computed(() => activityFieldLabel('date_deadline', '截止日期'));
  const activityNoteLabel = computed(() => activityFieldLabel('note', '备注'));
  const activitySummaryPlaceholder = computed(() => '填写需要跟进的计划事项');
  const activityNotePlaceholder = computed(() => '补充计划背景、办理要求或注意事项');
  const activityAssigneeOptions = computed(() => context.collaborationUserOptions.value);
  const activityAssigneeLabel = computed(() => activityFieldLabel('user_id', '指派给'));
  const activityAssigneeEnabled = computed(() => (
    collaborationActionDeclaresField(activeActivityAction.value, 'user_id')
  ));
  const isNativeChatterSubmitDisabled = computed(() => context.chatterPosting.value
    || (context.activeChatterMode.value === 'activity' ? !context.activitySummary.value.trim() : !context.chatterDraft.value.trim()));
  const nativeAttachmentLabels = computed<Record<string, string>>(() => nativeAttachmentLabelsFromContract(nativeAttachments.value));
  const resolveNativeAttachmentLabel = (key: string, fallback: string) => nativeAttachmentLabel(nativeAttachmentLabels.value, key, fallback);
  const nativeAttachmentUploadLabel = computed(() => resolveNativeAttachmentLabel('upload', '上传附件'));
  const nativeAttachmentUploadingLabel = computed(() => resolveNativeAttachmentLabel('uploading', '上传中...'));
  const nativeAttachmentViewLabel = computed(() => resolveNativeAttachmentLabel('view', '查看'));
  const nativeAttachmentMaxBytes = computed(() => nativeAttachmentMaxBytesFromContract(nativeAttachments.value));
  const nativeAttachmentAcceptedTypes = computed(() => nativeAttachmentAcceptedTypesFromContract(nativeAttachments.value) || []);
  const nativeAttachmentUploadEnabled = computed(() => {
    const store = context.v2ContractStore.value;
    return !context.configurationPreview?.value && !resolveContractV2PageAccessVerdict(store).blocked
      && hasRecordFormOperation(resolveContractV2EffectiveFormCapabilities(store), context.recordId.value ? 'write' : 'create')
      && nativeAttachmentUploadEnabledFromContract(nativeAttachments.value);
  });
  const notificationRecipientsEnabled = computed(() => (
    collaborationActionAllowsNotificationRecipients(messageAction.value)
  ));
  const nativeCollaborationPanelProps = computed<NativeCollaborationPanelProps>(() => ({
    readonly: context.configurationPreview?.value === true,
    actions: context.configurationPreview?.value ? [] : nativeChatterActions.value, activityAssigneeId: context.activityAssigneeId.value,
    activityAssigneeLabel: activityAssigneeLabel.value, activityAssigneeOptions: activityAssigneeOptions.value,
    activityDeadline: context.activityDeadline.value, activityDeadlineLabel: activityDeadlineLabel.value,
    activityNote: context.activityNote.value, activityNoteLabel: activityNoteLabel.value,
    activityNotePlaceholder: activityNotePlaceholder.value, activitySummary: context.activitySummary.value,
    activitySummaryLabel: activitySummaryLabel.value, activitySummaryPlaceholder: activitySummaryPlaceholder.value,
    activeIsActivity: activeChatterIsActivity.value, activeMode: context.activeChatterMode.value,
    activePlaceholder: activeChatterPlaceholder.value, activePostingLabel: activeChatterPostingLabel.value,
    activeSubmitLabel: activeChatterSubmitLabel.value, activityUpdatingIds: context.activityUpdatingIds.value,
    attachmentError: context.attachmentError.value, attachmentUploadLabel: nativeAttachmentUploadLabel.value,
    attachmentUploading: context.attachmentUploading.value, attachmentUploadingLabel: nativeAttachmentUploadingLabel.value,
    attachmentDeletingIds: context.attachmentDeletingIds.value,
    messageDeletingIds: context.messageDeletingIds.value,
    attachmentUploadEnabled: nativeAttachmentUploadEnabled.value,
    attachmentAcceptedTypes: nativeAttachmentAcceptedTypes.value,
    attachmentViewLabel: nativeAttachmentViewLabel.value, busy: context.busy.value, chatterDraft: context.chatterDraft.value,
    followerEnabled: Boolean(nativeFollowerContract.value), followerLabel: nativeFollowerContract.value?.label || '关注者',
    followers: context.followers.value, followerCount: context.followerCount.value, isFollowing: context.isFollowing.value,
    canFollow: !context.configurationPreview?.value && context.canFollow.value, canUnfollow: !context.configurationPreview?.value && context.canUnfollow.value, followersLoading: context.followersLoading.value,
    followerError: context.followerError.value, followLabel: nativeFollowerContract.value?.actions.follow.label || '关注',
    unfollowLabel: nativeFollowerContract.value?.actions.unfollow.label || '取消关注',
    notificationRecipientsEnabled: notificationRecipientsEnabled.value,
    activityAssigneeEnabled: activityAssigneeEnabled.value,
    chatterError: context.chatterError.value, replyTarget: context.replyTarget.value, collaborationUserChoices: context.collaborationUserChoices.value,
    collaborationUserQuery: context.collaborationUserQuery.value, hasAttachments: Boolean(nativeAttachments.value),
    pendingAttachments: context.pendingNativeAttachments.value, posting: context.chatterPosting.value,
    messageAttachmentFiles: context.messageAttachmentFiles.value,
    messageAttachmentUploadLabel: nativeAttachmentUploadLabel.value,
    messageAttachmentAcceptedTypes: nativeAttachmentAcceptedTypes.value,
    selectedMentionUsers: context.selectedMentionUsers.value, submitDisabled: isNativeChatterSubmitDisabled.value,
    activeTimelineScope: context.activeTimelineScope.value,
    timelineScopeCounts: context.timelineScopeCounts.value,
    timelineScopes: nativeTimelineContract.value?.scopes || [],
    timeline: context.configurationPreview?.value ? context.chatterTimeline.value.map((entry) => ({ ...entry,
      activity: entry.activity ? { ...entry.activity, can_complete: false, can_cancel: false } : undefined,
      attachment: entry.attachment ? { ...entry.attachment, can_delete: false } : undefined,
      message: entry.message ? { ...entry.message, can_reply: false, can_delete: false } : undefined,
    })) : context.chatterTimeline.value,
    timelineHasMore: context.chatterTimelineHasMore.value,
    timelineLoading: context.chatterTimelineLoading.value, title: nativeCollaborationTitle.value,
    unavailableMessage: nativeCollaborationUnavailableMessage.value, usersLoading: context.collaborationUsersLoading.value,
    userSearchEnabled: nativeUserSearchIntent.value === 'collaboration.users.search',
  }));
  const nativeCollaborationPanelListeners: NativeCollaborationPanelListeners = {
    'attachment-selected': context.onNativeAttachmentSelected, 'close-composer': context.closeNativeChatterComposer,
    'load-users': context.loadCollaborationUsers, 'open-action': context.openNativeChatterAction,
    'load-more-timeline': context.loadMoreNativeChatterTimeline,
    'select-timeline-scope': context.selectTimelineScope,
    'open-attachment': context.openNativeAttachment, 'delete-attachment': context.deleteNativeAttachment,
    'delete-message': context.deleteNativeMessage,
    'remove-mention-user': context.removeMentionUser,
    'select-message-attachment': context.selectMessageAttachment,
    'remove-message-attachment': context.removeMessageAttachment,
    'remove-pending-attachment': context.removePendingNativeAttachment,
    'select-activity-assignee': (id) => { context.activityAssigneeId.value = id; },
    'select-mention-user': context.selectMentionUser, 'send-chatter': context.sendNativeChatter,
    reply: context.replyNativeChatter,
    'update-follower': context.updateNativeFollower,
    'update-activity': context.updateNativeActivity, 'update:activityDeadline': (value) => { context.activityDeadline.value = value; },
    'update:activityNote': (value) => { context.activityNote.value = value; },
    'update:activitySummary': (value) => { context.activitySummary.value = value; },
    'update:chatterDraft': (value) => { context.chatterDraft.value = value; },
    'update:collaborationUserQuery': (value) => { context.collaborationUserQuery.value = value; },
  };
  return {
    activeChatterAction,
    messageAction,
    activeActivityAction,
    nativeAttachmentMaxBytes,
    nativeAttachmentAcceptedTypes,
    nativeAttachmentUploadEnabled,
    nativeFollowerContract,
    nativeChatterActions,
    nativeAttachments,
    nativeCollaborationPanelProps,
    nativeCollaborationPanelListeners,
    resolveNativeAttachmentLabel,
  };
}
