<template>
  <section
    data-professional-collaboration-component="timeline"
    :data-collaboration-entry-count="entries.length"
    :data-collaboration-scope="scope"
  >
    <ScList v-if="entries.length" class="native-chatter-timeline" :split="false" :items="entries.map((entry) => ({ ...entry, key: entry.key }))">
      <template #item="{ item: rawEntry }">
        <article class="native-chatter-entry" :data-collaboration-entry-type="entryFrom(rawEntry)?.type">
          <template v-if="entryFrom(rawEntry)">
        <template v-for="entry in [entryFrom(rawEntry)!]" :key="entry.key">
        <!-- 附件类型：专门的显示模板 -->
        <template v-if="entry.type === 'attachment'">
          <div class="native-chatter-attachment-item">
            <ScIcon class="native-chatter-attachment-icon" :name="attachmentInfo(entry).icon" :size="20" />
            <div class="native-chatter-attachment-content">
              <span class="native-chatter-attachment-name" :title="attachmentInfo(entry).name">{{ attachmentInfo(entry).name }}</span>
              <span class="native-chatter-attachment-meta">
                <span v-if="attachmentInfo(entry).typeLabel" class="native-chatter-attachment-type">{{ attachmentInfo(entry).typeLabel }}</span>
                <span v-if="attachmentInfo(entry).sizeLabel" class="native-chatter-attachment-size">{{ attachmentInfo(entry).sizeLabel }}</span>
                <span v-if="entry.at">{{ formatTimelineMeta(entry.at) }}</span>
              </span>
            </div>
            <ScButton
              v-if="canDownloadCollaborationAttachment(entry)"
              variant="ghost"
              size="small"
              class="native-attachment-download"
              @click="emit('open-attachment', entry.attachment!)"
            >{{ attachmentViewLabel }}</ScButton>
            <ScButton
              v-if="canDeleteCollaborationAttachment(entry)"
              variant="ghost"
              size="small"
              class="native-attachment-delete"
              :loading="isDeletingAttachment(entry)"
              :disabled="isDeletingAttachment(entry)"
              @click="emit('delete-attachment', entry)"
            >删除</ScButton>
          </div>
        </template>
        <!-- 消息类型：专门的显示模板 -->
        <template v-else-if="entry.type === 'message'">
          <div class="native-chatter-message-item">
            <ScIcon class="native-chatter-message-icon" :name="messageInfo(entry).icon" :size="18" />
            <div class="native-chatter-message-content">
              <div class="native-chatter-message-header">
                <span class="native-chatter-message-author">{{ messageInfo(entry).author }}</span>
                <span v-if="messageInfo(entry).atLabel" class="native-chatter-message-time">{{ messageInfo(entry).atLabel }}</span>
                <ScButton v-if="canReplyCollaborationMessage(entry)" variant="ghost" size="small" class="native-chatter-message-reply" @click="emit('reply', entry)">回复</ScButton>
                <ScButton
                  v-if="canDeleteCollaborationMessage(entry)"
                  variant="ghost"
                  size="small"
                  class="native-chatter-message-delete"
                  :loading="isDeletingMessage(entry)"
                  :disabled="isDeletingMessage(entry)"
                  @click="emit('delete-message', entry)"
                >删除</ScButton>
              </div>
              <div v-if="messageInfo(entry).changes.length" class="native-chatter-message-changes">
                <div
                  v-for="change in messageInfo(entry).changes"
                  :key="change.field"
                  class="native-chatter-message-change"
                  :data-tracking-field="change.field"
                >
                  <span class="native-chatter-change-label">{{ change.label }}</span>
                  <span class="native-chatter-change-values">
                    <span class="native-chatter-change-old">{{ change.oldLabel }}</span>
                    <ScIcon class="native-chatter-change-arrow" name="arrow-right" :size="14" />
                    <span class="native-chatter-change-new">{{ change.newLabel }}</span>
                  </span>
                </div>
              </div>
              <span class="native-chatter-message-body">{{ messageInfo(entry).body }}</span>
              <div v-if="messageInfo(entry).attachments.length" class="native-chatter-message-attachments">
                <ScButton
                  v-for="attachment in messageInfo(entry).attachments"
                  :key="`message-attachment-${entry.key}-${attachment.id}`"
                  variant="ghost"
                  size="small"
                  :disabled="!canOpenMessageAttachment(entry, attachment.id)"
                  class="native-chatter-message-attachment"
                  @click="openMessageAttachment(entry, attachment.id)"
                >
                  <ScIcon :name="attachment.icon" :size="16" />
                  <span>{{ attachment.name }}</span>
                  <span v-if="attachment.sizeLabel" class="native-chatter-attachment-size">{{ attachment.sizeLabel }}</span>
                </ScButton>
              </div>
            </div>
          </div>
        </template>
        <!-- 活动类型：专门的显示模板 -->
        <template v-else-if="entry.type === 'activity'">
          <div class="native-chatter-activity-item" :data-activity-status="activityInfo(entry).status">
            <ScIcon class="native-chatter-activity-icon" :name="activityInfo(entry).icon" :size="18" />
            <div class="native-chatter-activity-content">
              <div class="native-chatter-activity-header">
                <span class="native-chatter-activity-title">{{ activityInfo(entry).title }}</span>
                <span class="native-chatter-activity-status" :class="`status-${activityInfo(entry).status}`">{{ activityInfo(entry).statusLabel }}</span>
              </div>
              <div class="native-chatter-activity-meta">
                <span v-if="activityInfo(entry).assignee" class="native-chatter-activity-assignee">负责人：{{ activityInfo(entry).assignee }}</span>
                <span v-if="activityInfo(entry).deadlineLabel" class="native-chatter-activity-deadline">截止：{{ activityInfo(entry).deadlineLabel }}</span>
                <span v-if="activityInfo(entry).activityType" class="native-chatter-activity-type">{{ activityInfo(entry).activityType }}</span>
              </div>
              <div v-if="activityInfo(entry).canComplete || activityInfo(entry).canCancel" class="native-chatter-activity-actions">
                <ScButton v-if="activityInfo(entry).canComplete" variant="primary" size="small" class="native-chatter-activity-action" :loading="isUpdating(entry)" @click="emit('update-activity', entry, 'done')">完成</ScButton>
                <ScButton v-if="activityInfo(entry).canCancel" variant="ghost" size="small" class="native-chatter-activity-action" :disabled="isUpdating(entry)" @click="emit('update-activity', entry, 'cancel')">取消</ScButton>
              </div>
            </div>
          </div>
        </template>
        <!-- 其他类型：通用显示模板 -->
        <template v-else>
        <div class="native-chatter-generic-item">
          <span class="native-chatter-type">{{ entry.typeLabel }}</span>
          <span class="native-chatter-body">{{ entry.body || entry.title }}</span>
          <span class="native-chatter-meta" :title="formatTimelineMeta(entry.meta)">{{ formatTimelineMeta(entry.meta) }}</span>
        </div>
        </template>
        </template>
          </template>
        </article>
      </template>
    </ScList>
    <ScInlineState
      v-else
      class="native-chatter-empty"
      :state="timelineLoading ? 'loading' : 'empty'"
      :label="timelineLoading ? '协作记录加载中...' : emptyLabel"
    />
    <div v-if="timelineHasMore" class="native-chatter-load-more">
      <ScButton variant="ghost" :loading="timelineLoading" loading-label="加载中" @click="emit('load-more')">{{ timelineLoading ? '加载中...' : '加载更多' }}</ScButton>
    </div>
  </section>
</template>

<script setup lang="ts">
import type { ChatterAttachment, ChatterTimelineEntry } from '../../api/chatter';
import { useRuntimeLocale } from '../../app/runtimeLocale';
import { useRuntimeTimeZone } from '../../app/runtimeTimeZone';
import ScButton from '../../components/design-system/ScButton.vue';
import ScIcon from '../../components/design-system/ScIcon.vue';
import ScInlineState from '../../components/design-system/ScInlineState.vue';
import ScList, { type ScListItem } from '../../components/design-system/ScList.vue';
import { canDeleteCollaborationAttachment, canDeleteCollaborationMessage, canDownloadAttachment, canDownloadCollaborationAttachment, canReplyCollaborationMessage, formatCollaborationTimelineMeta, parseAttachmentEntry, parseMessageEntry, parseActivityEntry, type ParsedAttachmentInfo, type ParsedMessageInfo, type ParsedActivityInfo } from './professionalCollaborationModel';

const locale = useRuntimeLocale();
const timeZone = useRuntimeTimeZone();

const props = withDefaults(defineProps<{
  entries: ChatterTimelineEntry[];
  activityUpdatingIds: number[];
  attachmentDeletingIds: number[];
  messageDeletingIds: number[];
  attachmentViewLabel: string;
  timelineHasMore: boolean;
  timelineLoading: boolean;
  scope?: 'activity' | 'todo' | 'attachments';
  emptyLabel?: string;
}>(), {
  scope: 'activity',
  emptyLabel: '暂无活动记录',
});
const emit = defineEmits<{
  'update-activity': [entry: ChatterTimelineEntry, action: 'done' | 'cancel'];
  'open-attachment': [attachment: NonNullable<ChatterTimelineEntry['attachment']>];
  'delete-attachment': [entry: ChatterTimelineEntry];
  'delete-message': [entry: ChatterTimelineEntry];
  'load-more': [];
  'reply': [entry: ChatterTimelineEntry];
}>();

function entryId(entry: ChatterTimelineEntry) { return Number(entry.activity?.id || entry.id || 0); }
function isUpdating(entry: ChatterTimelineEntry) { const id = entryId(entry); return Boolean(id && props.activityUpdatingIds.includes(id)); }
function isDeletingAttachment(entry: ChatterTimelineEntry) { const id = Number(entry.attachment?.id || entry.id || 0); return Boolean(id && props.attachmentDeletingIds.includes(id)); }
function isDeletingMessage(entry: ChatterTimelineEntry) { const id = Number(entry.message?.id || entry.id || 0); return Boolean(id && props.messageDeletingIds.includes(id)); }
function entryFrom(item: ScListItem): ChatterTimelineEntry | null { return item as unknown as ChatterTimelineEntry; }
function attachmentInfo(entry: ChatterTimelineEntry): ParsedAttachmentInfo { return parseAttachmentEntry(entry); }
function formatTimelineMeta(value: string) { return formatCollaborationTimelineMeta(value, locale.value, timeZone.value); }
function messageInfo(entry: ChatterTimelineEntry): ParsedMessageInfo { return parseMessageEntry(entry, locale.value, timeZone.value); }
function activityInfo(entry: ChatterTimelineEntry): ParsedActivityInfo { return parseActivityEntry(entry, locale.value, timeZone.value); }
function messageAttachment(entry: ChatterTimelineEntry, attachmentId: number): ChatterAttachment | undefined {
  return entry.message?.attachments?.find((attachment) => Number(attachment.id || 0) === Number(attachmentId));
}
function canOpenMessageAttachment(entry: ChatterTimelineEntry, attachmentId: number) {
  return canDownloadAttachment(messageAttachment(entry, attachmentId));
}
function openMessageAttachment(entry: ChatterTimelineEntry, attachmentId: number) {
  const attachment = messageAttachment(entry, attachmentId);
  if (canDownloadAttachment(attachment)) emit('open-attachment', attachment!);
}
</script>

<style scoped src="./NativeCollaborationPanel.css"></style>
