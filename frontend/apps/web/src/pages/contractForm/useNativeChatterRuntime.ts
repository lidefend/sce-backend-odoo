import {
  isAttachmentContinuationConflict, readAnchoredAttachmentContinuation, resolveAttachmentTimelinePaging,
  type AttachmentContinuation,
} from '../../../../../packages/schema/src/attachmentTimelineWire';
import { canonicalIntentRequestValue } from '../../api/intentRequestIdentity';
import type { UploadParentAttachment } from './nativeAttachmentUpload';
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import {
  fetchChatterTimeline,
  deleteChatterMessage,
  fetchCollaborationFollowers,
  pollCollaborationEvents,
  postChatterMessage,
  scheduleChatterActivity,
  searchCollaborationUsers,
  updateChatterActivity,
  updateCollaborationFollower,
  type ChatterTimelineEntry,
  type CollaborationUserOption,
  type CollaborationFollower,
} from '../../api/chatter';
import { fileToBase64 } from '../../api/files';
import { createContextRequestOwner, onContextEpochChange } from '../../app/contextEpoch';
import type { ContractV2CollaborationTimelineScope } from '../../app/contracts/v2/types';
import { canDeleteCollaborationMessage, canExecuteCollaborationCreateAction, canUpdateCollaborationActivity, collaborationActionAllowsNotificationRecipients, isCollaborationAuthorityAbsence, mergeCollaborationUserOptions } from './professionalCollaborationModel';
import {
  nativeAttachmentAcceptedTypes,
  nativeAttachmentLabel,
  nativeAttachmentLabelsFromContract,
  nativeAttachmentMaxBytes,
  nativeAttachmentMimetypeAllowed,
  type NativeFollowerContract,
  type NativeTimelineContract,
} from './collaborationContract';
import {
  collaborationPollCanRun,
  collaborationPollRefreshesTimeline,
  decodeCollaborationPollResponse,
  type NativeCollaborationEventsContract,
} from './collaborationRealtime';
import type { NativeChatterAction } from './types';

type ConfirmChatterMutation = (owner: object) => Promise<boolean>;

type TimelineScopeState = {
  entries: ChatterTimelineEntry[];
  hasMore: boolean;
  nextOffset: number;
  attachmentKey: string;
  attachmentContinuation: AttachmentContinuation | null;
  loading: boolean;
  loaded: boolean;
  total: number | null;
};

export type PendingMessageAttachment = {
  key: string;
  name: string;
  size: number;
  file: File;
  uploadedId?: number;
};

function emptyTimelineScopeState(): TimelineScopeState {
  return {
    entries: [],
    hasMore: false,
    nextOffset: 0,
    attachmentKey: '',
    attachmentContinuation: null,
    loading: false,
    loaded: false,
    total: null,
  };
}

function nextBusinessDateInputValue() {
  const date = new Date();
  date.setDate(date.getDate() + 1);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function activityEntryId(entry: ChatterTimelineEntry) {
  return Number(entry.activity?.id || entry.id || 0);
}

export function useNativeChatterRuntime(params: {
  model: () => string;
  recordId: () => number;
  activeChatterAction: () => NativeChatterAction | null;
  followerContract: () => NativeFollowerContract | null;
  timelineContract: () => NativeTimelineContract | null;
  eventsContract: () => NativeCollaborationEventsContract | null;
  userSearchIntent: () => 'collaboration.users.search' | null;
  attachmentContract: () => Record<string, unknown> | null;
  canUploadMessageAttachment: () => boolean;
  attachmentPagingDeclaration?: () => unknown;
  attachmentReadContext?: () => Record<string, unknown>;
  uploadAttachment: UploadParentAttachment;
  active?: () => boolean;
  surfaceIdentity: () => string;
  dismissConfirmation?: (owner: object) => void;
}) {
  const activeMode = ref('');
  const activeLabel = ref('');
  const draft = ref('');
  const activitySummary = ref('');
  const activityDeadline = ref('');
  const activityNote = ref('');
  const userQuery = ref('');
  const userOptions = ref<CollaborationUserOption[]>([]);
  const usersLoading = ref(false);
  const selectedMentionUserIds = ref<number[]>([]);
  const activityAssigneeId = ref(0);
  const posting = ref(false);
  const error = ref('');
  const unavailable = ref(false);
  const activeTimelineScope = ref<ContractV2CollaborationTimelineScope | null>(null);
  const timelineStates = reactive<Record<ContractV2CollaborationTimelineScope, TimelineScopeState>>({
    activity: emptyTimelineScopeState(),
    todo: emptyTimelineScopeState(),
    attachments: emptyTimelineScopeState(),
    audit: emptyTimelineScopeState(),
  });
  const activityUpdatingIds = ref<number[]>([]);
  const messageDeletingIds = ref<number[]>([]);
  const replyTarget = ref<{ id: number; author: string; body: string; intent: 'chatter.post' } | null>(null);
  const messageAttachmentFiles = ref<PendingMessageAttachment[]>([]);
  const followers = ref<CollaborationFollower[]>([]);
  const followerCount = ref(0);
  const isFollowing = ref(false);
  const canFollow = ref(false);
  const canUnfollow = ref(false);
  const followerReadPending = ref(false);
  const followerWritePending = ref(false);
  const followersLoading = computed(() => followerReadPending.value || followerWritePending.value);
  const followerError = ref('');
  const isActive = () => params.active?.() !== false;
  const requests = createContextRequestOwner(() => ({
    surface: params.surfaceIdentity(), model: params.model(), recordId: params.recordId(), active: isActive(),
  }));
  const isActiveRecord = (recordId: number, model: string) => (
    isActive() && !!recordId && !!model && params.recordId() === recordId && params.model() === model
  );
  const confirmationOwners = new Set<object>();
  let draftRevision = 0;
  let followersLoadedKey = '';
  let eventPollTimer: ReturnType<typeof setTimeout> | null = null;
  let eventPollInFlight = false;
  let eventPollCursor = 0;
  let eventPollRecordKey = '';

  const selectedMentionUsers = computed(() => {
    const selected = new Set(selectedMentionUserIds.value);
    return userOptions.value.filter((item) => selected.has(Number(item.id || 0)));
  });
  const userChoices = computed(() => {
    const selected = new Set(selectedMentionUserIds.value);
    return userOptions.value.filter((item) => !selected.has(Number(item.id || 0)));
  });
  const activeTimelineState = computed(() => (
    activeTimelineScope.value ? timelineStates[activeTimelineScope.value] : null
  ));
  const timeline = computed(() => activeTimelineState.value?.entries || []);
  const timelineHasMore = computed(() => activeTimelineState.value?.hasMore === true);
  const loading = computed(() => activeTimelineState.value?.loading === true);
  const timelineScopeCounts = computed<Partial<Record<ContractV2CollaborationTimelineScope, number>>>(() => {
    const counts: Partial<Record<ContractV2CollaborationTimelineScope, number>> = {};
    for (const scope of ['activity', 'todo', 'attachments', 'audit'] as const) {
      const total = timelineStates[scope].total;
      if (total !== null) counts[scope] = total;
    }
    return counts;
  });

  function clearTimelineState(scope: ContractV2CollaborationTimelineScope) {
    Object.assign(timelineStates[scope], emptyTimelineScopeState());
  }

  function clearEventPollTimer() {
    if (eventPollTimer === null) return;
    clearTimeout(eventPollTimer);
    eventPollTimer = null;
  }

  function documentIsHidden() {
    return typeof document !== 'undefined' && document.visibilityState === 'hidden';
  }

  function scheduleEventPoll(delayMs?: number) {
    clearEventPollTimer();
    if (!isActive() || eventPollInFlight) return;
    const contract = params.eventsContract();
    if (!contract) {
      if (params.timelineContract()) error.value = '协作实时契约不完整';
      return;
    }
    if (!collaborationPollCanRun({
      contract,
      active: isActive(),
      hidden: documentIsHidden(),
    })) return;
    if (!params.model() || !params.recordId()) return;
    eventPollTimer = setTimeout(() => {
      eventPollTimer = null;
      void pollEvents();
    }, delayMs ?? contract.intervalMs);
  }

  async function pollEvents() {
    if (eventPollInFlight) return;
    const contract = params.eventsContract();
    if (
      !contract
      || !collaborationPollCanRun({
        contract,
        active: isActive(),
        hidden: documentIsHidden(),
      })
    ) return;
    const model = params.model();
    const recordId = params.recordId();
    if (!model || !recordId) return;
    const recordKey = `${model}:${recordId}:${contract.intent}:${contract.intervalMs}`;
    if (eventPollRecordKey !== recordKey) {
      eventPollRecordKey = recordKey;
      eventPollCursor = contract.initialCursor;
    }
    const request = requests.begin('event-poll');
    const requestedCursor = eventPollCursor;
    eventPollInFlight = true;
    try {
      const raw = await pollCollaborationEvents({
        intent: contract.intent,
        last_event_id: requestedCursor,
      });
      if (!requests.isCurrent(request)) return;
      const response = decodeCollaborationPollResponse(raw, contract, requestedCursor);
      eventPollCursor = response.cursor;
      if (collaborationPollRefreshesTimeline({
        response,
        contract,
        model,
        recordId,
      })) {
        await loadTimeline(recordId, model);
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : '';
      if (requests.isCurrent(request) && (message.includes('契约') || message.includes('响应'))) {
        error.value = message;
      }
    } finally {
      if (requests.isCurrent(request)) {
        eventPollInFlight = false;
        scheduleEventPoll();
      }
    }
  }

  function resetEventPolling() {
    clearEventPollTimer();
    eventPollRecordKey = '';
    eventPollCursor = params.eventsContract()?.initialCursor ?? 0;
  }

  function handleVisibilityChange() {
    const contract = params.eventsContract();
    if (documentIsHidden() && contract?.pauseWhenHidden !== false) {
      clearEventPollTimer();
      return;
    }
    scheduleEventPoll(0);
  }

  async function confirmMutation(requestConfirmation: ConfirmChatterMutation, owner: object) {
    confirmationOwners.add(owner);
    try {
      return await requestConfirmation(owner);
    } finally {
      confirmationOwners.delete(owner);
    }
  }

  function dismissConfirmations() {
    confirmationOwners.forEach((owner) => params.dismissConfirmation?.(owner));
    confirmationOwners.clear();
  }

  function invalidateRequests() {
    requests.invalidate();
    dismissConfirmations();
    resetEventPolling();
    eventPollInFlight = false;
    posting.value = false;
    usersLoading.value = false;
    followerReadPending.value = false;
    followerWritePending.value = false;
    activityUpdatingIds.value = [];
    messageDeletingIds.value = [];
    for (const state of Object.values(timelineStates)) state.loading = false;
  }

  function clearForRecordLoad() {
    invalidateRequests();
    error.value = '';
    unavailable.value = false;
    activeTimelineScope.value = null;
    for (const scope of ['activity', 'todo', 'attachments', 'audit'] as const) {
      clearTimelineState(scope);
    }
    followers.value = [];
    followerCount.value = 0;
    isFollowing.value = false;
    canFollow.value = false;
    canUnfollow.value = false;
    userOptions.value = [];
    followerError.value = '';
    followersLoadedKey = '';
  }

  function closeComposer() {
    draftRevision += 1;
    requests.invalidate('users');
    requests.invalidate('open-composer');
    usersLoading.value = false;
    activeMode.value = '';
    activeLabel.value = '';
    draft.value = '';
    activitySummary.value = '';
    activityDeadline.value = '';
    activityNote.value = '';
    selectedMentionUserIds.value = [];
    activityAssigneeId.value = 0;
    userQuery.value = '';
    replyTarget.value = null;
    messageAttachmentFiles.value = [];
  }

  function resolveTimelineSelection(requestedScope?: ContractV2CollaborationTimelineScope | null) {
    const contract = params.timelineContract();
    if (!contract) return null;
    const requested = requestedScope || activeTimelineScope.value || contract.defaultScope;
    if (!contract.scopes.includes(requested)) return null;
    return { contract, scope: requested };
  }

  function attachmentTimelineAuthority(contract: NativeTimelineContract) {
    const paging = resolveAttachmentTimelinePaging(params.attachmentPagingDeclaration?.());
    const context = canonicalIntentRequestValue(params.attachmentReadContext?.() ?? {}) as Record<string, unknown>;
    return { paging, context, key: JSON.stringify([paging, contract.pageSize, context]) };
  }

  watch(() => {
    const contract = params.timelineContract();
    return contract?.scopes.includes('attachments') ? attachmentTimelineAuthority(contract).key : '';
  }, () => {
    requests.invalidate('timeline:attachments');
    clearTimelineState('attachments');
    if (activeTimelineScope.value === 'attachments') void loadTimeline();
  }, { flush: 'sync' });

  async function loadTimeline(
    targetResId = params.recordId(),
    targetModel = params.model(),
    append = false,
    requestedScope?: ContractV2CollaborationTimelineScope,
    preserveSelection = false,
  ) {
    if (!isActiveRecord(targetResId, targetModel)) return;
    const selection = resolveTimelineSelection(requestedScope);
    if (!selection) {
      activeTimelineScope.value = null;
      error.value = '协作视图契约不完整';
      return;
    }
    const { contract, scope } = selection;
    if (!preserveSelection || !activeTimelineScope.value) activeTimelineScope.value = scope;
    const state = timelineStates[scope];
    const attachment = scope === 'attachments' ? attachmentTimelineAuthority(contract) : null;
    if (attachment && !attachment.paging) {
      clearTimelineState(scope);
      error.value = '附件分页契约不完整。';
      return;
    }
    if (attachment && state.attachmentKey !== attachment.key) {
      clearTimelineState(scope);
      append = false;
    }
    if (append && (!state.hasMore || !state.nextOffset)) return;
    const continuation = append && attachment?.paging === 'anchored' ? state.attachmentContinuation : null;
    if (append && attachment?.paging === 'anchored' && (!continuation || continuation.offset !== state.nextOffset)) return;
    const offset = append ? state.nextOffset : 0;
    const request = requests.begin(`timeline:${scope}`);
    const isCurrentRequest = () => {
      const current = params.timelineContract();
      return requests.isCurrent(request)
        && (preserveSelection ? current?.scopes.includes(scope) : activeTimelineScope.value === scope)
        && (!attachment
        || (current?.scopes.includes(scope) && attachmentTimelineAuthority(current).key === attachment.key));
    };
    state.loading = true;
    if (activeTimelineScope.value === scope) error.value = '';
    try {
      const response = await fetchChatterTimeline({
        intent: contract.intent,
        model: targetModel,
        res_id: targetResId,
        limit: contract.pageSize,
        offset,
        ...(continuation ? { attachment_page_anchor: continuation.anchor } : {}),
        ...(attachment?.paging === 'anchored' ? { context: attachment.context } : {}),
        include_audit: contract.includeAudit,
        scope,
      });
      if (!isCurrentRequest()) return;
      if (
        response.scope !== scope
        || response.counts_scope !== 'scope'
        || typeof response.counts?.total !== 'number'
        || !Number.isInteger(response.counts.total)
        || response.counts.total < 0
      ) {
        throw new Error('协作视图响应与契约不一致');
      }
      const nextItems = Array.isArray(response.items) ? response.items : [];
      if (attachment?.paging === 'anchored') {
        if (!Array.isArray(response.items) || response.counts.attachments !== response.counts.total) {
          throw new Error('附件列表回执不符合当前读取范围。');
        }
        const seen = new Set(append ? state.entries.map(item => item.id) : []);
        for (const item of nextItems) {
          if (item.type !== 'attachment' || typeof item.id !== 'number' || !Number.isSafeInteger(item.id) || item.id <= 0
            || item.attachment?.id !== item.id || seen.has(item.id)) {
            throw new Error('附件列表回执缺少有效且唯一的附件身份。');
          }
          seen.add(item.id);
        }
        state.attachmentContinuation = readAnchoredAttachmentContinuation(
          response.paging, offset, contract.pageSize, nextItems.length, response.counts.total,
        );
      }
      if (attachment) state.attachmentKey = attachment.key;
      unavailable.value = false;
      if (append) {
        const merged = new Map(state.entries.map(item => [item.key, item]));
        nextItems.forEach(item => merged.set(item.key, item));
        state.entries = Array.from(merged.values());
      } else {
        state.entries = nextItems;
      }
      state.hasMore = Boolean(response.paging?.has_more);
      state.nextOffset = Number(response.paging?.next_offset || 0);
      state.total = response.counts.total;
      state.loaded = true;
      scheduleEventPoll(0);
      const followerKey = `${targetModel}:${targetResId}`;
      if (!append && activeTimelineScope.value === scope && !followersLoading.value && followersLoadedKey !== followerKey) {
        await loadFollowers(targetResId, targetModel);
      }
    } catch (err) {
      if (!isCurrentRequest()) return;
      if (isCollaborationAuthorityAbsence(err)) {
        unavailable.value = true;
        error.value = '';
        activeTimelineScope.value = null;
        for (const timelineScope of ['activity', 'todo', 'attachments', 'audit'] as const) {
          requests.invalidate(`timeline:${timelineScope}`);
          clearTimelineState(timelineScope);
        }
        return;
      }
      if (preserveSelection) {
        state.loaded = false;
        state.total = null;
        if (activeTimelineScope.value !== scope) return;
      }
      if (continuation && isAttachmentContinuationConflict(err)) {
        clearTimelineState(scope);
        await loadTimeline(targetResId, targetModel, false, scope);
      } else {
        error.value = err instanceof Error ? err.message : '协作记录加载失败';
      }
    } finally {
      if (requests.isCurrent(request)) state.loading = false;
    }
  }

  async function loadFollowers(targetResId = params.recordId(), targetModel = params.model()) {
    if (!isActiveRecord(targetResId, targetModel)) return;
    const contract = params.followerContract();
    const request = requests.begin('follower-read');
    if (!contract) {
      followerReadPending.value = false;
      followers.value = [];
      followerCount.value = 0;
      isFollowing.value = false;
      canFollow.value = false;
      canUnfollow.value = false;
      followerError.value = '';
      return;
    }
    followerReadPending.value = true;
    followerError.value = '';
    try {
      const response = await fetchCollaborationFollowers({
        intent: contract.listIntent as 'chatter.followers.list',
        model: targetModel,
        res_id: targetResId,
      });
      if (!requests.isCurrent(request)) return;
      followers.value = Array.isArray(response.items) ? response.items : [];
      followerCount.value = Number(response.count || followers.value.length || 0);
      isFollowing.value = response.is_following === true;
      canFollow.value = contract.actions.follow.enabled === true && response.can_follow === true;
      canUnfollow.value = contract.actions.unfollow.enabled === true && response.can_unfollow === true;
      followersLoadedKey = `${targetModel}:${targetResId}`;
    } catch (err) {
      if (!requests.isCurrent(request)) return;
      followerError.value = err instanceof Error ? err.message : '关注者加载失败';
      canFollow.value = false;
      canUnfollow.value = false;
      followersLoadedKey = '';
    } finally {
      if (requests.isCurrent(request)) followerReadPending.value = false;
    }
  }

  async function updateFollower(action: 'follow' | 'unfollow') {
    const contract = params.followerContract();
    const allowed = action === 'follow'
      ? contract?.actions.follow.enabled === true && canFollow.value === true
      : contract?.actions.unfollow.enabled === true && canUnfollow.value === true;
    const recordId = params.recordId();
    const model = params.model();
    if (!allowed || !isActiveRecord(recordId, model) || followersLoading.value) return;
    const request = requests.begin('follower-write');
    followerWritePending.value = true;
    followerError.value = '';
    try {
      await updateCollaborationFollower({
        intent: contract?.updateIntent as 'chatter.followers.update',
        model,
        res_id: recordId,
        action,
      });
      if (requests.isCurrent(request)) await loadFollowers(recordId, model);
    } catch (err) {
      if (requests.isCurrent(request)) followerError.value = err instanceof Error ? err.message : '关注状态更新失败';
    } finally {
      if (requests.isCurrent(request)) followerWritePending.value = false;
    }
  }

  async function loadMoreTimeline() {
    const scope = activeTimelineScope.value;
    if (!scope || loading.value || !timelineHasMore.value) return;
    await loadTimeline(params.recordId(), params.model(), true, scope);
  }

  async function selectTimelineScope(scope: ContractV2CollaborationTimelineScope) {
    if (!isActive()) return;
    const selection = resolveTimelineSelection(scope);
    if (!selection || selection.scope !== scope) {
      error.value = '协作视图契约不完整';
      return;
    }
    activeTimelineScope.value = scope;
    error.value = '';
    const state = timelineStates[scope];
    if (!state.loaded && !state.loading) {
      await loadTimeline(params.recordId(), params.model(), false, scope);
    }
  }

  async function loadUsers(query = userQuery.value) {
    if (!isActive() || query !== userQuery.value) return;
    const request = requests.begin('users');
    const intent = params.userSearchIntent();
    if (intent !== 'collaboration.users.search') {
      userOptions.value = [];
      usersLoading.value = false;
      return;
    }
    usersLoading.value = true;
    try {
      const response = await searchCollaborationUsers({ intent, query });
      if (!requests.isCurrent(request)) return;
      const items = Array.isArray(response.items) ? response.items : [];
      userOptions.value = mergeCollaborationUserOptions(
        userOptions.value,
        items,
        selectedMentionUserIds.value,
      );
    } catch (err) {
      if (requests.isCurrent(request)) error.value = err instanceof Error ? err.message : '协作人员加载失败';
    } finally {
      if (requests.isCurrent(request)) usersLoading.value = false;
    }
  }

  function selectMentionUser(user: CollaborationUserOption) {
    const id = Number(user.id || 0);
    if (!id || selectedMentionUserIds.value.includes(id)) return;
    selectedMentionUserIds.value = [...selectedMentionUserIds.value, id];
    userQuery.value = '';
  }

  function removeMentionUser(id: number) {
    selectedMentionUserIds.value = selectedMentionUserIds.value.filter((item) => Number(item) !== Number(id));
  }

  async function openAction(action: NativeChatterAction) {
    if (!isActive()) return;
    const request = requests.begin('open-composer');
    error.value = '';
    const mode = action.mode || action.intent;
    if (canExecuteCollaborationCreateAction(action, mode)) {
      if (activeMode.value && activeMode.value !== mode) {
        messageAttachmentFiles.value = [];
      }
      replyTarget.value = null;
      activeMode.value = mode;
      activeLabel.value = action.label;
      if (mode === 'activity' && !activityDeadline.value) activityDeadline.value = nextBusinessDateInputValue();
      if (!timeline.value.length && !loading.value) await loadTimeline();
      const needsUserDirectory = mode === 'activity'
        || collaborationActionAllowsNotificationRecipients(action);
      if (requests.isCurrent(request) && activeMode.value === mode && needsUserDirectory
        && !userOptions.value.length && !usersLoading.value) await loadUsers();
      return;
    }
    activeMode.value = '';
    activeLabel.value = action.label;
    error.value = `${action.label} 缺少可执行配置`;
  }

  async function openReply(entry: ChatterTimelineEntry) {
    if (!isActive()) return;
    requests.invalidate('open-composer');
    const messageId = Number(entry.message?.id || entry.id || 0);
    if (entry.type !== 'message' || entry.message?.can_reply !== true
      || entry.message.reply_intent !== 'chatter.post' || !messageId) return;
    activeMode.value = 'message';
    activeLabel.value = '回复消息';
    replyTarget.value = {
      id: messageId,
      author: String(entry.message?.author_name || entry.typeLabel || '消息').trim(),
      body: String(entry.body || entry.title || '').trim(),
      intent: 'chatter.post',
    };
    error.value = '';
    if (!userOptions.value.length && !usersLoading.value) await loadUsers();
  }

  function validateMessageAttachment(file: File) {
    if (!params.canUploadMessageAttachment()) {
      error.value = '当前页面未授权上传附件';
      return false;
    }
    const attachment = params.attachmentContract();
    const labels = nativeAttachmentLabelsFromContract(attachment);
    if (file.size > nativeAttachmentMaxBytes(attachment)) {
      error.value = nativeAttachmentLabel(labels, 'size_exceeded', '文件过大');
      return false;
    }
    const acceptedTypes = nativeAttachmentAcceptedTypes(attachment) || [];
    if (!nativeAttachmentMimetypeAllowed(file.type || 'application/octet-stream', acceptedTypes)) {
      error.value = nativeAttachmentLabel(labels, 'type_not_allowed', '文件类型不允许');
      return false;
    }
    return true;
  }

  function selectMessageAttachment(file: File | null) {
    if (
      !file
      || !isActive()
      || (activeMode.value !== 'message' && activeMode.value !== 'note')
      || !params.recordId()
      || !params.model()
    ) return;
    if (!validateMessageAttachment(file)) return;
    messageAttachmentFiles.value = [
      ...messageAttachmentFiles.value,
      {
        key: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
        name: file.name,
        size: file.size,
        file,
      },
    ];
    error.value = '';
  }

  function removeMessageAttachment(key: string) {
    messageAttachmentFiles.value = messageAttachmentFiles.value.filter((item) => item.key !== key);
  }

  async function scheduleActivity() {
    const recordId = params.recordId();
    const model = params.model();
    if (!isActiveRecord(recordId, model) || posting.value) return;
    const action = params.activeChatterAction();
    if (!canExecuteCollaborationCreateAction(action, 'activity')) return;
    const intent = action?.payload?.execute_intent;
    if (intent !== 'chatter.activity.schedule') return;
    const summary = activitySummary.value.trim();
    if (!summary) {
      error.value = '请填写计划事项';
      return;
    }
    const request = requests.begin('composer-write');
    const revision = draftRevision;
    posting.value = true;
    error.value = '';
    try {
      await scheduleChatterActivity({
        intent,
        model,
        res_id: recordId,
        summary,
        note: activityNote.value.trim(),
        date_deadline: activityDeadline.value,
        activity_type_xmlid: String(action?.payload?.activity_type_xmlid || '').trim() || undefined,
        user_id: activityAssigneeId.value || undefined,
      });
      if (!requests.isCurrent(request)) return;
      if (revision === draftRevision) {
        activitySummary.value = '';
        activityDeadline.value = '';
        activityNote.value = '';
        activityAssigneeId.value = 0;
      }
      await loadTimeline(recordId, model);
    } catch (err) {
      if (requests.isCurrent(request) && revision === draftRevision) {
        error.value = err instanceof Error ? err.message : '计划事项创建失败';
      }
    } finally {
      if (requests.isCurrent(request)) posting.value = false;
    }
  }

  async function send() {
    if (activeMode.value === 'activity') {
      await scheduleActivity();
      return;
    }
    const action = params.activeChatterAction();
    const exactReplyAuthorized = replyTarget.value?.intent === 'chatter.post' && replyTarget.value.id > 0;
    if (!exactReplyAuthorized && !canExecuteCollaborationCreateAction(action, activeMode.value)) return;
    const intent = replyTarget.value?.intent ?? action?.payload?.execute_intent;
    if (intent !== 'chatter.post') return;
    const body = draft.value.trim();
    const recordId = params.recordId();
    const model = params.model();
    if (!body || !isActiveRecord(recordId, model) || posting.value) return;
    const request = requests.begin('composer-write');
    const revision = draftRevision;
    const ownsDraft = () => requests.isCurrent(request) && revision === draftRevision;
    const mode = activeMode.value === 'note' ? 'note' : 'message';
    const payload = {
      intent,
      model,
      res_id: recordId,
      body,
      subject: activeLabel.value,
      mode,
      mention_user_ids: mode === 'note' ? [] : [...selectedMentionUserIds.value],
      parent_id: replyTarget.value?.id,
    } as const;
    const attachments = [...messageAttachmentFiles.value];
    const checkPostAuthority = () => {
      if (exactReplyAuthorized) return;
      const currentAction = params.activeChatterAction();
      if (currentAction?.key !== action?.key || !canExecuteCollaborationCreateAction(currentAction, mode)) {
        throw new Error('当前协作动作已不可执行');
      }
    };
    posting.value = true;
    error.value = '';
    try {
      const attachmentLabels = nativeAttachmentLabelsFromContract(params.attachmentContract());
      const attachmentIds: number[] = [];
      for (const item of attachments) {
        let uploadedId = Number(item.uploadedId || 0);
        if (!uploadedId) {
          if (!validateMessageAttachment(item.file)) return;
          const { data, mimetype } = await fileToBase64(item.file);
          if (!ownsDraft()) return;
          checkPostAuthority();
          if (!validateMessageAttachment(item.file)) return;
          const uploaded = await params.uploadAttachment({ model, res_id: recordId, name: item.name, mimetype, data }, () => {
            if (!ownsDraft() || !validateMessageAttachment(item.file)) return false;
            checkPostAuthority();
            return true;
          });
          if (!uploaded) return;
          if (!requests.isCurrent(request)) return;
          uploadedId = Number(uploaded?.id || 0);
          if (!uploadedId) {
            throw new Error(nativeAttachmentLabel(attachmentLabels, 'upload_failed', '附件上传失败'));
          }
          item.uploadedId = uploadedId;
          if (!ownsDraft()) return;
          if (uploaded?.warning) throw new Error(uploaded.warning);
        }
        attachmentIds.push(uploadedId);
      }
      checkPostAuthority();
      await postChatterMessage({ ...payload, attachment_ids: attachmentIds });
      if (!requests.isCurrent(request)) return;
      if (ownsDraft()) {
        draft.value = '';
        selectedMentionUserIds.value = [];
        messageAttachmentFiles.value = [];
        replyTarget.value = null;
      }
      const refreshAttachments = attachmentIds.length > 0 && Boolean(resolveTimelineSelection('attachments'));
      if (refreshAttachments) {
        requests.invalidate('timeline:attachments');
        clearTimelineState('attachments');
      }
      if (resolveTimelineSelection('activity')) {
        const refreshes = [loadTimeline(recordId, model, false, 'activity', true)];
        if (refreshAttachments && activeTimelineScope.value === 'attachments') {
          refreshes.push(loadTimeline(recordId, model, false, 'attachments', true));
        }
        await Promise.all(refreshes);
      } else {
        await loadTimeline(recordId, model);
      }
    } catch (err) {
      if (ownsDraft()) error.value = err instanceof Error ? err.message : '协作消息发送失败';
    } finally {
      if (requests.isCurrent(request)) posting.value = false;
    }
  }

  function isActivityUpdating(entry: ChatterTimelineEntry) {
    const id = activityEntryId(entry);
    return Boolean(id && activityUpdatingIds.value.includes(id));
  }

  async function updateActivity(
    entry: ChatterTimelineEntry, action: 'done' | 'cancel', requestConfirmation?: ConfirmChatterMutation,
  ) {
    const activityId = activityEntryId(entry);
    const recordId = params.recordId();
    const model = params.model();
    const intent = entry.activity?.update_intent;
    if (!activityId || !isActiveRecord(recordId, model) || intent !== 'chatter.activity.update'
      || isActivityUpdating(entry) || !canUpdateCollaborationActivity(entry, action)) return;
    const request = requests.begin(`activity-write:${activityId}`);
    activityUpdatingIds.value = [...activityUpdatingIds.value, activityId];
    error.value = '';
    try {
      if (requestConfirmation) {
        const confirmed = await confirmMutation(requestConfirmation, request);
        if (!confirmed || !requests.isCurrent(request)) return;
      }
      await updateChatterActivity({
        intent,
        model,
        res_id: recordId,
        activity_id: activityId,
        action,
        note: action === 'done' ? '计划已完成。' : undefined,
      });
      if (requests.isCurrent(request)) await loadTimeline(recordId, model);
    } catch (err) {
      if (requests.isCurrent(request)) {
        error.value = err instanceof Error ? err.message : action === 'done' ? '完成计划失败' : '取消计划失败';
      }
    } finally {
      if (requests.isCurrent(request)) {
        activityUpdatingIds.value = activityUpdatingIds.value.filter((id) => id !== activityId);
      }
    }
  }

  async function deleteMessage(entry: ChatterTimelineEntry, requestConfirmation: ConfirmChatterMutation) {
    const messageId = Number(entry.message?.id || entry.id || 0);
    const intent = entry.message?.delete_intent;
    const recordId = params.recordId();
    const model = params.model();
    if (!messageId || !isActiveRecord(recordId, model) || intent !== 'chatter.message.delete'
      || messageDeletingIds.value.includes(messageId)
      || !canDeleteCollaborationMessage(entry)) return;
    const request = requests.begin(`message-delete:${messageId}`);
    messageDeletingIds.value = [...messageDeletingIds.value, messageId];
    error.value = '';
    try {
      const confirmed = await confirmMutation(requestConfirmation, request);
      if (!confirmed || !requests.isCurrent(request)) return;
      await deleteChatterMessage({ intent, model, res_id: recordId, message_id: messageId });
      if (requests.isCurrent(request)) await loadTimeline(recordId, model);
    } catch (err) {
      if (requests.isCurrent(request)) error.value = err instanceof Error ? err.message : '删除消息失败';
    } finally {
      if (requests.isCurrent(request)) {
        messageDeletingIds.value = messageDeletingIds.value.filter((id) => id !== messageId);
      }
    }
  }

  watch(
    [activeMode, activeLabel, draft, activitySummary, activityDeadline, activityNote,
      activityAssigneeId, selectedMentionUserIds, replyTarget, messageAttachmentFiles],
    () => { draftRevision += 1; },
    { flush: 'sync' },
  );
  watch(userQuery, () => {
    requests.invalidate('users');
    usersLoading.value = false;
  }, { flush: 'sync' });

  function resetRecordSurface() {
    closeComposer();
    clearForRecordLoad();
  }

  let stopContextListener: (() => void) | undefined;
  onMounted(() => {
    // The form finishes wiring its computed identity after creating this runtime.
    watch(() => [params.surfaceIdentity(), params.model(), params.recordId(), isActive()] as const,
      ([surface, model, recordId, active], [previousSurface, previousModel, previousId]) => {
        if (surface !== previousSurface || model !== previousModel || recordId !== previousId) {
          resetRecordSurface();
        } else if (!active) {
          invalidateRequests();
        } else {
          scheduleEventPoll(0);
        }
      }, { flush: 'sync' });
    stopContextListener = onContextEpochChange(resetRecordSurface);
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange);
    }
    scheduleEventPoll(0);
  });

  onBeforeUnmount(() => {
    requests.dispose();
    dismissConfirmations();
    stopContextListener?.();
    clearEventPollTimer();
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    }
  });

  return {
    activeMode,
    activeLabel,
    draft,
    activitySummary,
    activityDeadline,
    activityNote,
    userQuery,
    userOptions,
    usersLoading,
    selectedMentionUserIds,
    selectedMentionUsers,
    userChoices,
    activityAssigneeId,
    posting,
    loading,
    error,
    unavailable,
    activeTimelineScope,
    timelineScopeCounts,
    timeline,
    timelineHasMore,
    activityUpdatingIds,
    messageDeletingIds,
    messageAttachmentFiles,
    replyTarget,
    followers,
    followerCount,
    isFollowing,
    canFollow,
    canUnfollow,
    followersLoading,
    followerError,
    clearForRecordLoad,
    closeComposer,
    loadTimeline,
    loadMoreTimeline,
    selectTimelineScope,
    loadFollowers,
    updateFollower,
    loadUsers,
    selectMentionUser,
    removeMentionUser,
    selectMessageAttachment,
    removeMessageAttachment,
    openAction,
    openReply,
    send,
    updateActivity,
    deleteMessage,
  };
}
