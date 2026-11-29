import { computed, ref } from 'vue';
import {
  fetchChatterTimeline,
  deleteChatterMessage,
  fetchCollaborationFollowers,
  postChatterMessage,
  scheduleChatterActivity,
  searchCollaborationUsers,
  updateChatterActivity,
  updateCollaborationFollower,
  type ChatterTimelineEntry,
  type CollaborationUserOption,
  type CollaborationFollower,
} from '../../api/chatter';
import { canDeleteCollaborationMessage, canExecuteCollaborationCreateAction, canUpdateCollaborationActivity, isCollaborationAuthorityAbsence } from './professionalCollaborationModel';
import type { NativeFollowerContract, NativeTimelineContract } from './collaborationContract';
import type { NativeChatterAction } from './types';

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
  userSearchIntent: () => 'collaboration.users.search' | null;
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
  const loading = ref(false);
  const error = ref('');
  const unavailable = ref(false);
  const timeline = ref<ChatterTimelineEntry[]>([]);
  const timelineHasMore = ref(false);
  const timelineNextOffset = ref(0);
  const activityUpdatingIds = ref<number[]>([]);
  const messageDeletingIds = ref<number[]>([]);
  const replyTarget = ref<{ id: number; author: string; body: string; intent: 'chatter.post' } | null>(null);
  const followers = ref<CollaborationFollower[]>([]);
  const followerCount = ref(0);
  const isFollowing = ref(false);
  const canFollow = ref(false);
  const canUnfollow = ref(false);
  const followersLoading = ref(false);
  const followerError = ref('');
  let timelineRequestToken = 0;

  const selectedMentionUsers = computed(() => {
    const selected = new Set(selectedMentionUserIds.value);
    return userOptions.value.filter((item) => selected.has(Number(item.id || 0)));
  });
  const userChoices = computed(() => {
    const selected = new Set(selectedMentionUserIds.value);
    return userOptions.value.filter((item) => !selected.has(Number(item.id || 0)));
  });

  function clearForRecordLoad() {
    timelineRequestToken += 1;
    loading.value = false;
    error.value = '';
    unavailable.value = false;
    timeline.value = [];
    timelineHasMore.value = false;
    timelineNextOffset.value = 0;
    followers.value = [];
    followerCount.value = 0;
    isFollowing.value = false;
    canFollow.value = false;
    canUnfollow.value = false;
    followersLoading.value = false;
    followerError.value = '';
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
  }

  async function loadTimeline(targetResId = params.recordId(), targetModel = params.model(), append = false) {
    if (!targetResId || !targetModel) return;
    const contract = params.timelineContract();
    if (!contract) {
      timeline.value = [];
      timelineHasMore.value = false;
      timelineNextOffset.value = 0;
      return;
    }
    const requestToken = ++timelineRequestToken;
    const isCurrentRequest = () => (
      requestToken === timelineRequestToken
      && Number(params.recordId() || 0) === Number(targetResId)
      && String(params.model() || '') === String(targetModel)
    );
    loading.value = true;
    try {
      const response = await fetchChatterTimeline({
        intent: contract.intent,
        model: targetModel,
        res_id: targetResId,
        limit: contract.pageSize,
        offset: append ? timelineNextOffset.value : 0,
        include_audit: contract.includeAudit,
      });
      if (!isCurrentRequest()) return;
      unavailable.value = false;
      const nextItems = Array.isArray(response.items) ? response.items : [];
      if (append) {
        const merged = new Map(timeline.value.map(item => [item.key, item]));
        nextItems.forEach(item => merged.set(item.key, item));
        timeline.value = Array.from(merged.values());
      } else {
        timeline.value = nextItems;
      }
      timelineHasMore.value = Boolean(response.paging?.has_more);
      timelineNextOffset.value = Number(response.paging?.next_offset || 0);
      if (!append) await loadFollowers(targetResId, targetModel);
    } catch (err) {
      if (!isCurrentRequest()) return;
      if (isCollaborationAuthorityAbsence(err)) {
        unavailable.value = true;
        error.value = '';
        timeline.value = [];
        timelineHasMore.value = false;
        timelineNextOffset.value = 0;
      } else {
        error.value = err instanceof Error ? err.message : '协作记录加载失败';
      }
    } finally {
      if (requestToken === timelineRequestToken) loading.value = false;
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
    } catch (err) {
      followerError.value = err instanceof Error ? err.message : '关注者加载失败';
      canFollow.value = false;
      canUnfollow.value = false;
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
    if (loading.value || !timelineHasMore.value || !timelineNextOffset.value) return;
    await loadTimeline(params.recordId(), params.model(), true);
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
      activeMode.value = mode;
      activeLabel.value = action.label;
      if (mode === 'activity' && !activityDeadline.value) activityDeadline.value = nextBusinessDateInputValue();
      if (!timeline.value.length && !loading.value) await loadTimeline();
      if (!userOptions.value.length && !usersLoading.value) await loadUsers('');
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
      await postChatterMessage({
        intent,
        model,
        res_id: recordId,
        body,
        subject: activeLabel.value,
        mode: activeMode.value === 'note' ? 'note' : 'message',
        mention_user_ids: selectedMentionUserIds.value,
        parent_id: replyTarget.value?.id,
      });
      draft.value = '';
      selectedMentionUserIds.value = [];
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
    timeline,
    timelineHasMore,
    activityUpdatingIds,
    messageDeletingIds,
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
    loadFollowers,
    updateFollower,
    loadUsers,
    selectMentionUser,
    removeMentionUser,
    openAction,
    openReply,
    send,
    updateActivity,
    deleteMessage,
  };
}
