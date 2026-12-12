import { intentRequest } from './intents';
import type { ContractReasonCode } from './contractTypes';

export interface ChatterTimelineChange {
  field: string;
  label: string;
  old: string | null;
  new: string | null;
}

export interface ChatterAttachment {
  id?: number;
  name?: string;
  mimetype?: string;
  file_size?: number;
  created_by_name?: string;
  created_at?: string;
  can_download?: boolean;
  download_intent?: string;
  can_delete?: boolean;
  delete_intent?: string;
}

export interface ChatterTimelineEntry {
  key: string;
  type: 'message' | 'attachment' | 'activity' | 'audit';
  typeLabel: string;
  title: string;
  meta: string;
  body: string;
  changes?: ChatterTimelineChange[];
  at?: string;
  at_kind?: 'occurred' | 'created' | 'due';
  id?: number;
  reason_code?: ContractReasonCode;
  audit?: {
    actor: string;
    occurred_at: string;
    event: string;
    result: string;
  };
  activity?: {
    id?: number;
    assignee_user_id?: number;
    assignee_name?: string;
    deadline?: string;
    activity_type?: string;
    status?: 'pending' | 'overdue';
    status_label?: string;
    can_complete?: boolean;
    can_cancel?: boolean;
    update_intent?: string;
  };
  attachment?: ChatterAttachment;
  message?: {
    id?: number;
    author_name?: string;
    attachments?: ChatterAttachment[];
    can_reply?: boolean;
    reply_intent?: string;
    can_delete?: boolean;
    delete_intent?: string;
  };
}

export interface ChatterTimelineResponse {
  items: ChatterTimelineEntry[];
  scope?: 'all' | 'activity' | 'todo' | 'attachments' | 'audit';
  counts_scope?: 'page' | 'scope';
  counts?: {
    messages?: number;
    attachments?: number;
    activities?: number;
    audit?: number;
    total?: number;
  };
  paging?: {
    offset?: number;
    limit?: number;
    next_offset?: number | null;
    next_attachment_page_anchor?: string;
    has_more?: boolean;
  };
}

export interface CollaborationEventsPollResponse {
  mode: 'poll';
  cursor: number;
  has_more: boolean;
  signals: Array<{
    kind: 'timeline_refresh';
    event_id: number;
    model: string;
    res_id: number;
  }>;
}

export interface CollaborationUserOption {
  id: number;
  name: string;
  login?: string;
  email?: string;
  partner_id?: number;
  partner_name?: string;
}

export interface CollaborationFollower {
  partner_id: number;
  name: string;
  email?: string;
  is_current_user?: boolean;
}

export interface CollaborationFollowerState {
  items: CollaborationFollower[];
  count: number;
  is_following: boolean;
  can_follow: boolean;
  can_unfollow: boolean;
}

export async function postChatterMessage(params: {
  intent: 'chatter.post';
  model: string;
  res_id: number;
  body: string;
  subject?: string;
  mode?: 'message' | 'note';
  mention_user_ids?: number[];
  attachment_ids?: number[];
  parent_id?: number;
}) {
  return intentRequest<{ result: { message_id: number } }>({
    intent: params.intent,
    params: {
      model: params.model,
      res_id: params.res_id,
      body: params.body,
      subject: params.subject,
      mode: params.mode,
      mention_user_ids: params.mention_user_ids,
      attachment_ids: params.attachment_ids,
      parent_id: params.parent_id,
    },
  });
}

export async function scheduleChatterActivity(params: {
  intent: 'chatter.activity.schedule';
  model: string;
  res_id: number;
  summary: string;
  note?: string;
  date_deadline?: string;
  activity_type_xmlid?: string;
  user_id?: number;
}) {
  return intentRequest<{ result: { activity_id: number } }>({
    intent: params.intent,
    params: {
      model: params.model,
      res_id: params.res_id,
      summary: params.summary,
      note: params.note,
      date_deadline: params.date_deadline,
      activity_type_xmlid: params.activity_type_xmlid,
      user_id: params.user_id,
    },
  });
}

export async function updateChatterActivity(params: {
  intent: 'chatter.activity.update';
  model: string;
  res_id: number;
  activity_id: number;
  action: 'done' | 'cancel';
  note?: string;
}) {
  return intentRequest<{ result: { activity_id: number; action: string } }>({
    intent: params.intent,
    params: {
      model: params.model,
      res_id: params.res_id,
      activity_id: params.activity_id,
      action: params.action,
      note: params.note,
    },
  });
}

export async function fetchChatterTimeline(params: {
  intent: 'chatter.timeline';
  model: string;
  res_id: number;
  limit: number;
  offset?: number;
  include_audit: boolean;
  scope?: 'activity' | 'todo' | 'attachments' | 'audit';
  attachment_page_anchor?: string;
  context?: Record<string, unknown>;
}) {
  return intentRequest<ChatterTimelineResponse>({
    intent: params.intent,
    params: {
      model: params.model,
      res_id: params.res_id,
      limit: params.limit,
      offset: params.offset ?? 0,
      include_audit: params.include_audit,
      scope: params.scope,
      attachment_page_anchor: params.attachment_page_anchor,
      context: params.context,
    },
  });
}

export async function pollCollaborationEvents(params: {
  intent: 'chatter.events.poll';
  last_event_id: number;
}) {
  return intentRequest<CollaborationEventsPollResponse>({
    intent: params.intent,
    params: {
      last_event_id: params.last_event_id,
    },
  });
}

export async function searchCollaborationUsers(params: {
  intent: 'collaboration.users.search';
  query?: string;
  limit?: number;
}) {
  return intentRequest<{ items: CollaborationUserOption[] }>({
    intent: params.intent,
    params: {
      query: params.query || '',
      limit: params.limit,
    },
  });
}

export async function fetchCollaborationFollowers(params: {
  intent: 'chatter.followers.list';
  model: string;
  res_id: number;
}) {
  return intentRequest<CollaborationFollowerState>({
    intent: params.intent,
    params,
  });
}

export async function updateCollaborationFollower(params: {
  intent: 'chatter.followers.update';
  model: string;
  res_id: number;
  action: 'follow' | 'unfollow';
}) {
  return intentRequest<{ result: { action: string; partner_id: number; is_following: boolean } }>({
    intent: params.intent,
    params,
  });
}

export async function deleteChatterAttachment(params: {
  intent: 'chatter.attachment.delete';
  model: string;
  res_id: number;
  attachment_id: number;
  context: Record<string, unknown>;
  if_match?: string;
  return_fields?: string[];
}) {
  return intentRequest<{ result: { attachment_id: number; deleted: boolean }; parent_record?: Record<string, unknown> }>({
    intent: params.intent,
    params,
    context: params.context,
  });
}

export async function deleteChatterMessage(params: {
  intent: 'chatter.message.delete';
  model: string;
  res_id: number;
  message_id: number;
}) {
  return intentRequest<{ result: { message_id: number; deleted: boolean } }>({
    intent: params.intent,
    params,
  });
}
