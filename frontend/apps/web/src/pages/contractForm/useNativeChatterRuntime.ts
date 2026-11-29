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
import { fileToBase64, uploadFile } from '../../api/files';
import type { ContractV2CollaborationTimelineScope } from '../../app/contracts/v2/types';
import { canDeleteCollaborationMessage, canExecuteCollaborationCreateAction, canUpdateCollaborationActivity, collaborationActionAllowsNotificationRecipients, isCollaborationAuthorityAbsence } from './professionalCollaborationModel';
import {
  nativeAttachmentAcceptedTypes,
  nativeAttachmentLabel,
  nativeAttachmentLabelsFromContract,
  nativeAttachmentMaxBytes,
  nativeAttachmentMimetypeAllowed,
  nativeAttachmentUploadEnabled,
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

type TimelineScopeState = {
  entries: ChatterTimelineEntry[];
  hasMore: boolean;
  nextOffset: number;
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
  active?: () => boolean;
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
  const uploadedMessageAttachmentIds = ref<number[]>([]);
  const followers = ref<CollaborationFollower[]>([]);
  const followerCount = ref(0);
  const isFollowing = ref(false);
  const canFollow = ref(false);
  const canUnfollow = ref(false);
  const followersLoading = ref(false);
  const followerError = ref('');
  let timelineRequestToken = 0;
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
    const contract = params.eventsContract();
    if (!contract) {
      if (params.timelineContract()) error.value = '协作实时契约不完整';
      return;
    }
    if (!collaborationPollCanRun({
      contract,
      active: params.active?.() !== false,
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
        active: params.active?.() !== false,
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
    const requestedCursor = eventPollCursor;
    eventPollInFlight = true;
    try {
      const raw = await pollCollaborationEvents({
        intent: contract.intent,
        last_event_id: requestedCursor,
      });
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
      if (message.includes('契约') || message.includes('响应')) {
        error.value = message;
      }
    } finally {
      eventPollInFlight = false;
      if (params.model() === model && params.recordId() === recordId) {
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

  function clearForRecordLoad() {
    resetEventPolling();
    timelineRequestToken += 1;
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
    followersLoading.value = false;
    followerError.value = '';
    followersLoadedKey = '';
  }

  function closeComposer() {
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
    uploadedMessageAttachmentIds.value = [];
  }

  function resolveTimelineSelection(requestedScope?: ContractV2CollaborationTimelineScope | null) {
    const contract = params.timelineContract();
    if (!contract) return null;
    const requested = requestedScope || activeTimelineScope.value || contract.defaultScope;
    if (!contract.scopes.includes(requested)) return null;
    return { contract, scope: requested };
  }

  async function loadTimeline(
    targetResId = params.recordId(),
    targetModel = params.model(),
    append = false,
    requestedScope?: ContractV2CollaborationTimelineScope,
  ) {
    if (!targetResId || !targetModel) return;
    const selection = resolveTimelineSelection(requestedScope);
    if (!selection) {
      activeTimelineScope.value = null;
      error.value = '协作视图契约不完整';
      return;
    }
    const { contract, scope } = selection;
    if (activeTimelineScope.value !== scope) activeTimelineScope.value = scope;
    const state = timelineStates[scope];
    if (append && (!state.hasMore || !state.nextOffset)) return;
    const requestToken = ++timelineRequestToken;
    const isCurrentRequest = () => (
      requestToken === timelineRequestToken
      && Number(params.recordId() || 0) === Number(targetResId)
      && String(params.model() || '') === String(targetModel)
      && activeTimelineScope.value === scope
    );
    state.loading = true;
    try {
      const response = await fetchChatterTimeline({
        intent: contract.intent,
        model: targetModel,
        res_id: targetResId,
        limit: contract.pageSize,
        offset: append ? state.nextOffset : 0,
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
      unavailable.value = false;
      const nextItems = Array.isArray(response.items) ? response.items : [];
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
      if (!append && followersLoadedKey !== followerKey) {
        await loadFollowers(targetResId, targetModel);
      }
    } catch (err) {
      if (!isCurrentRequest()) return;
      if (isCollaborationAuthorityAbsence(err)) {
        unavailable.value = true;
        error.value = '';
        activeTimelineScope.value = null;
        for (const timelineScope of ['activity', 'todo', 'attachments', 'audit'] as const) {
          clearTimelineState(timelineScope);
        }
      } else {
        error.value = err instanceof Error ? err.message : '协作记录加载失败';
      }
    } finally {
      state.loading = false;
    }
  }

  async function loadFollowers(targetResId = params.recordId(), targetModel = params.model()) {
    const contract = params.followerContract();
    if (!contract || !targetResId || !targetModel) {
      followers.value = [];
      followerCount.value = 0;
      isFollowing.value = false;
      canFollow.value = false;
      canUnfollow.value = false;
      followerError.value = '';
      return;
    }
    followersLoading.value = true;
    followerError.value = '';
    try {
      const response = await fetchCollaborationFollowers({
        intent: contract.listIntent as 'chatter.followers.list',
        model: targetModel,
        res_id: targetResId,
      });
      if (Number(params.recordId() || 0) !== Number(targetResId) || String(params.model() || '') !== String(targetModel)) return;
      followers.value = Array.isArray(response.items) ? response.items : [];
      followerCount.value = Number(response.count || followers.value.length || 0);
      isFollowing.value = response.is_following === true;
      canFollow.value = contract.actions.follow.enabled === true && response.can_follow === true;
      canUnfollow.value = contract.actions.unfollow.enabled === true && response.can_unfollow === true;
      followersLoadedKey = `${targetModel}:${targetResId}`;
    } catch (err) {
      followerError.value = err instanceof Error ? err.message : '关注者加载失败';
      canFollow.value = false;
      canUnfollow.value = false;
      followersLoadedKey = '';
    } finally {
      followersLoading.value = false;
    }
  }

  async function updateFollower(action: 'follow' | 'unfollow') {
    const contract = params.followerContract();
    const allowed = action === 'follow'
      ? contract?.actions.follow.enabled === true && canFollow.value === true
      : contract?.actions.unfollow.enabled === true && canUnfollow.value === true;
    const recordId = params.recordId();
    const model = params.model();
    if (!allowed || !recordId || !model || followersLoading.value) return;
    followersLoading.value = true;
    followerError.value = '';
    try {
      await updateCollaborationFollower({
        intent: contract?.updateIntent as 'chatter.followers.update',
        model,
        res_id: recordId,
        action,
      });
      await loadFollowers(recordId, model);
    } catch (err) {
      followerError.value = err instanceof Error ? err.message : '关注状态更新失败';
    } finally {
      followersLoading.value = false;
    }
  }

  async function loadMoreTimeline() {
    const scope = activeTimelineScope.value;
    if (!scope || loading.value || !timelineHasMore.value) return;
    await loadTimeline(params.recordId(), params.model(), true, scope);
  }

  async function selectTimelineScope(scope: ContractV2CollaborationTimelineScope) {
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
    const intent = params.userSearchIntent();
    if (intent !== 'collaboration.users.search') {
      userOptions.value = [];
      usersLoading.value = false;
      return;
    }
    usersLoading.value = true;
    try {
      const response = await searchCollaborationUsers({ intent, query });
      const items = Array.isArray(response.items) ? response.items : [];
      const merged = new Map<number, CollaborationUserOption>();
      userOptions.value.forEach((item) => {
        const id = Number(item.id || 0);
        if (id) merged.set(id, item);
      });
      items.forEach((item) => {
        const id = Number(item.id || 0);
        if (id) merged.set(id, item);
      });
      userOptions.value = Array.from(merged.values());
    } catch (err) {
      error.value = err instanceof Error ? err.message : '协作人员加载失败';
    } finally {
      usersLoading.value = false;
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
    error.value = '';
    const mode = action.mode || action.intent;
    if (canExecuteCollaborationCreateAction(action, mode)) {
      if (activeMode.value && activeMode.value !== mode) {
        messageAttachmentFiles.value = [];
        uploadedMessageAttachmentIds.value = [];
      }
      activeMode.value = mode;
      activeLabel.value = action.label;
      if (mode === 'activity') {
        messageAttachmentFiles.value = [];
        uploadedMessageAttachmentIds.value = [];
      }
      if (mode === 'activity' && !activityDeadline.value) activityDeadline.value = nextBusinessDateInputValue();
      if (!timeline.value.length && !loading.value) await loadTimeline();
      const needsUserDirectory = mode === 'activity'
        || collaborationActionAllowsNotificationRecipients(action);
      if (needsUserDirectory && !userOptions.value.length && !usersLoading.value) await loadUsers('');
      return;
    }
    activeMode.value = '';
    activeLabel.value = action.label;
    error.value = `${action.label} 缺少可执行配置`;
  }

  async function openReply(entry: ChatterTimelineEntry) {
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
    if (!userOptions.value.length && !usersLoading.value) await loadUsers('');
  }

  function selectMessageAttachment(file: File | null) {
    if (
      !file
      || (activeMode.value !== 'message' && activeMode.value !== 'note')
      || !params.recordId()
      || !params.model()
    ) return;
    const attachment = params.attachmentContract();
    const labels = nativeAttachmentLabelsFromContract(attachment);
    if (!nativeAttachmentUploadEnabled(attachment)) {
      error.value = '附件上传契约不完整';
      return;
    }
    if (file.size > nativeAttachmentMaxBytes(attachment)) {
      error.value = nativeAttachmentLabel(labels, 'size_exceeded', '文件过大');
      return;
    }
    const acceptedTypes = nativeAttachmentAcceptedTypes(attachment) || [];
    if (!nativeAttachmentMimetypeAllowed(file.type || 'application/octet-stream', acceptedTypes)) {
      error.value = nativeAttachmentLabel(labels, 'type_not_allowed', '文件类型不允许');
      return;
    }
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
    uploadedMessageAttachmentIds.value = messageAttachmentFiles.value
      .map((item) => Number(item.uploadedId || 0))
      .filter((id) => id > 0);
  }

  async function scheduleActivity() {
    const action = params.activeChatterAction();
    if (!canExecuteCollaborationCreateAction(action, 'activity')) return;
    const intent = action?.payload?.execute_intent;
    if (intent !== 'chatter.activity.schedule') return;
    const summary = activitySummary.value.trim();
    if (!summary) {
      error.value = '请填写计划事项';
      return;
    }
    const recordId = params.recordId();
    const model = params.model();
    if (!recordId || !model || posting.value) return;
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
      activitySummary.value = '';
      activityDeadline.value = '';
      activityNote.value = '';
      activityAssigneeId.value = 0;
      error.value = '';
      await loadTimeline();
    } catch (err) {
      error.value = err instanceof Error ? err.message : '计划事项创建失败';
    } finally {
      posting.value = false;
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
    if (!body || !recordId || !model || posting.value) return;
    posting.value = true;
    error.value = '';
    try {
      const attachmentLabels = nativeAttachmentLabelsFromContract(params.attachmentContract());
      const attachmentIds: number[] = [];
      for (const item of messageAttachmentFiles.value) {
        let uploadedId = Number(item.uploadedId || 0);
        if (!uploadedId) {
          const { data, mimetype } = await fileToBase64(item.file);
          const uploaded = await uploadFile({
            model,
            res_id: recordId,
            name: item.name,
            mimetype,
            data,
          });
          uploadedId = Number(uploaded?.id || 0);
          if (!uploadedId) {
            throw new Error(nativeAttachmentLabel(attachmentLabels, 'upload_failed', '附件上传失败'));
          }
          item.uploadedId = uploadedId;
          uploadedMessageAttachmentIds.value = [
            ...uploadedMessageAttachmentIds.value,
            uploadedId,
          ];
        }
        attachmentIds.push(uploadedId);
      }
      await postChatterMessage({
        intent,
        model,
        res_id: recordId,
        body,
        subject: activeLabel.value,
        mode: activeMode.value === 'note' ? 'note' : 'message',
        mention_user_ids: activeMode.value === 'note' ? [] : selectedMentionUserIds.value,
        attachment_ids: attachmentIds,
        parent_id: replyTarget.value?.id,
      });
      draft.value = '';
      selectedMentionUserIds.value = [];
      messageAttachmentFiles.value = [];
      uploadedMessageAttachmentIds.value = [];
      replyTarget.value = null;
      error.value = '';
      await loadTimeline();
    } catch (err) {
      error.value = err instanceof Error ? err.message : '协作消息发送失败';
    } finally {
      posting.value = false;
    }
  }

  function isActivityUpdating(entry: ChatterTimelineEntry) {
    const id = activityEntryId(entry);
    return Boolean(id && activityUpdatingIds.value.includes(id));
  }

  async function updateActivity(entry: ChatterTimelineEntry, action: 'done' | 'cancel') {
    const activityId = activityEntryId(entry);
    const recordId = params.recordId();
    const model = params.model();
    const intent = entry.activity?.update_intent;
    if (!activityId || !recordId || !model || intent !== 'chatter.activity.update'
      || isActivityUpdating(entry) || !canUpdateCollaborationActivity(entry, action)) return;
    activityUpdatingIds.value = [...activityUpdatingIds.value, activityId];
    error.value = '';
    try {
      await updateChatterActivity({
        intent,
        model,
        res_id: recordId,
        activity_id: activityId,
        action,
        note: action === 'done' ? '计划已完成。' : undefined,
      });
      await loadTimeline();
    } catch (err) {
      error.value = err instanceof Error ? err.message : action === 'done' ? '完成计划失败' : '取消计划失败';
    } finally {
      activityUpdatingIds.value = activityUpdatingIds.value.filter((id) => id !== activityId);
    }
  }

  async function deleteMessage(entry: ChatterTimelineEntry) {
    const messageId = Number(entry.message?.id || entry.id || 0);
    const intent = entry.message?.delete_intent;
    const recordId = params.recordId();
    const model = params.model();
    if (!messageId || !recordId || !model || intent !== 'chatter.message.delete'
      || messageDeletingIds.value.includes(messageId)
      || !canDeleteCollaborationMessage(entry)) return;
    messageDeletingIds.value = [...messageDeletingIds.value, messageId];
    error.value = '';
    try {
      await deleteChatterMessage({ intent, model, res_id: recordId, message_id: messageId });
      await loadTimeline(recordId, model);
    } catch (err) {
      error.value = err instanceof Error ? err.message : '删除消息失败';
    } finally {
      messageDeletingIds.value = messageDeletingIds.value.filter((id) => id !== messageId);
    }
  }

  onMounted(() => {
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange);
    }
    scheduleEventPoll(0);
  });

  onBeforeUnmount(() => {
    clearEventPollTimer();
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
    }
  });

  watch(
    () => params.active?.() !== false,
    (active) => {
      if (active) scheduleEventPoll(0);
      else clearEventPollTimer();
    },
  );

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
