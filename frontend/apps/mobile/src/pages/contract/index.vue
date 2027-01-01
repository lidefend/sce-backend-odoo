<template>
  <view class="page">
    <view class="header">
      <view>
        <view class="kicker">契约运行页</view>
        <view class="title">{{ pageTitle }}</view>
        <view class="subtitle">{{ modelName || '-' }} · {{ viewTypeLabel || '-' }}</view>
      </view>
      <button class="header__action" :disabled="loading || Boolean(runningActionId)" @click="loadContract()">刷新</button>
    </view>

    <view class="summary">
      <view class="summary__item">
        <text class="summary__label">契约版本</text>
        <text class="summary__value">{{ contractVersion || '-' }}</text>
      </view>
      <view class="summary__item">
        <text class="summary__label">终端类型</text>
        <text class="summary__value">{{ clientType || '-' }}</text>
      </view>
      <view class="summary__item">
        <text class="summary__label">布局模式</text>
        <text class="summary__value">{{ adaptMode || '-' }}</text>
      </view>
      <view class="summary__item">
        <text class="summary__label">追踪标识</text>
        <text class="summary__value">{{ traceLabel || '-' }}</text>
      </view>
      <view class="summary__item">
        <text class="summary__label">运行策略</text>
        <text class="summary__value">{{ runtimeLabel || '-' }}</text>
      </view>
    </view>

    <view v-if="submissionReadinessNotice" class="readiness-notice" :class="`readiness-notice--${submissionReadinessNotice.state}`"
      :data-submission-status="submissionReadinessNotice.status" role="status" aria-live="polite">
      <text v-if="submissionReadinessNotice.statusLabel" class="readiness-notice__label">{{ submissionReadinessNotice.statusLabel }}</text>
      <text v-if="submissionReadinessNotice.message">{{ submissionReadinessNotice.message }}</text>
      <text v-if="submissionReadinessNotice.nextStep">{{ submissionReadinessNotice.nextStep }}</text>
    </view>

    <view v-if="warningMessages.length" class="warning-stack">
      <view v-for="message in warningMessages" :key="message" class="warning-stack__item">
        {{ message }}
      </view>
    </view>

    <view v-if="loading" class="state">正在读取契约...</view>
    <view v-else-if="error" class="state state--error">
      <text>{{ error }}</text>
    </view>
    <view v-else-if="dataError && !records.length" class="state state--error">{{ dataError }}</view>
    <view v-else-if="structuredInspector" class="relation-editor">
      <view class="relation-editor__head">
        <text class="relation-editor__title">{{ structuredInspector.label }}</text>
        <button class="relation-editor__close" @click="closeStructuredInspector">关闭</button>
      </view>
      <view v-if="structuredInspectorCurrent" class="relation-editor__body">
        <text class="structured-value" selectable>{{ structuredInspector.pages[structuredInspector.page] }}</text>
        <view v-if="structuredInspector.pages.length > 1" class="relation-editor__actions">
          <button :disabled="structuredInspector.page === 0" @click="changeStructuredPage(-1)">上一页</button>
          <text>{{ structuredInspector.page + 1 }} / {{ structuredInspector.pages.length }}</text>
          <button :disabled="structuredInspector.page + 1 === structuredInspector.pages.length"
            @click="changeStructuredPage(1)">下一页</button>
        </view>
      </view>
      <text v-else class="relation-block__error">当前记录或读取权限已变更，请关闭后重新查看。</text>
    </view>

    <view v-else-if="isListSurface" class="section">
      <view class="section__head">
        <view class="section__title">业务数据</view>
        <view class="section__count">{{ recordCountLabel }}</view>
      </view>
      <view v-if="dataLoading && !records.length" class="empty">正在读取业务数据...</view>
      <view v-else-if="records.length" class="record-list">
        <view v-for="record in records" :key="recordKey(record)" class="record-card" @click="openRecord(record)">
          <view v-for="field in displayFields" :key="field.widgetId" class="record-row">
            <text class="record-row__label">{{ field.label }}</text>
            <button v-if="canInspectStructuredValue(field.fieldType, record, field.fieldCode)" class="field-row__load"
              @click.stop="openStructuredInspector(field, record)">{{ structuredFieldLabel(field, record, true) }}</button>
            <text v-else class="record-row__value">{{ formatFieldValue(field, record[field.fieldCode], record) }}</text>
          </view>
          <button v-for="action in rowOpenActions" :key="action.actionId" class="field-row__load" @click.stop="openRecord(record, action)">
            {{ action.label }}
          </button>
        </view>
        <button v-if="nextOffset !== null" class="load-more" :disabled="dataLoading" @click="loadMoreRecords">
          {{ dataLoading ? '加载中...' : '加载更多' }}
        </button>
      </view>
      <view v-else class="empty">当前没有可显示的数据</view>
      <view v-if="records.length && !rowOpenActions.length" class="empty">当前列表未提供打开记录的操作</view>
      <view v-if="dataError" class="empty empty--error">{{ dataError }}</view>
    </view>

    <view v-else-if="relationPicker" class="relation-editor">
      <view class="relation-editor__head">
        <text class="relation-editor__title">{{ relationPicker.label }}</text>
        <button class="relation-editor__close" @click="closeRelationPicker">关闭</button>
      </view>
      <view class="relation-editor__body">
        <text v-if="relationPicker.multiple">已选成员（{{ relationPicker.selected.size }}）</text>
        <text v-else-if="relationPicker.selected.size">已选记录</text>
        <view v-if="unresolvedSelectionCount" class="relation-block__row">
          <text v-if="relationPicker.labelStatus === 'failed'" role="status">名称读取中断，还有 {{ unresolvedSelectionCount }} 条已选记录待核对。</text>
          <text v-else role="status">{{ unresolvedSelectionCount }} 条已选记录{{ relationPicker.labelStatus === 'loading' ? '正在加载名称' : '尚未显示名称' }}</text>
          <button v-if="relationPicker.labelStatus !== 'loading'" class="relation-block__more"
            :disabled="relationPicker.stale || relationPicker.creating || relationPicker.loading"
            @click="loadSelectedRelationLabels()">重新读取名称</button>
          <button v-if="!relationPicker.multiple && !relationPicker.field.required" class="relation-block__remove"
            :disabled="relationPicker.creating || relationPicker.stale" @click="removeRelationSelection(Array.from(relationPicker.selected)[0])">清空</button>
        </view>
        <view v-for="id in namedSelectionIds" :key="id" class="relation-block__row">
          <text class="relation-block__summary">{{ relationPicker.labels.get(id) }}</text>
          <button v-if="relationPicker.multiple || !relationPicker.field.required"
            class="relation-block__remove" :disabled="relationPicker.creating || relationPicker.stale" @click="removeRelationSelection(id)">{{ relationPicker.multiple ? '移除' : '清空' }}</button>
        </view>
        <RelationPickerSearchControls v-if="relationPicker.controls"
          :controls="relationPicker.controls" :selection="relationPicker.selection" :facets="relationPicker.result?.facets"
          :show-counts="!relationPicker.searchPending && !relationPicker.loading && !relationPicker.error && !relationPicker.stale"
          :disabled="relationPicker.loading || relationPicker.creating || relationPicker.stale" @change="updateRelationSearchSelection" />
        <view v-if="relationPicker.canSearch || relationPicker.controls?.request || relationPickerQuickCreate" class="field-row__remote">
          <input v-if="relationPicker.canSearch || relationPickerQuickCreate" class="field-row__search" type="text" confirm-type="search"
            :placeholder="relationPicker.canSearch ? '搜索候选' : '输入关联记录名称'"
            :disabled="relationPicker.creating || relationPicker.stale"
            :value="relationPicker.searchInput" @input="updateRelationSearch" @confirm="searchRelationCandidates" />
          <button v-if="relationPicker.canSearch || relationPicker.controls?.request" class="field-row__load"
            :disabled="relationPicker.loading || relationPicker.creating || relationPicker.stale" @click="searchRelationCandidates">搜索</button>
        </view>
        <button v-if="relationPickerQuickCreate && relationPicker.searchInput.trim()" class="field-row__load"
          :disabled="relationPicker.loading || relationPicker.creating" @click="quickCreateRelationPickerOption">
          {{ relationPicker.creating ? '正在匹配或创建…' : '匹配或新建' }}
        </button>
        <text v-if="relationPicker.createError" class="relation-block__error" role="alert">{{ relationPicker.createError }}</text>
        <text v-if="relationPicker.createMessage" role="status">{{ relationPicker.createMessage }}</text>
        <view v-if="!relationPicker.loading && !relationPicker.error && !relationPicker.searchPending && relationPicker.result?.groups.length">
          <view v-for="group in relationPicker.result.groups" :key="group.key">
            <text>{{ group.label }}</text>
            <view v-for="option in group.rows" :key="option.id" class="relation-block__row">
              <text class="relation-block__summary">{{ option.label }}</text>
              <button class="relation-block__edit" :disabled="relationPicker.creating || relationPicker.stale || relationPicker.selected.has(option.id)"
                @click="chooseRelationOption(option.id, group.key)">{{ relationPicker.selected.has(option.id) ? '已选' : '选择' }}</button>
            </view>
            <text v-if="group.pageNotice">{{ group.pageNotice }}</text>
            <button v-if="group.prev !== undefined" class="relation-block__more"
              @click="changeRelationGroupPage(group.key, group.prev)">分组上一页</button>
            <button v-if="group.next !== undefined" class="relation-block__more"
              @click="changeRelationGroupPage(group.key, group.next)">分组下一页</button>
          </view>
          <button v-if="relationPicker.result.previousWindow !== undefined" class="relation-block__more"
            @click="changeRelationGroupWindow(relationPicker.result.previousWindow)">上一批分组</button>
          <button v-if="relationPicker.result.nextWindow !== undefined" class="relation-block__more"
            @click="changeRelationGroupWindow(relationPicker.result.nextWindow)">下一批分组</button>
        </view>
        <view v-for="option in relationPicker.options" :key="option.id" class="relation-block__row">
          <text class="relation-block__summary">{{ option.label }}</text>
          <button class="relation-block__edit" :disabled="relationPicker.creating || relationPicker.stale || relationPicker.selected.has(option.id)"
            @click="chooseRelationOption(option.id)">{{ relationPicker.selected.has(option.id) ? '已选' : '选择' }}</button>
        </view>
        <text v-if="relationPicker.loading">正在加载候选…</text>
        <view v-else-if="relationPicker.error">
          <text class="relation-block__error">{{ relationPicker.error }}</text>
          <button v-if="!relationPicker.stale" class="relation-block__more" @click="loadRelationCandidates(relationPicker.retryAppend)">重试</button>
        </view>
        <button v-else-if="relationPicker.next !== null" class="relation-block__more" @click="loadRelationCandidates(true)">加载更多</button>
        <text v-else-if="relationPicker.searchPending">点击搜索更新候选</text>
        <text v-else-if="!relationPicker.options.length && !relationPicker.result?.groups.length">没有匹配记录</text>
      </view>
      <view class="relation-editor__actions">
        <button class="relation-editor__cancel" @click="closeRelationPicker">取消</button>
        <button class="relation-editor__save"
          :disabled="!canApplyRelationSelection(relationPicker)"
          @click="confirmRelationSelection">应用选择</button>
      </view>
    </view>

    <view v-else-if="selectionEditor" class="relation-editor">
      <view class="relation-editor__head">
        <text class="relation-editor__title">{{ selectionEditor.field.label }}</text>
        <button class="relation-editor__close" @click="closeSelectionEditor">关闭</button>
      </view>
      <view v-if="selectionEditorCurrent" class="relation-editor__body">
        <view v-for="option in selectionEditor.options" :key="`${typeof option.value}:${option.value}`" class="relation-block__row">
          <text class="relation-block__summary">{{ option.label }}</text>
          <button class="relation-block__edit" :disabled="option.value === selectionEditor.current"
            @click="applySelection(selectionEditor, option.value)">{{ option.value === selectionEditor.current ? '已选' : '选择' }}</button>
        </view>
        <button v-if="canClearNativeSelection(selectionEditor)" class="relation-editor__cancel"
          @click="clearNativeSelection(selectionEditor)">清空</button>
      </view>
      <text v-else class="relation-block__error">选项或表单状态已更新，请关闭后重新选择。</text>
    </view>

    <view v-else-if="recordFieldCount || relationBlocks.length" class="section">
      <view class="section__head">
        <view class="section__title">业务记录</view>
        <view class="section__count">{{ recordFieldCount + relationBlocks.length }} 项</view>
      </view>
      <view v-if="displayFields.length && records.length" class="field-list">
        <view v-for="field in displayFields" :key="field.widgetId" class="field-row field-row--value">
          <view class="field-row__main">
            <text class="field-row__label">{{ field.label }}</text>
            <text class="field-row__code">{{ field.fieldCode }}</text>
          </view>
          <template v-if="isReadonlyStructuredType(field.fieldType)">
            <button v-if="canInspectStructuredValue(field.fieldType, records[0], field.fieldCode)" class="field-row__load"
              @click="openStructuredInspector(field, records[0])">{{ structuredFieldLabel(field, records[0], true) }}</button>
            <text v-else class="field-row__value">{{ structuredFieldLabel(field, records[0]) }}</text>
          </template>
          <text v-else-if="field.attachment" class="field-row__value">{{ formatFieldValue(field, records[0][field.fieldCode]) }}</text>
          <button v-else-if="canUseRelationPicker(field)" class="field-row__load" :disabled="openingRelationPicker"
            @click="openRelationPicker(field)">
            {{ isMemberWidget(field) ? `选择成员（${memberCount(records[0][field.fieldCode])}）`
              : (formatFieldValue(field, records[0][field.fieldCode]) === '-' ? '选择记录' : formatFieldValue(field, records[0][field.fieldCode])) }}
          </button>
          <view v-else-if="field.fieldType === 'many2one' || field.fieldType === 'many2many'"
            class="field-row__value">{{ formatFieldValue(field, records[0][field.fieldCode]) }}</view>
          <switch
            v-else-if="isBooleanField(field)"
            :checked="records[0][field.fieldCode] === true"
            :disabled="field.disabled"
            @change="handleBooleanChange(field, $event)"
          />
          <button v-else-if="isSelectionField(field)" class="field-row__load" @click="openSelectionEditor(field)">
            {{ selectionButtonLabel(field, records[0][field.fieldCode]) }}
          </button>
          <view v-else-if="field.fieldType === 'selection'" class="field-row__value">
            {{ formatFieldValue(field, records[0][field.fieldCode]) }}
            <text v-if="canEditSelectionField(field) && !selectionOptions(field).length" class="relation-block__error">选项声明不可用</text>
          </view>
          <button
            v-else-if="isRemoteSelectionField(field)"
            class="field-row__load"
            :disabled="remoteSelectionLoadingKey === fieldOptionKey(field)"
            @click="loadFieldOptions(field)"
          >
            {{ remoteSelectionLoadingKey === fieldOptionKey(field) ? '加载中...' : '加载选项' }}
          </button>
          <view v-else-if="canEditTemporalField(field)" :key="temporalControlKey(field)" class="field-row__editor">
            <view class="field-row__datetime">
              <picker mode="date" :value="temporalPickerParts(field).date" @change="handleTemporalDate(field, $event)">
                <view class="field-row__picker field-row__picker--datetime">{{ temporalPickerParts(field).date || '日期' }}</view>
              </picker>
              <picker v-if="field.fieldType === 'datetime'" mode="time" :value="temporalPickerParts(field).time.slice(0, 5)"
                @change="handleTemporalTime(field, $event)">
                <view class="field-row__picker field-row__picker--datetime">{{ temporalPickerParts(field).time || '时间' }}</view>
              </picker>
              <button v-if="temporalDrafts.has(field.fieldCode)" class="field-row__load" @click="cancelTemporalDraft(field)">撤销</button>
              <button v-else-if="!field.required && !temporalEmpty(records[0][field.fieldCode])" class="field-row__load"
                @click="clearTemporalField(field)">清空</button>
            </view>
            <text v-if="temporalDrafts.get(field.fieldCode)?.error" class="relation-block__error">{{ temporalDrafts.get(field.fieldCode)?.error }}</text>
          </view>
          <view v-else-if="isTemporalFieldType(field.fieldType)" class="field-row__value">
            {{ formatFieldValue(field, records[0][field.fieldCode]) }}
            <text v-if="temporalFieldIssue(field)" class="relation-block__error">{{ temporalFieldIssue(field) }}</text>
            <button v-if="needsSessionTimeZone(field)" class="field-row__load" :disabled="loadingSessionTimeZone"
              @click="retrySessionTimeZone">{{ loadingSessionTimeZone ? '读取时区中…' : '读取账号时区' }}</button>
            <button v-if="temporalDrafts.has(field.fieldCode)" class="field-row__load" @click="cancelTemporalDraft(field)">撤销</button>
          </view>
          <view v-else-if="isEditableField(field)" class="field-row__editor">
            <textarea v-if="plainScalarControl(field.fieldType, field.widgetType) === 'textarea'"
              class="field-row__input field-row__textarea" :maxlength="-1"
              :value="editableFieldText(field, records[0][field.fieldCode])" :disabled="field.disabled"
              @input="handleFieldInput(field, $event)" @blur="runFieldAction(field, 'blur')" />
            <input
              v-else
              class="field-row__input"
              :maxlength="-1"
              type="text"
              :inputmode="numericInputMode(field.fieldType)"
              :value="editableFieldText(field, records[0][field.fieldCode])"
              :disabled="field.disabled"
              @input="handleFieldInput(field, $event)"
              @blur="runFieldAction(field, 'blur')"
            />
            <text v-if="plainScalarInputError(field)" class="relation-block__error">{{ plainScalarInputError(field) }}</text>
            <text v-else-if="numericInputError(field)" class="relation-block__error">{{ numericInputError(field) }}</text>
          </view>
          <view v-else class="field-row__value">
            {{ formatFieldValue(field, records[0][field.fieldCode]) }}
            <text v-if="plainScalarAuthorityPending(field)" class="relation-block__error">等待服务端更新字段编辑授权</text>
          </view>
        </view>
      </view>
      <view v-if="relationBlocks.length" class="relation-list">
        <view v-for="block in relationBlocks" :key="block.widgetId" class="relation-block">
          <view class="relation-block__head">
            <text class="relation-block__title">{{ block.label }}</text>
            <view class="relation-block__head-actions">
              <text class="relation-block__count">{{ block.rowCount }} 行</text>
              <button
                v-if="block.editPolicy.create"
                class="relation-block__add"
                @click="openCreateRelationRow(block)"
              >
                新增
              </button>
            </view>
          </view>
          <view v-for="row in block.rows" :key="row.key" class="relation-block__row">
            <text class="relation-block__summary">{{ row.summary }}</text>
            <button
              v-if="row.canEdit"
              class="relation-block__edit"
              @click="editRelationRow(block, row)"
            >
              编辑
            </button>
            <button
              v-if="row.canRemove"
              class="relation-block__remove"
              @click="removeRelationRow(block, row)"
            >
              移除
            </button>
          </view>
          <button
            v-if="block.canLoadMore"
            class="relation-block__more relation-block__more--button"
            :disabled="Boolean(relationLoadingKey)"
            @click="loadMoreRelationRows(block)"
          >
            {{ relationLoadingKey === block.dataKey ? '加载中...' : (block.moreCount ? `加载更多（还有 ${block.moreCount} 行）` : '加载更多') }}
          </button>
          <view v-else-if="block.moreCount > 0" class="relation-block__more">还有 {{ block.moreCount }} 行，当前契约未提供后续页</view>
          <view v-if="relationErrorKey === block.dataKey && relationError" class="relation-block__error">{{ relationError }}</view>
        </view>
      </view>
      <view v-if="relationEditor.visible" class="relation-editor">
        <view class="relation-editor__head">
          <text class="relation-editor__title">{{ relationEditor.mode === 'create' ? '新增明细' : '编辑明细' }}</text>
          <button class="relation-editor__close" @click="closeRelationEditor">关闭</button>
        </view>
        <view class="relation-editor__body">
          <view v-if="relationEditor.phase === 'initializing' || relationEditor.phase === 'changing'" aria-live="polite">
            {{ relationEditor.phase === 'initializing' ? '正在读取明细默认值' : '正在计算明细' }}
          </view>
          <view v-if="relationEditor.error" class="relation-block__error" role="alert">{{ relationEditor.error }}</view>
          <view v-for="warning in relationEditor.warnings" :key="warning" class="warning-stack__item">{{ warning }}</view>
          <view v-for="field in relationEditorFields" :key="field" class="relation-editor__field">
            <text class="relation-editor__label">{{ field }}</text>
            <textarea v-if="relationEditorColumnType(field) === 'text'"
              class="relation-editor__input field-row__textarea" :maxlength="-1"
              :disabled="!relationEditor.initialized || !childModifierAllows(relationEditor.modifiers, field, 'readonly')"
              :value="relationEditorInputText(field)" @input="handleRelationEditorInput(field, $event)" />
            <input
              v-else
              class="relation-editor__input"
              :maxlength="-1"
              type="text"
              :inputmode="numericInputMode(relationEditorColumnType(field))"
              :disabled="!relationEditor.initialized || !childModifierAllows(relationEditor.modifiers, field, 'readonly')"
              :value="relationEditorInputText(field)"
              @input="handleRelationEditorInput(field, $event)"
            />
          </view>
        </view>
        <view class="relation-editor__actions">
          <button class="relation-editor__cancel" @click="closeRelationEditor">取消</button>
          <button v-if="relationEditor.phase === 'error'" @click="retryRelationEditor">重试明细联动</button>
          <button class="relation-editor__save" :disabled="relationEditor.phase !== 'ready'" @click="saveRelationEditor">保存明细</button>
        </view>
      </view>
    </view>

    <view v-else-if="sceneBlocks.length" class="section">
      <view class="section__head">
        <view class="section__title">页面内容</view>
        <view class="section__count">{{ sceneBlocks.length }} 项</view>
      </view>
      <view class="field-list">
        <view v-for="block in sceneBlocks" :key="block.widgetId" class="field-row">
          <view class="field-row__main">
            <text class="field-row__label">{{ block.label }}</text>
            <text class="field-row__code">{{ block.blockType || block.fieldCode }}</text>
          </view>
          <view class="field-row__meta">{{ block.componentKey || block.widgetType }}</view>
        </view>
      </view>
    </view>

    <view v-else class="section">
      <view class="section__head">
        <view class="section__title">字段组件</view>
        <view class="section__count">{{ widgets.length }} 项</view>
      </view>
      <view v-if="displayFields.length" class="field-list">
        <view v-for="widget in displayFields" :key="widget.widgetId" class="field-row">
          <view class="field-row__main">
            <text class="field-row__label">{{ widget.label }}</text>
            <text class="field-row__code">{{ widget.fieldCode }}</text>
          </view>
          <view class="field-row__meta">{{ widget.componentKey || widget.widgetType }}</view>
        </view>
      </view>
      <view v-else class="empty">当前契约未返回可渲染字段</view>
    </view>

    <view v-if="(attachmentTimelineAccess || attachmentUploadAccess) && !relationPicker && !selectionEditor && !structuredInspector && !relationEditor.visible" class="section">
      <view class="section__head">
        <view class="section__title">{{ attachmentTimelineAccess?.policy.label || '附件' }}</view>
        <button v-if="visibleAttachmentTimeline" class="relation-editor__close" :disabled="Boolean(runningActionId)"
          @click="closeAttachmentTimeline">关闭</button>
      </view>
      <button v-if="attachmentUploadAccess" class="load-more" :disabled="Boolean(runningActionId || attachmentPicker)"
        @click="selectTimelineAttachmentUpload">上传附件</button>
      <view v-if="attachmentActionError" class="relation-block__error" role="alert">{{ attachmentActionError }}</view>
      <view v-if="attachmentUploadStatus" class="empty" role="status">{{ attachmentUploadStatus }}</view>
      <button v-if="attachmentTimelineAccess && !visibleAttachmentTimeline" class="load-more" :disabled="Boolean(runningActionId)"
        @click="openAttachmentTimeline">查看记录附件</button>
      <template v-if="visibleAttachmentTimeline">
        <view v-if="visibleAttachmentTimeline.result" class="field-list">
          <view v-for="entry in visibleAttachmentTimeline.result.entries" :key="entry.id" class="field-row">
            <text class="field-row__label">{{ entry.name }}</text>
            <button v-if="attachmentDownloadEnabled && entry.downloadAuthorized" class="relation-block__edit"
              :disabled="visibleAttachmentTimeline.loading || Boolean(runningActionId)"
              @click="openTimelineAttachmentFile(entry)">{{ attachmentFileActionLabel() }}</button>
            <button v-if="entry.deleteAuthorized && attachmentDeletion.policy" class="relation-block__remove"
              :disabled="visibleAttachmentTimeline.loading || Boolean(runningActionId)"
              @click="confirmTimelineAttachmentDeletion(entry)">删除</button>
          </view>
          <view v-if="visibleAttachmentTimeline.result.total === 0" class="empty">当前记录没有可查看的附件</view>
        </view>
        <view v-if="visibleAttachmentTimeline.error" class="relation-block__error" role="alert">{{ visibleAttachmentTimeline.error }}</view>
        <view v-if="!attachmentActionError && !attachmentDeletion.policy && visibleAttachmentTimeline.result?.entries.some(entry => entry.deleteAuthorized)"
          class="relation-block__error" role="status">{{ attachmentDeletion.message }}</view>
        <view v-if="visibleAttachmentTimeline.loading" class="empty" aria-live="polite">正在读取附件...</view>
        <button v-else-if="visibleAttachmentTimeline.error || (visibleAttachmentTimeline.result && visibleAttachmentTimeline.result.next !== null)"
          class="load-more" :disabled="Boolean(runningActionId)" @click="loadAttachmentTimeline()">
          {{ visibleAttachmentTimeline.error ? '重新加载' : '加载更多' }}
        </button>
      </template>
    </view>

    <view v-if="!loading && !error && (!dataError || records.length) && commandActions.length" class="section">
      <view class="section__head">
        <view class="section__title">可用动作</view>
        <view class="section__count">{{ commandActions.length }} 项</view>
      </view>
      <view v-if="commandFailure" class="state state--error" role="alert">{{ commandFailure }}</view>
      <view class="action-list">
        <view v-for="action in commandActions" :key="action.actionId" class="action-item">
          <button
            class="action"
            :class="{ 'action--disabled': action.disabled }"
            :aria-disabled="action.disabled || undefined"
            :disabled="action.disabled || dataLoading || Boolean(runningActionId) || Boolean(relationPicker) || Boolean(selectionEditor) || Boolean(structuredInspector)"
            @click="selectAction(action)"
          >
            {{ runningActionId === action.actionId ? '处理中...' : (action.label || action.actionId) }}
          </button>
          <text v-if="action.disabled && action.denialMessage" class="action-item__reason" role="status">{{ action.denialMessage }}</text>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue';
import { onHide, onLoad, onShow, onUnload } from '@dcloudio/uni-app';
import { readOnchangeWidgetStatus } from '../../../../../packages/schema/src/onchangeWidgetStatus';
import {
  emptyRelationSearchSelection, type RelationSearchControls, type RelationSearchResult, type RelationSearchSelection,
} from '../../../../../packages/schema/src/nativeRelationSearch';
import RelationPickerSearchControls from './RelationPickerSearchControls.vue';
import {
  MOBILE_CLIENT_TYPE, readMobileIntentSession, readMobileSessionTimeZone, rememberMobileSessionTimeZone, sameMobileIntentSession, type MobileIntentSession,
} from '../../runtime/intentSession';
import { isMobileRowNavigation, resolveMobileRowOpen } from './rowNavigation';
import { asDict, readPrimaryRecordResult, resolvePrimaryRecordPlan } from './primaryRecordSource';
import {
  mobileIntentTransportFailure, normalizeMobileIntentError as normalizeError, readMobileIntentResponse, shouldRetryMobileIntentError,
} from './intentFailure';
import {
  buildNativeCommand, commandDenialMessage, commandEntryAuthority, commandFeedbackFor, mobileCommandConfirmation, type NativeCommand,
} from './commandAuthority';
import { readRelationPage, resolveOptionDataSource, resolveRelationPage } from './followupDataSource';
import {
  applyRelationRowReceipts, createRelationRequestOwner, isRelationValueField, projectedRelationValues, readRelationRowReceipts, readUnifiedPagePatch, relationRowIdentity,
  relationRowsAt, resolveOnchangePagePatch, resolveRelationEditPolicy, uniqueRelationRow,
  type RelationRowIdentity, type RelationRowProjection,
} from './relationRowPatch';
import {
  buildMobilePersistence, captureRecordPersistence, inspectRecordWriteReceipt,
  persistenceOperation, recordPersistenceReadParams, type MobilePersistenceBaseline,
} from './recordPersistence';
import {
  buildRelationWriteCommands, equalRecordValue, normalizeLineValue, relationMembershipPage, relationRowIds, relationTextEditColumns,
  relationWriteColumns, relationWriteReadbackIds, type MembershipOperation, type RelationWriteBinding, type RelationWriteCommands,
} from './relationPersistence';
import { stageNativeRelation } from './relationNativeCommands';
import {
  canInspectStructuredValue, isReadableStructuredField, isReadonlyStructuredType, structuredFieldText,
  structuredValuePages,
} from './structuredField';
import { attachmentFieldText, isAttachmentField } from './attachmentField';
import {
  attachmentTimelineTarget, deleteTimelineAttachment, downloadTimelineAttachment, loadAttachmentTimelinePage,
  resolveAttachmentTimeline, timelineAttachmentDownloadEnabled, type AttachmentEntry,
  type AttachmentTimelinePage,
} from './attachmentTimeline';
import { readSubmissionReadinessNotice } from '../../../../../packages/schema/src/submissionReadinessWire';
import { hiddenLayoutContainerIds } from './layoutVisibility';
import { hasRecordFormOperation } from '../../../../../packages/schema/src/recordFormCapabilities';
import { readAttachmentDeletePolicy, type AttachmentDeletePolicy } from '../../../../../packages/schema/src/attachmentDeleteWire';
import {
  attachmentFileActionLabel, attachmentFileOpensNativeViewer, chooseAttachmentFile, clearAttachmentFilePreview, deliverAttachmentFile,
} from './mobileAttachmentFile';
import { resolveMobileAttachmentUpload, uploadMobileAttachment } from './mobileAttachmentUpload';
import {
  isPlainScalarType, matchesPlainScalarBaseline, normalizePlainScalarValue, plainScalarControl, plainScalarOnchangeValue,
  plainTextInput, type PlainScalarPolicy,
} from './plainScalarField';
import {
  combinePickedTime, datetimeParts, isTemporalFieldType, localDatetimeWire, readCalendarDate, readUserTimeZone,
  sameTemporalValue, temporalAuthority, temporalEmpty, temporalOnchangeValue, temporalWireValue, type TemporalParts, type TemporalPolicy,
} from './temporalField';
import {
  isNumericFieldType, matchesNumericBaseline, normalizeNumericValue, numericInputText, numericOnchangeValue, type NumericFieldPolicy,
} from './numericField';
import {
  dictionarySelectionOptions, isEmptyNativeSelection, nativeSelectionOnchangeValue, nativeSelectionOptions,
  sameSelectionOptions, selectionOptionLabel, type NativeSelectionPolicy, type SelectionOption,
} from './fieldSelection';
import { applyMemberValue, memberWriteCommands, toggleMemberSelection } from './many2manyMembers';
import {
  bindRelationPickerQuickCreate, canApplyRelationSelection, commitMany2oneSelection, executeRelationPickerQuickCreate, hasRelationCandidateAuthority, relationCandidateLabelParams, relationCandidateParams, readMany2oneIdentity, readRelationOption,
  readRelationCandidatePage, type RelationOption,
  indexRelationPickerOccurrences, relationPickerOccurrence, relationPickerSearchControls, relationPickerSearchParams, readRelationPickerSearchPage,
} from './relationCandidates';
import {
  changeRelationChild, childModifierAllows, initializeRelationChild,
  mergeChildModifiers, relationChildFieldNames, type RelationChildParent, type RelationChildProjection,
} from './relationChildInteraction';

type Dict = Record<string, unknown>;

interface ContractWidget {
  widgetId: string;
  widgetType: string;
  fieldCode: string;
  label: string;
  componentKey: string;
  dataKey: string;
  dictKey: string;
  summaryFields: string[];
  editFields: string[];
  subview: Dict;
  blockType: string;
  valueType: string;
  fieldType: string;
  nativeFieldType: string;
  referenceModelField: string;
  attachment: boolean;
  filename: unknown;
  fieldSize: unknown;
  fieldTrim: unknown;
  technical: boolean;
  widgetAuth: string;
  relationModel: string;
  relationEntry: Dict;
  relationInverse: string;
  relationContext: unknown;
  relationContextSource: unknown;
  relationDraftPolicy: unknown;
  relationSearchEntry: unknown;
  relationQuickCreate: unknown;
  nativeOccurrence: Dict;
  nativeWidget: string;
  nativeSelection: SelectionOption[] | null;
  numericDigits: unknown;
  temporal: unknown;
  currencyField: string;
  descriptorDomain: unknown;
  domainExpression: unknown;
  runtimeDomain: unknown;
  optionDomain: unknown;
  optionDomainRaw: string;
  optionContextRaw: string;
  visible: boolean;
  readonly: boolean;
  required: boolean;
  disabled: boolean;
}

interface ContractAction extends NativeCommand {
  actionKey: string;
  label: string;
  intent: string;
  triggerType: string;
  dispatchMode: string;
  submitPolicy: Dict;
  tracePolicy: Dict;
  refreshMode: string;
  targetScope: string;
  targetIds: string[];
  dependencyTargets: string[];
  target: Dict;
  semantics: Dict;
  safety: Dict;
  presentation: Dict;
  requiredParams: string[];
  denialMessage: string;
  visible: boolean;
  disabled: boolean;
}

interface StructuredInspector {
  label: string;
  pages: string[];
  page: number;
  ownsRead: () => boolean;
}

interface RelationBlock extends RelationRowProjection, RelationWriteBinding {
  widgetId: string;
  label: string;
  rowCount: number;
  total: number;
  moreCount: number;
  canLoadMore: boolean;
  editFields: string[];
  editPolicy: ReturnType<typeof resolveRelationEditPolicy>;
  readModel: string;
  childProjection: RelationChildProjection;
  pageSize: number;
  rows: RelationDisplayRow[];
}

interface RelationDisplayRow {
  key: string;
  canEdit: boolean;
  canRemove: boolean;
  summary: string;
  raw: Dict;
}

interface RelationEditorState {
  session: number;
  visible: boolean;
  mode: 'create' | 'edit';
  block: RelationBlock | null;
  row: RelationDisplayRow | null;
  ownsDraft: (() => boolean) | null;
  values: Dict;
  initialized: boolean;
  phase: 'initializing' | 'changing' | 'ready' | 'error';
  changed: string[];
  modifiers: Dict;
  warnings: string[];
  error: string;
}

interface RelationPickerState {
  multiple: boolean;
  label: string;
  canSearch: boolean;
  selected: Set<number>;
  labels: Map<number, string>;
  options: RelationOption[];
  searchInput: string;
  search: string;
  searchPending: boolean;
  controls?: RelationSearchControls;
  selection: RelationSearchSelection;
  result?: RelationSearchResult<RelationOption>;
  retryAppend: boolean;
  creating?: boolean;
  createMessage?: string;
  createError?: string;
  labelStatus: 'idle' | 'loading' | 'attempted' | 'failed';
  stale: boolean;
  next: number | null;
  loading: boolean;
  error: string;
  field: ContractWidget;
  ownsDraft: () => boolean;
}

interface SelectionEditorState {
  field: ContractWidget;
  options: readonly SelectionOption[];
  current: unknown;
  ownsDraft: () => boolean;
}

const DEFAULT_ONCHANGE_DEBOUNCE_MS = 300;
const STANDARD_FORM_ACTIONS = ['form.save', 'form.validate', 'record.delete'];

const loading = ref(false);
const error = ref('');
const contract = ref<Dict | null>(null);
const routeQuery = ref<Dict>({});
const dataLoading = ref(false);
const dataError = ref('');
const records = ref<Dict[]>([]);
const recordTotal = ref<number | null>(null);
const nextOffset = ref<number | null>(null);
let contractGeneration = 0;
let contractSession: MobileIntentSession | null = null;
let recordReadGeneration = 0;
let commandGeneration = 0;
let onchangeGeneration = 0;
let draftRowSequence = 0;
let nativeRelationSequence = 0;
let pageActive = false;
const activeRecordDataKey = ref('');
const runningActionId = ref('');
const commandFailure = ref('');
const persistenceBaseline = ref<(MobilePersistenceBaseline & { endpoint: string; credential: string }) | null>(null);
const persistenceRecovery = ref('');
const originalRelationRows = shallowRef<Dict>({});
const relationMembership = shallowRef(new Map<string, ReadonlyMap<number, MembershipOperation>>());
const pendingFieldActions = new Map<string, { field: ContractWidget; triggerType: string }>();
const relationLoadingKey = ref('');
const relationErrorKey = ref('');
const relationError = ref('');
const remoteSelectionLoadingKey = ref('');
const warningMessages = ref<string[]>([]);
const relationEditor = ref<RelationEditorState>(emptyRelationEditor());
const relationPicker = shallowRef<RelationPickerState | null>(null);
const namedSelectionIds = computed(() => {
  const picker = relationPicker.value;
  return picker ? [...picker.selected].filter(id => picker.labels.has(id)) : [];
});
const unresolvedSelectionCount = computed(() => (relationPicker.value?.selected.size ?? 0) - namedSelectionIds.value.length);
const selectionEditor = shallowRef<SelectionEditorState | null>(null);
const attachmentTimeline = shallowRef<{
  ownsRead: () => boolean;
  loading: boolean;
  result: AttachmentTimelinePage | null;
  error: string;
} | null>(null);
const visibleAttachmentTimeline = computed(() => attachmentTimeline.value?.ownsRead() ? attachmentTimeline.value : null);
const attachmentActionError = ref('');
const attachmentDownloadEnabled = computed(() => timelineAttachmentDownloadEnabled(runtimeContract.value));
const structuredInspector = shallowRef<StructuredInspector | null>(null);
const structuredInspectorCurrent = computed(() => Boolean(structuredInspector.value?.ownsRead()));
const editedNativeSelections = new Set<string>();
const editedNumericFields = new Set<string>();
const editedPlainFields = new Set<string>();
const editedTemporalFields = new Set<string>();
const editedRelationFields = new Map<string, ContractWidget>();
const temporalDrafts = shallowRef(new Map<string, TemporalParts & { error: string }>());
const sessionTimeZone = ref('');
const loadingSessionTimeZone = ref(false);
let attemptedTimeZoneSession: MobileIntentSession | null = null;
let timeZoneRequest: MobileIntentSession | null = null;
const selectionRequestOwner = createRelationRequestOwner();
const selectionEditorCurrent = computed(() => Boolean(selectionEditor.value && currentSelectionOptions(selectionEditor.value)));
const openingRelationPicker = ref(false);
const pickerRequestOwner = createRelationRequestOwner();
const childRequestOwner = createRelationRequestOwner();
let relationEditorSequence = 0;
let childActionTimer: ReturnType<typeof setTimeout> | null = null;
let fieldActionTimer: ReturnType<typeof setTimeout> | null = null;
let activeFieldFlush: Promise<void> | null = null;
let warningTimer: ReturnType<typeof setTimeout> | null = null;

const pageInfo = computed(() => asDict(contract.value?.pageInfo));
const layoutContract = computed(() => asDict(contract.value?.layoutContract));
const actionContract = computed(() => asDict(contract.value?.actionContract));
const dataContract = computed(() => asDict(contract.value?.dataContract));
const statusContract = computed(() => asDict(contract.value?.statusContract));
const runtimeContract = computed(() => asDict(contract.value?.runtimeContract));
const contractMeta = computed(() => asDict(contract.value?.meta));
const globalStatus = computed(() => collectGlobalStatus(statusContract.value));
const isPageReadable = computed(() => {
  const auth = asText(globalStatus.value.pageAuth).toLowerCase();
  return globalStatus.value.pageVisible !== false && auth !== 'none';
});
const isPageReadonly = computed(() => {
  const auth = asText(globalStatus.value.pageAuth).toLowerCase();
  return auth === 'read';
});
const submissionReadinessNotice = computed(() => !loading.value && !error.value && !dataError.value && isPageReadable.value
  ? readSubmissionReadinessNotice(contract.value) : null);
const pageTitle = computed(() => asText(pageInfo.value.pageName, '契约运行'));
const modelName = computed(() => asText(pageInfo.value.model));
const viewTypeLabel = computed(() => asText(pageInfo.value.viewType));
const contractVersion = computed(() => asText(pageInfo.value.contractVersion));
const clientType = computed(() => asText(pageInfo.value.clientType, MOBILE_CLIENT_TYPE));
const adaptMode = computed(() => asText(layoutContract.value.adaptMode));
const traceLabel = computed(() => asText(contractMeta.value.traceId || contractMeta.value.requestId || contractMeta.value.etag || contractMeta.value.snapshotId));
const runtimeLabel = computed(() => {
  const cachePolicy = asText(runtimeContract.value.cachePolicy);
  const retryPolicy = asDict(runtimeContract.value.retryPolicy);
  const maxRetries = asText(retryPolicy.maxRetries);
  return [cachePolicy, maxRetries ? `retry:${maxRetries}` : ''].filter(Boolean).join(' · ');
});
const widgets = computed(() => collectWidgets(layoutContract.value, statusContract.value));
const displayFields = computed(() => widgets.value.filter(isBusinessDisplayField));
const sceneBlocks = computed(() => isPageReadable.value ? widgets.value.filter((item) => item.visible && !item.technical && !item.attachment && !isReadonlyStructuredType(item.fieldType) && item.widgetType === 'display' && item.fieldCode) : []);
const actions = computed(() => collectActions(actionContract.value, statusContract.value));
const rowOpenActions = computed(() => actions.value.filter(action => !action.disabled
  && isMobileRowNavigation(action.sourceWidgetId, action.intent, action.target)));
const commandActions = computed(() => actions.value.filter(isExecutableCommandAction));
const isListSurface = computed(() => ['list', 'tree', 'kanban', 'table'].includes(viewTypeLabel.value));
const attachmentRecordAccess = computed(() => {
  if (!isPageReadable.value || loading.value || dataLoading.value || error.value || dataError.value) return null;
  const baseline = persistenceBaseline.value;
  const target = attachmentTimelineTarget(pageInfo.value, baseline, currentRecordId(), records.value[0]?.id);
  const session = resolveRuntimeEndpoint();
  return target && session && baseline && baseline.endpoint === session.endpoint && baseline.credential === session.token
    ? { target, baseline, session } : null;
});
const attachmentTimelineAccess = computed(() => {
  const access = attachmentRecordAccess.value;
  const policy = resolveAttachmentTimeline(runtimeContract.value, asDict(actionContract.value.surfacePolicies).attachment_timeline_paging);
  return access && policy ? { ...access, policy } : null;
});
const attachmentUploadAccess = computed(() => {
  const access = attachmentRecordAccess.value;
  const policy = resolveMobileAttachmentUpload(runtimeContract.value, asDict(actionContract.value.surfacePolicies).attachment_upload_parent_write);
  return access && policy && hasRecordFormOperation(globalStatus.value.effectiveRecordCapabilities, 'write')
    ? { ...access, policy } : null;
});
const attachmentUploadVersions = new WeakMap<MobilePersistenceBaseline, string | null>();
const attachmentUploadStatus = ref('');
type AttachmentPicker = { returning?: { ready: Promise<void>; resolve: () => void } };
const attachmentPicker = shallowRef<AttachmentPicker | null>(null);
const attachmentDeletion = computed<{ policy: AttachmentDeletePolicy | null; message?: string }>(() => {
  try {
    return { policy: readAttachmentDeletePolicy(asDict(actionContract.value.surfacePolicies).attachment_delete_parent_write) };
  } catch (err) {
    return { policy: null, message: normalizeError(err, '当前表单的附件删除协议不可用。') };
  }
});
watch(persistenceBaseline, closeAttachmentTimeline, { flush: 'sync' });
const recordFieldCount = computed(() => !isListSurface.value && records.value.length ? displayFields.value.length : 0);
const relationBlocks = computed<RelationBlock[]>(() => collectRelationBlocks(widgets.value, dataContract.value));
const relationEditorFields = computed(() => relationEditor.value.initialized
  ? (relationEditor.value.block?.editFields ?? []).filter(field => childModifierAllows(relationEditor.value.modifiers, field, 'invisible'))
  : []);
const authorizedPersistenceBaseline = computed(() => {
  const baseline = persistenceBaseline.value;
  if (!baseline || baseline.model !== modelName.value || baseline.id !== currentRecordId()
    || isListSurface.value || !isPageReadable.value || !['edit', 'admin'].includes(asText(globalStatus.value.pageAuth))) return null;
  return hasRecordFormOperation(globalStatus.value.effectiveRecordCapabilities, baseline.operation) ? baseline : null;
});
const formWriteBaseline = computed(() => {
  const baseline = authorizedPersistenceBaseline.value;
  return baseline && commandActions.value.some(action => action.visible && !action.disabled
    && persistenceOperation(action, modelName.value) === baseline.operation) ? baseline : null;
});
const editableRelationPickerFields = computed(() => {
  const baseline = formWriteBaseline.value;
  if (!baseline) return new Map<string, ContractWidget>();
  const byOccurrence = indexRelationPickerOccurrences(widgets.value.filter(isRelationPickerField), {
    model: baseline.model, id: baseline.id, viewId: formOnchangeViewId(),
  });
  return new Map([...byOccurrence].filter(([, field]) => isBusinessDisplayField(field) && !field.readonly && !field.disabled
    && (!field.widgetAuth || ['edit', 'admin'].includes(field.widgetAuth)) && baseline.fields.includes(field.fieldCode)
    && relationSelectionIds(field, baseline.row[field.fieldCode]) !== null && hasRelationCandidateAuthority(field)));
});
const nativeSelectionPolicies = computed(collectNativeSelectionPolicies);
const nativeNumericPolicies = computed(collectNativeNumericPolicies);
const nativePlainPolicies = computed(collectNativePlainPolicies);
const nativeTemporalPolicies = computed(() => new Map(widgets.value.flatMap(field => {
  const policy = canEditTemporalField(field) && temporalPolicy(field);
  return policy ? [[field.fieldCode, policy] as const] : [];
})));
const recordCountLabel = computed(() => {
  if (recordTotal.value !== null) return `${recordTotal.value} 条`;
  return `${records.value.length} 条`;
});
function readStorage(key: string): string {
  try {
    return String(uni.getStorageSync(key) || '').trim();
  } catch {
    return '';
  }
}

function asList(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function asText(value: unknown, fallback = ''): string {
  const text = String(value || '').trim();
  return text || fallback;
}

function asTextList(value: unknown): string[] {
  return asList(value).map((item) => asText(item)).filter(Boolean);
}

function parseMaybeJsonRecord(value: unknown): Dict {
  if (!value) return {};
  if (value && typeof value === 'object' && !Array.isArray(value)) return value as Dict;
  if (typeof value !== 'string') return {};
  try {
    const parsed = JSON.parse(value.trim());
    return asDict(parsed);
  } catch {
    return {};
  }
}

function requestIntent(endpoint: string, token: string, payload: Dict): Promise<Dict> {
  const generation = contractGeneration;
  const session = resolveRuntimeEndpoint();
  return requestIntentWithRetry(endpoint, token, payload, currentRuntimeRetryPolicy(), () => (
    pageActive && generation === contractGeneration && sameMobileIntentSession(session, resolveRuntimeEndpoint())
  ));
}

async function requestIntentWithRetry(
  endpoint: string, token: string, payload: Dict, retryPolicy: Dict, ownsRequest: () => boolean = () => true,
): Promise<Dict> {
  const maxRetries = Math.max(0, Math.min(3, Math.trunc(Number(retryPolicy.maxRetries ?? retryPolicy.max_retries) || 0)));
  const timeoutMs = intentTimeoutMs(retryPolicy);
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await requestIntentOnce(endpoint, token, payload, timeoutMs);
    } catch (err) {
      if (!ownsRequest() || !shouldRetryMobileIntentError(err) || attempt >= maxRetries) throw err;
      await delay(retryDelayMs(retryPolicy, attempt));
      if (!ownsRequest()) throw err;
    }
  }
}

function intentTimeoutMs(retryPolicy: Dict): number {
  return Math.max(3000, Number(retryPolicy.timeoutMs || retryPolicy.timeout_ms || retryPolicy.requestTimeoutMs || retryPolicy.request_timeout_ms) || 15000);
}

function requestIntentOnce(endpoint: string, token: string, payload: Dict, timeoutMs: number): Promise<Dict> {
  return new Promise((resolve, reject) => {
    uni.request({
      url: endpoint,
      method: 'POST',
      data: payload,
      timeout: timeoutMs,
      header: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
        'X-SC-Client-Type': MOBILE_CLIENT_TYPE,
      },
      success: (response) => {
        try {
          resolve(readMobileIntentResponse(Number(response.statusCode || 0), response.data, response.header));
        } catch (err) {
          reject(err);
        }
      },
      fail: () => reject(mobileIntentTransportFailure()),
    });
  });
}

function currentRuntimeRetryPolicy(): Dict {
  return asDict(asDict(contract.value?.runtimeContract).retryPolicy);
}

function retryDelayMs(retryPolicy: Dict, attempt: number): number {
  const baseDelay = Number(retryPolicy.backoffMs || retryPolicy.backoff_ms || retryPolicy.retryDelayMs || retryPolicy.retry_delay_ms) || 300;
  const multiplier = Math.max(1, Number(retryPolicy.backoffMultiplier || retryPolicy.backoff_multiplier) || 2);
  return Math.min(3000, Math.round(baseDelay * (multiplier ** attempt)));
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

async function loadContract(loadRelationPages = true) {
  const generation = ++contractGeneration;
  const session = readMobileIntentSession(readStorage);
  const retryPolicy = sameMobileIntentSession(contractSession, session) ? currentRuntimeRetryPolicy() : {};
  contractSession = null;
  contract.value = null;
  persistenceBaseline.value = null;
  invalidateCommand();
  clearScheduledFieldAction();
  clearRelationEditor();
  pickerRequestOwner.invalidate();
  relationPicker.value = null;
  closeSelectionEditor();
  closeStructuredInspector();
  closeAttachmentTimeline();
  editedRelationFields.clear();
  editedNativeSelections.clear();
  editedNumericFields.clear();
  editedPlainFields.clear();
  clearTemporalEdits();
  selectionRequestOwner.invalidate();
  openingRelationPicker.value = false;
  activeFieldFlush = null;
  originalRelationRows.value = {};
  relationMembership.value = new Map();
  pendingFieldActions.clear();
  sessionTimeZone.value = readMobileSessionTimeZone(session);
  loading.value = true;
  dataLoading.value = false;
  dataError.value = '';
  records.value = [];
  recordTotal.value = null;
  nextOffset.value = null;
  activeRecordDataKey.value = '';
  relationLoadingKey.value = '';
  relationErrorKey.value = '';
  relationError.value = '';
  remoteSelectionLoadingKey.value = '';
  error.value = '';
  clearWarningMessages();
  if (!session) {
    loading.value = false;
    uni.reLaunch({ url: '/pages/login/index' });
    return;
  }

  const { endpoint, token } = session;
  const targetParams = buildTargetParams();
  if (!targetParams) {
    loading.value = false;
    error.value = '当前入口缺少页面目标';
    return;
  }
  const targetKey = JSON.stringify(targetParams);
  const ownsLoad = () => pageActive && generation === contractGeneration
    && JSON.stringify(buildTargetParams()) === targetKey
    && sameMobileIntentSession(session, readMobileIntentSession(readStorage));
  try {
    const response = await requestIntentWithRetry(endpoint, token, {
      intent: 'ui.contract.v2',
      params: {
        client_type: MOBILE_CLIENT_TYPE,
        delivery_profile: 'mobile_compact',
        ...targetParams,
        limit: 20,
      },
    }, retryPolicy, ownsLoad);
    if (!ownsLoad()) return;
    const nextContract = asDict(response.data);
    contractSession = session;
    const nextGlobalStatus = collectGlobalStatus(asDict(nextContract.statusContract));
    if (nextGlobalStatus.pageVisible === false || asText(nextGlobalStatus.pageAuth).toLowerCase() === 'none') {
      contract.value = nextContract;
      error.value = asText(nextGlobalStatus.reasonCode, '当前页面无访问权限');
      return;
    }
    if (targetParams.render_profile === 'readonly' && nextGlobalStatus.effectiveRenderProfile !== 'readonly') {
      throw new Error('页面未返回已声明的只读视图，暂时无法打开记录。');
    }
    contract.value = nextContract;
    if (!sessionTimeZone.value && widgets.value.some(field => temporalAuthority(field.fieldType, field.temporal) === 'user')) {
      void loadSessionTimeZone(session);
    }
    originalRelationRows.value = asDict(asDict(nextContract.dataContract).relationRows);
    await loadRecords(endpoint, token, nextContract, false);
    if (loadRelationPages && ownsLoad()) await loadInitialRelationRows();
  } catch (err) {
    if (!ownsLoad()) return;
    error.value = normalizeError(err);
    contractSession = null;
    contract.value = null;
    records.value = [];
    recordTotal.value = null;
  } finally {
    if (pageActive && generation === contractGeneration) {
      if (ownsLoad()) loading.value = false;
      else await loadContract(loadRelationPages);
    }
  }
}

async function loadSessionTimeZone(session: MobileIntentSession, retry = false) {
  if (sameMobileIntentSession(timeZoneRequest, session)) return;
  if (!retry && sameMobileIntentSession(attemptedTimeZoneSession, session)) return;
  timeZoneRequest = session;
  attemptedTimeZoneSession = session;
  loadingSessionTimeZone.value = true;
  try {
    const response = await requestIntent(session.endpoint, session.token, {
      intent: 'system.init', params: { with: [], with_preload: false, client_type: MOBILE_CLIENT_TYPE, delivery_profile: 'mobile_compact' },
    });
    const runtime = resolveRuntimeEndpoint();
    if (timeZoneRequest !== session || !pageActive || !sameMobileIntentSession(session, runtime)) return;
    const timezone = readUserTimeZone(asDict(asDict(response.data).user).tz);
    if (timezone) {
      rememberMobileSessionTimeZone(session, timezone);
      sessionTimeZone.value = timezone;
    }
  } catch {
    // The form can still use calendar dates and keep its current values.
  } finally {
    if (timeZoneRequest === session) {
      timeZoneRequest = null;
      loadingSessionTimeZone.value = false;
    }
  }
}

function retrySessionTimeZone() {
  const runtime = resolveRuntimeEndpoint();
  if (runtime) void loadSessionTimeZone(runtime, true);
}

async function loadRecords(endpoint: string, token: string, nextContract: Dict, append: boolean) {
  if (append && (dataLoading.value || nextOffset.value === null)) return;
  const session = resolveRuntimeEndpoint();
  if (!pageActive || session?.endpoint !== endpoint || session.token !== token) return;
  const generation = contractGeneration;
  const readGeneration = ++recordReadGeneration;
  const isCurrent = () => pageActive && generation === contractGeneration && readGeneration === recordReadGeneration
    && sameMobileIntentSession(session, resolveRuntimeEndpoint());
  const plan = resolvePrimaryRecordPlan(nextContract);
  dataError.value = '';
  if (!append) {
    persistenceBaseline.value = null;
    dataLoading.value = false;
    records.value = [];
    recordTotal.value = null;
    nextOffset.value = null;
    activeRecordDataKey.value = '';
  }
  if (plan.kind === 'gap') {
    dataError.value = plan.message;
    return;
  }
  if (plan.kind === 'inline') {
    records.value = plan.rows;
    recordTotal.value = plan.total;
    activeRecordDataKey.value = plan.key;
    nextOffset.value = null;
    return;
  }
  if (append && !plan.pagination) return;

  const offset = append ? nextOffset.value : plan.params.offset;
  dataLoading.value = true;
  try {
    const runtimePolicy = asDict(nextContract.runtimeContract);
    const params = { ...recordPersistenceReadParams(plan.params, runtimePolicy), ...contractTraceParams(nextContract) };
    if (append && plan.pagination) params[plan.pagination.offsetParam] = offset;
    const response = await requestIntentWithRetry(endpoint, token, { intent: plan.intent, params },
      currentRuntimeRetryPolicy(), isCurrent);
    if (!isCurrent()) return;
    const current = contract.value || nextContract;
    const currentData = asDict(current.dataContract);
    const result = readPrimaryRecordResult(plan, response.data, currentData.mainData, Number(offset ?? 0));
    let defaultRelations: NativeRelationStage | null = null;
    if (plan.op !== 'list' && result.rows.length === 1) {
      let baseline = captureRecordPersistence(plan.params, runtimePolicy, result.rows[0]);
      if (plan.op === 'default_get') {
        baseline = { ...baseline, row: normalizeFormDefaults(baseline.row, baseline.fields, asTextList(asDict(response.meta).fields)) };
      }
      if (plan.op === 'default_get' && hasNativeRelationValues(baseline.row)) {
        defaultRelations = await prepareNativeRelations(baseline.row, baseline, 'default', { endpoint, token }, isCurrent);
        if (!defaultRelations || !isCurrent()) return;
        baseline = { ...baseline, row: defaultRelations.values };
        originalRelationRows.value = defaultRelations.original;
        relationMembership.value = defaultRelations.membership;
      }
      editedRelationFields.clear();
      editedNativeSelections.clear();
      editedNumericFields.clear();
      editedPlainFields.clear();
      clearTemporalEdits();
      persistenceBaseline.value = { ...baseline, endpoint, credential: token };
      if (plan.op === 'read') persistenceRecovery.value = '';
      result.rows = [baseline.row];
    }
    records.value = append ? records.value.concat(result.rows) : result.rows;
    activeRecordDataKey.value = plan.key;
    recordTotal.value = result.total;
    nextOffset.value = result.nextOffset;
    if (plan.op === 'list') {
      syncRecordDataContractRows(current, plan.key, records.value, Number(plan.params.limit));
    } else {
      contract.value = { ...current, dataContract: { ...currentData, mainData: result.rows[0] ?? {},
        ...(defaultRelations ? { relationRows: defaultRelations.rows } : {}) } };
    }
  } catch (err) {
    if (isCurrent()) dataError.value = normalizeError(err, '业务数据读取失败');
  } finally {
    if (isCurrent()) dataLoading.value = false;
    else if (append && pageActive && generation === contractGeneration && readGeneration === recordReadGeneration) {
      await loadContract();
    }
  }
}

function closeAttachmentTimeline() {
  attachmentTimeline.value = null;
  attachmentActionError.value = '';
  attachmentUploadStatus.value = '';
}

function openAttachmentTimeline() {
  const access = attachmentTimelineAccess.value;
  if (!access || !pageActive || runningActionId.value || visibleAttachmentTimeline.value) return;
  const generation = contractGeneration;
  const ownsRead = () => {
    const current = attachmentTimelineAccess.value;
    const session = resolveRuntimeEndpoint();
    return pageActive && generation === contractGeneration && current?.baseline === access.baseline
      && current.target.id === access.target.id && current.target.model === access.target.model
      && current.policy.limit === access.policy.limit && current.policy.label === access.policy.label
      && current.policy.paging === access.policy.paging
      && session?.endpoint === access.session.endpoint && session.token === access.session.token;
  };
  attachmentTimeline.value = { ownsRead, loading: false, result: null, error: '' };
  void loadAttachmentTimeline();
}

async function loadAttachmentTimeline(restart = false) {
  const access = attachmentTimelineAccess.value;
  const panel = attachmentTimeline.value;
  if (!access || !panel?.ownsRead() || panel.loading || runningActionId.value || (!restart && panel.result?.next === null)) return;
  const previous = restart ? null : panel.result;
  let request = { ...panel, result: previous, loading: true, error: '' };
  attachmentTimeline.value = request;
  const ownsResponse = () => {
    if (attachmentTimeline.value !== request) return false;
    if (panel.ownsRead()) return true;
    closeAttachmentTimeline();
    return false;
  };
  try {
    const result = await loadAttachmentTimelinePage({
      target: access.target,
      policy: access.policy,
      previous,
      owns: ownsResponse,
      onRestart: () => {
        request = { ...request, result: null };
        attachmentTimeline.value = request;
      },
      read: async ({ intent, params }) => {
        const response = await requestIntentOnce(access.session.endpoint, access.session.token, {
          intent, params: { ...contractTraceParams(contract.value), ...params },
        }, intentTimeoutMs(currentRuntimeRetryPolicy()));
        return response.data;
      },
    });
    if (result && ownsResponse()) attachmentTimeline.value = { ...request, result, loading: false };
  } catch (err) {
    if (!ownsResponse()) return;
    attachmentTimeline.value = { ...request, result: null, loading: false, error: normalizeError(err, '读取记录附件失败') };
  }
}

function hasAttachmentAffectedDraft(baseline: MobilePersistenceBaseline) {
  return hasRelationDraftChanges() || hasRelationPickerDraftChanges() || hasTypedScalarDraftChanges(baseline, records.value[0]);
}

async function selectTimelineAttachmentUpload() {
  const access = attachmentUploadAccess.value;
  if (!access || !pageActive || attachmentPicker.value || runningActionId.value || visibleAttachmentTimeline.value?.loading
    || pendingFieldActions.size || activeFieldFlush || relationLoadingKey.value || persistenceRecovery.value) return;
  const requiresCleanForm = access.policy.effect !== 'attachment_only' || attachmentFileOpensNativeViewer();
  const hasDraft = () => hasAttachmentAffectedDraft(access.baseline);
  attachmentActionError.value = '';
  attachmentUploadStatus.value = '';
  if (requiresCleanForm && hasDraft()) {
    attachmentActionError.value = '请先保存当前修改，再上传附件。';
    return;
  }
  const { endpoint, token } = access.session;
  const fingerprint = JSON.stringify([access.target, access.policy, routeQuery.value]);
  const initialGeneration = contractGeneration;
  const picker: AttachmentPicker = {};
  attachmentPicker.value = picker;
  let generation: number | undefined;
  const ownsPicker = () => {
    const current = attachmentUploadAccess.value;
    const session = resolveRuntimeEndpoint();
    return attachmentPicker.value === picker && pageActive && current && session?.endpoint === endpoint && session.token === token
      && JSON.stringify([current.target, current.policy, routeQuery.value]) === fingerprint;
  };
  try {
    const file = await chooseAttachmentFile(access.policy.types);
    if (!file) return;
    if (picker.returning) await picker.returning.ready;
    const current = attachmentUploadAccess.value;
    if (!current || !ownsPicker() || (!picker.returning && initialGeneration !== contractGeneration)
      || (requiresCleanForm && hasAttachmentAffectedDraft(current.baseline)) || runningActionId.value
      || pendingFieldActions.size || activeFieldFlush || relationLoadingKey.value || persistenceRecovery.value
      || relationPicker.value || selectionEditor.value || structuredInspector.value || relationEditor.value.visible) return;
    generation = ++commandGeneration;
    const owns = () => {
      const session = resolveRuntimeEndpoint();
      return generation === commandGeneration && pageActive && current === attachmentUploadAccess.value
        && session?.endpoint === endpoint && session.token === token;
    };
    const baseline = current.baseline;
    const parentToken = attachmentUploadVersions.has(baseline) ? attachmentUploadVersions.get(baseline) ?? null : baseline.token;
    runningActionId.value = 'file.upload';
    const result = await uploadMobileAttachment({
      target: current.target, policy: current.policy, file, owns, token: parentToken,
      rememberVersion: (value) => attachmentUploadVersions.set(baseline, value),
      request: async ({ intent, params, context }) => {
        const response = await requestIntentOnce(endpoint, token, {
          intent, params: { ...contractTraceParams(contract.value), ...params }, ...(context ? { context } : {}),
        }, intentTimeoutMs(currentRuntimeRetryPolicy()));
        return response.data;
      },
    });
    if (!result || !owns()) return;
    runningActionId.value = '';
    if ((result.effect !== 'attachment_only' || result.warning) && !hasAttachmentAffectedDraft(baseline)) {
      const next = contractGeneration + 1;
      await loadContract();
      if (contractGeneration !== next || !ownsPicker()) return;
      openAttachmentTimeline();
    } else {
      if (result.warning) persistenceRecovery.value = result.warning;
      if (visibleAttachmentTimeline.value) await loadAttachmentTimeline(true);
      else openAttachmentTimeline();
    }
    if (!ownsPicker()) return;
    if (result.warning) attachmentActionError.value = result.warning;
    else attachmentUploadStatus.value = `附件“${result.name}”已上传。`;
  } catch (err) {
    if (picker.returning) await picker.returning.ready;
    if (ownsPicker() && (generation === undefined || generation === commandGeneration)) {
      attachmentActionError.value = normalizeError(err, '上传附件失败，请核对附件列表。');
    }
  } finally {
    if (attachmentPicker.value === picker) attachmentPicker.value = null;
    if (generation === commandGeneration) runningActionId.value = '';
  }
}

async function openTimelineAttachmentFile(entry: AttachmentEntry) {
  const access = attachmentTimelineAccess.value;
  const panel = visibleAttachmentTimeline.value;
  if (!access || !panel || panel.loading || runningActionId.value || !attachmentDownloadEnabled.value || !entry.downloadAuthorized) return;
  if (attachmentFileOpensNativeViewer() && (hasAttachmentAffectedDraft(access.baseline) || pendingFieldActions.size || activeFieldFlush)) {
    attachmentActionError.value = '请先保存当前修改，再打开微信文件预览。';
    return;
  }
  const generation = ++commandGeneration;
  const owns = () => generation === commandGeneration && panel.ownsRead()
    && visibleAttachmentTimeline.value?.ownsRead === panel.ownsRead && attachmentDownloadEnabled.value
    && Boolean(visibleAttachmentTimeline.value.result?.entries.some(row => row.id === entry.id && row.downloadAuthorized));
  attachmentActionError.value = '';
  runningActionId.value = 'file.download';
  try {
    const { endpoint, token } = access.session;
    const file = await downloadTimelineAttachment({
      target: access.target, attachment: entry, owns,
      request: async ({ intent, params }) => {
        const response = await requestIntentOnce(endpoint, token, {
          intent, params: { ...contractTraceParams(contract.value), ...params },
        }, intentTimeoutMs(currentRuntimeRetryPolicy()));
        return response.data;
      },
    });
    if (file && owns()) await deliverAttachmentFile(file, owns);
  } catch (err) {
    if (owns()) attachmentActionError.value = normalizeError(err, '读取附件失败。');
  } finally {
    if (generation === commandGeneration) runningActionId.value = '';
  }
}

async function confirmTimelineAttachmentDeletion(entry: AttachmentEntry) {
  const access = attachmentTimelineAccess.value;
  const panel = visibleAttachmentTimeline.value;
  const policy = attachmentDeletion.value.policy;
  if (!access || !panel || panel.loading || !policy || !entry.deleteAuthorized || runningActionId.value
    || pendingFieldActions.size || activeFieldFlush || relationLoadingKey.value) return;
  const hasDraft = () => hasAttachmentAffectedDraft(access.baseline);
  if (policy.effect !== 'attachment_only' && hasDraft()) {
    attachmentActionError.value = '请先保存当前修改，再删除可能影响父记录的附件。';
    return;
  }
  const generation = ++commandGeneration;
  const owns = () => generation === commandGeneration && panel.ownsRead()
    && visibleAttachmentTimeline.value?.ownsRead === panel.ownsRead;
  const declaration = JSON.stringify(policy);
  const canDispatch = () => declaration === JSON.stringify(attachmentDeletion.value.policy)
    && Boolean(visibleAttachmentTimeline.value?.result?.entries.some(row => row.id === entry.id && row.deleteAuthorized))
    && (policy.effect === 'attachment_only' || !hasDraft());
  attachmentActionError.value = '';
  runningActionId.value = 'chatter.attachment.delete';
  try {
    const choice = await requestCommandDialog({ title: '删除附件', content: `附件“${entry.name}”删除后无法恢复，是否继续？`,
      confirmText: '确认删除', cancelText: '取消' });
    if (!choice.confirmed || !owns()) return;
    const { endpoint, token } = access.session;
    const result = await deleteTimelineAttachment({
      target: access.target, attachment: entry, policy, owns, canDispatch,
      request: async ({ intent, params, context }) => {
        const response = await requestIntentOnce(endpoint, token, {
          intent, params: { ...contractTraceParams(contract.value), ...params }, ...(context ? { context } : {}),
        }, intentTimeoutMs(currentRuntimeRetryPolicy()));
        return response.data;
      },
    });
    if (!result || !owns()) return;
    if (result.effect !== 'attachment_only' || result.warning) {
      if (!hasDraft()) {
        const next = contractGeneration + 1;
        await loadContract();
        const current = attachmentTimelineAccess.value;
        if (contractGeneration === next && current?.target.id === access.target.id && current.target.model === access.target.model
          && current.session.endpoint === endpoint && current.session.token === token) {
          openAttachmentTimeline();
          if (result.warning) attachmentActionError.value = result.warning;
        }
        return;
      }
      persistenceRecovery.value = result.warning || '附件已删除，父记录已更新。当前草稿已保留，请核对后重新加载。';
    }
    runningActionId.value = '';
    await loadAttachmentTimeline(true);
  } catch (err) {
    if (owns()) attachmentActionError.value = normalizeError(err, '删除附件失败。');
  } finally {
    if (generation === commandGeneration) runningActionId.value = '';
  }
}

async function loadMoreRecords() {
  if (!contract.value || loading.value) return;
  const runtime = resolveRuntimeEndpoint();
  if (!runtime) {
    await loadContract();
    return;
  }
  await loadRecords(runtime.endpoint, runtime.token, contract.value, true);
}

async function loadMoreRelationRows(block: RelationBlock) {
  const runtime = resolveRuntimeEndpoint();
  if (!runtime || !contract.value || relationLoadingKey.value || relationEditor.value.visible
    || isRelationDraftDirty(block.dataKey) || runningActionId.value) return;
  const generation = contractGeneration;
  const recordId = currentRecordId();
  const rowFrame = currentRelationRows()[block.dataKey];
  const ownsPage = () => {
    const current = resolveRuntimeEndpoint();
    return pageActive && generation === contractGeneration && currentRecordId() === recordId
      && current?.endpoint === runtime.endpoint && current.token === runtime.token;
  };
  const source = resolveRelationPage(asDict(contract.value.dataContract), [block.dataKey, block.fieldCode, block.widgetId]);
  const ids = relationIdsForNextPage(block);
  const baseline = persistenceBaseline.value;
  if (!source && (!ids.length || !baseline)) return;
  relationLoadingKey.value = block.dataKey;
  relationErrorKey.value = '';
  relationError.value = '';
  try {
    const data = source ? asDict((await requestIntent(runtime.endpoint, runtime.token, {
      intent: source.intent, params: { ...source.params, ...contractTraceParams(contract.value),
        dataKey: block.dataKey, data_key: block.dataKey, fieldCode: block.fieldCode, field_code: block.fieldCode },
    })).data) : { records: await readOwnedRelationRows(block, ids, baseline!.scope, runtime) };
    if (ownsPage() && currentRelationRows()[block.dataKey] === rowFrame && !isRelationDraftDirty(block.dataKey) && !runningActionId.value) {
      mergeRelationRowsResponse(block, data, source?.params.offset ?? 0);
    }
  } catch (err) {
    if (!ownsPage()) return;
    relationErrorKey.value = block.dataKey;
    relationError.value = normalizeError(err, '子表加载失败');
  } finally {
    if (generation === contractGeneration) relationLoadingKey.value = '';
  }
}

function relationIdsForNextPage(block: Pick<RelationBlock, 'fieldType' | 'readModel' | 'fieldCode' | 'dataKey' | 'pageSize'>) {
  if (block.fieldType !== 'one2many' || !block.readModel) return [];
  return relationMembershipPage(persistenceBaseline.value?.row[block.fieldCode], currentRelationRows()[block.dataKey], block.pageSize);
}

async function loadInitialRelationRows() {
  const runtime = resolveRuntimeEndpoint();
  const baseline = persistenceBaseline.value;
  if (!runtime || !baseline || baseline.operation !== 'write') return;
  const generation = contractGeneration;
  const ownsRead = () => {
    const current = resolveRuntimeEndpoint();
    return pageActive && generation === contractGeneration && persistenceBaseline.value === baseline
      && current?.endpoint === runtime.endpoint && current.token === runtime.token;
  };
  const blocks = relationBlocks.value;
  const plans = blocks.filter(block => !block.rowCount && relationIdsForNextPage(block).length
    && blocks.findIndex(item => item.dataKey === block.dataKey) === blocks.indexOf(block)
    && blocks.every(item => item.dataKey !== block.dataKey || item.fieldCode === block.fieldCode));
  await Promise.all(plans.map(async (block) => {
    try {
      const rows = await readOwnedRelationRows(block, relationIdsForNextPage(block), baseline.scope, runtime);
      if (ownsRead() && !isRelationDraftDirty(block.dataKey)) {
        mergeRelationRowsResponse(block, { records: rows }, 0);
      }
    } catch (err) {
      if (ownsRead()) {
        relationErrorKey.value = block.dataKey;
        relationError.value = normalizeError(err, '子表加载失败');
      }
    }
  }));
}

function mergeRelationRowsResponse(block: RelationBlock, data: Dict, requestedOffset: number) {
  const current = asDict(contract.value);
  const currentData = asDict(current.dataContract);
  const relationRows = asDict(currentData.relationRows);
  const pagination = asDict(currentData.pagination);
  const currentRows = asList(relationRows[block.dataKey]).map((item) => asDict(item)).filter((item) => Object.keys(item).length);
  const nextRows = extractRelationResponseRows(data, block.dataKey);
  const ownedIds = new Set(relationRowIds(persistenceBaseline.value?.row[block.fieldCode]) ?? []);
  if (block.fieldType === 'one2many' && nextRows.some(row => !ownedIds.has(relationRowIdentity(row).id))) {
    throw new Error('子表分页返回了当前记录成员范围外的行。');
  }
  const mergedRows = mergeRowsById(currentRows, nextRows);
  const previousPage = asDict(pagination[block.dataKey] || pagination[block.fieldCode] || pagination[block.widgetId]);
  contract.value = {
    ...current,
    dataContract: {
      ...currentData,
      relationRows: {
        ...relationRows,
        [block.dataKey]: mergedRows,
      },
      pagination: {
        ...pagination,
        [block.dataKey]: readRelationPage(data, block.dataKey, previousPage, requestedOffset, nextRows.length),
      },
    },
  };
  originalRelationRows.value = { ...originalRelationRows.value, [block.dataKey]: mergedRows };
}

function extractRelationResponseRows(data: Dict, dataKey: string): Dict[] {
  const relationRows = asDict(data.relationRows);
  const tableRows = asDict(data.tableRows);
  const rows = relationRows[dataKey] ?? tableRows[dataKey] ?? data.records ?? data.rows ?? data.items;
  return asList(rows).map((item) => asDict(item)).filter((item) => Object.keys(item).length);
}

function mergeRowsById(baseRows: Dict[], patchRows: Dict[]): Dict[] {
  const out = [...baseRows];
  const indexById = new Map<string, number>();
  out.forEach((row, index) => {
    const id = asText(row.id);
    if (id) indexById.set(id, index);
  });
  patchRows.forEach((row) => {
    const id = asText(row.id);
    const index = id ? indexById.get(id) : undefined;
    if (index === undefined) {
      if (id) indexById.set(id, out.length);
      out.push(row);
    } else {
      out[index] = { ...out[index], ...row };
    }
  });
  return out;
}

function syncRecordDataContractRows(current: Dict, key: string, nextRows: Dict[], limit: number) {
  const currentData = asDict(current.dataContract);
  const rowSection = asDict(current.pageInfo).viewType === 'tree' ? 'treeData' : 'tableRows';
  const pagination = asDict(currentData.pagination);
  contract.value = {
    ...current,
    dataContract: {
      ...currentData,
      [rowSection]: { ...asDict(currentData[rowSection]), [key]: nextRows },
      pagination: {
        ...pagination,
        [key]: {
          ...asDict(pagination[key]),
          limit,
          pageSize: limit,
          next_offset: nextOffset.value,
          total: recordTotal.value,
        },
      },
    },
  };
}

function buildTargetParams(): Dict | null {
  const query = routeQuery.value;
  const viewType = asText(query.view_type || query.viewType);
  const params = { ...(viewType ? { view_type: viewType } : {}), ...contractRouteParams(query) };
  const sceneKey = asText(query.scene_key || query.sceneKey);
  if (sceneKey) return { source_type: 'scene_contract', scene_key: sceneKey, ...params };

  const subject = asText(query.subject).toLowerCase();
  const menuId = asText(query.menu_id || query.menuId || (subject === 'menu' ? query.id : ''));
  const actionId = asText(query.action_id || query.actionId || (subject === 'action' ? query.id : ''));
  if (actionId) {
    return { op: 'action_open', action_id: actionId, ...(menuId ? { menu_id: menuId } : {}), ...params };
  }
  if (menuId) return { op: 'menu', menu_id: menuId, ...params };
  const model = asText(query.model);
  return model ? { op: 'model', model, ...params } : null;
}

function collectWidgets(layout: Dict, status: Dict): ContractWidget[] {
  const rows: ContractWidget[] = [];
  const widgetStatus = collectWidgetStatus(status);
  const containerStatus = collectContainerStatus(status);
  const selectorStatus = collectSelectorStatus(status);
  const hiddenOwners = hiddenLayoutContainerIds(layout.containerTree);
  function walkContainers(containers: unknown[], inherited: Dict = {}) {
    containers.forEach((container) => {
      const row = asDict(container);
      const containerId = asText(row.containerId);
      const containerSelectorState = resolveSelectorStatus(selectorStatus, [containerId]);
      const state = { ...containerSelectorState, ...asDict(containerStatus[containerId]) };
      const containerVisible = inherited.visible === false || row.visible === false || state.visible === false ? false : state.visible;
      const containerDisabled = inherited.disabled === true || state.disabled === true ? true : state.disabled;
      const nextState: Dict = {
        visible: containerVisible,
        disabled: containerDisabled,
      };
      asList(row.widgetList).forEach((item) => {
        const widget = asDict(item);
        const widgetId = asText(widget.widgetId);
        if (!widgetId) return;
        const fieldCode = asText(widget.fieldCode);
        const widgetSelectorState = resolveSelectorStatus(selectorStatus, [widgetId, fieldCode, `${containerId}.${fieldCode}`, `${containerId}.${widgetId}`]);
        const widgetState = { ...widgetSelectorState, ...asDict(widgetStatus[widgetId]) };
        const config = asDict(widget.componentConfig);
        const descriptor = asDict(widget.fieldDescriptor);
        const occurrence = relationPickerOccurrence(row, widgetId, fieldCode);
        const fieldInfo = asDict(occurrence?.fieldInfo);
        const nativeType = descriptor.fieldType || descriptor.ttype || descriptor.type;
        const relation = descriptor.relation || config.relation;
        const attachment = isAttachmentField(nativeType || config.fieldType, relation);
        const fieldType = asText(attachment && nativeType ? nativeType : descriptor.fieldType || config.fieldType || nativeType);
        rows.push({
          widgetId,
          widgetType: asText(widget.widgetType),
          fieldCode,
          label: asText(widget.label, asText(fieldCode, widgetId)),
          componentKey: asText(widget.componentKey),
          dataKey: asText(config.dataKey),
          dictKey: asText(config.dictKey),
          summaryFields: collectSummaryFields(config),
          editFields: collectRelationEditFields(config),
          subview: asDict(descriptor.subview || asDict(row.fieldInfo).subview),
          blockType: asText(config.blockType),
          valueType: asText(config.valueType || config.type || widget.valueType || widget.value_type),
          fieldType,
          attachment,
          filename: descriptor.filename,
          nativeFieldType: asText(descriptor.fieldType),
          referenceModelField: typeof descriptor.referenceModelField === 'string' ? descriptor.referenceModelField : '',
          fieldSize: descriptor.size,
          fieldTrim: descriptor.trim,
          technical: descriptor.technical === true,
          widgetAuth: asText(widgetState.auth),
          relationModel: asText(relation),
          relationEntry: asDict(descriptor.relationEntry || config.relationEntry),
          relationInverse: asText(descriptor.relationField || descriptor.relation_field || config.relationField),
          relationContext: descriptor.context ?? asDict(row.fieldInfo).context ?? config.context,
          relationContextSource: !occurrence && widget.ownerContainerId && widget.nativeLocator ? null : fieldInfo.relationContext,
          relationDraftPolicy: fieldInfo.relationDraftPolicy,
          relationSearchEntry: fieldInfo.relation_entry ?? fieldInfo.relationEntry,
          relationQuickCreate: fieldInfo.relationQuickCreate,
          nativeOccurrence: asDict(occurrence?.nativeIdentity ?? widget.nativeIdentity ?? row.nativeIdentity),
          nativeWidget: asText(config.nativeWidget || descriptor.widgetType),
          nativeSelection: nativeSelectionOptions(descriptor.selection),
          numericDigits: descriptor.digits,
          temporal: descriptor.temporal,
          currencyField: asText(descriptor.currencyField),
          descriptorDomain: descriptor.domain,
          domainExpression: descriptor.domainExpression,
          runtimeDomain: widgetState.domain ?? widgetState.domain_raw ?? widgetState.domainRaw,
          optionDomain: widgetState.domain || widgetState.domain_raw || config.domain || config.domain_raw || widget.domain || widget.domain_raw,
          optionDomainRaw: asText(widgetState.domain_raw || widgetState.domainRaw || config.domain_raw || config.domainRaw || widget.domain_raw || widget.domainRaw),
          optionContextRaw: asText(widgetState.context_raw || widgetState.contextRaw || config.context_raw || config.contextRaw || widget.context_raw || widget.contextRaw),
          visible: widgetState.visible !== false && nextState.visible !== false && widget.visible !== false
            && occurrence?.visible !== false && !hiddenOwners.has(asText(widget.ownerContainerId)),
          readonly: widgetState.readonly === true || config.readonly === true || descriptor.readonly === true || nextState.disabled === true,
          required: widgetState.required === true || descriptor.required === true || config.required === true,
          disabled: widgetState.disabled === true || nextState.disabled === true,
        });
      });
      walkContainers(asList(row.children), nextState);
    });
  }
  walkContainers(asList(layout.containerTree));
  return rows;
}

function collectContainerStatus(status: Dict): Record<string, Dict> {
  return asList(status.containerStatus).reduce<Record<string, Dict>>((acc, item) => {
    const row = asDict(item);
    const containerId = asText(row.containerId);
    if (containerId) acc[containerId] = row;
    return acc;
  }, {});
}

function collectWidgetStatus(status: Dict): Record<string, Dict> {
  return asList(status.widgetStatus).reduce<Record<string, Dict>>((acc, item) => {
    const row = asDict(item);
    const widgetId = asText(row.widgetId);
    if (widgetId) acc[widgetId] = row;
    return acc;
  }, {});
}

function collectSelectorStatus(status: Dict): Dict[] {
  return asList(status.selectorStatus).map((item) => asDict(item)).filter((row) => asText(row.selector));
}

function resolveSelectorStatus(rows: Dict[], selectors: string[]): Dict {
  const normalized = selectors.map((item) => asText(item)).filter(Boolean);
  for (const row of rows) {
    const pattern = asText(row.selector);
    if (normalized.some((selector) => matchesSelector(pattern, selector))) return row;
  }
  return {};
}

function matchesSelector(pattern: string, selector: string): boolean {
  if (!pattern || !selector) return false;
  if (pattern === selector) return true;
  if (pattern.endsWith('.*')) return selector.startsWith(pattern.slice(0, -1));
  return false;
}

function collectGlobalStatus(status: Dict): Dict {
  return asDict(status.globalStatus);
}

function applyUnifiedPagePatchV2(patchRaw: unknown, native?: NativeRelationStage) {
  const patch = asDict(patchRaw);
  const layoutPatch = asDict(patch.layoutPatch);
  const runtimePatch = asDict(patch.runtimePatch);
  const dataPatch = asDict(patch.dataPatch);
  const { line_patches: lineReceipts, ...relationSnapshots } = asDict(dataPatch.relationRows);
  const receipts = readRelationRowReceipts(lineReceipts);
  const mainData = native?.values ?? asDict(dataPatch.mainData);
  if (Object.keys(mainData).length && records.value.length) {
    records.value = records.value.map((record, index) => (index === 0 ? { ...record, ...mainData } : record));
  }
  const tableRowsPatch = asDict(dataPatch.tableRows);
  const treeDataPatch = asDict(dataPatch.treeData);
  const ganttDataPatch = asDict(dataPatch.ganttData);
  const dictDataPatch = asDict(dataPatch.dictData);
  const paginationPatch = asDict(dataPatch.pagination);
  const statusPatch = asDict(patch.statusPatch);
  const globalPatch = asDict(statusPatch.globalStatus);
  const containerPatchRows = asList(statusPatch.containerStatus).map((item) => asDict(item));
  const selectorPatchRows = asList(statusPatch.selectorStatus).map((item) => asDict(item));
  const declaredWidgetRows = asList(statusPatch.widgetStatus);
  const nextWidgets = declaredWidgetRows.length && Object.prototype.hasOwnProperty.call(layoutPatch, 'containerTree')
    ? collectWidgets({ ...layoutContract.value, ...layoutPatch }, statusContract.value)
    : null;
  const widgetPatchRows = declaredWidgetRows.length
    ? readOnchangeWidgetStatus(declaredWidgetRows, new Set((nextWidgets ?? widgets.value).map(field => field.widgetId)))
    : [];
  const buttonPatchRows = asList(statusPatch.buttonStatus).map((item) => asDict(item));
  const hasDataContractPatch = Boolean(
    native?.fields.size || Object.keys(mainData).length
    || Object.keys(tableRowsPatch).length
    || receipts.length || Object.keys(relationSnapshots).length
    || Object.keys(treeDataPatch).length
    || Object.keys(ganttDataPatch).length
    || Object.keys(dictDataPatch).length
    || Object.keys(paginationPatch).length
  );
  const hasLayoutPatch = Object.keys(layoutPatch).length > 0;
  const hasRuntimePatch = Object.keys(runtimePatch).length > 0;
  const hasStatusPatch = Boolean(Object.keys(globalPatch).length || containerPatchRows.length
    || selectorPatchRows.length || widgetPatchRows.length || buttonPatchRows.length);
  if (!hasLayoutPatch && !hasRuntimePatch && !hasDataContractPatch && !hasStatusPatch) return;
  const current = asDict(contract.value);
  const currentLayout = asDict(current.layoutContract);
  const currentData = asDict(current.dataContract);
  const currentRuntime = asDict(current.runtimeContract);
  const currentStatus = asDict(current.statusContract);
  const nextLayout = hasLayoutPatch ? { ...currentLayout, ...layoutPatch } : currentLayout;
  let nextData = currentData;
  if (hasDataContractPatch) {
    const replaceRows = isReplaceDataPatch(patch, dataPatch);
    const cleanSnapshots = Object.fromEntries(Object.entries(relationSnapshots)
      .filter(([key]) => !native?.keys.has(key) && !isRelationDraftDirty(key)));
    const relationRows = mergeRowsByDataKey(native?.rows ?? asDict(currentData.relationRows), cleanSnapshots, replaceRows);
    if (native) {
      originalRelationRows.value = native.original;
      relationMembership.value = native.membership;
    }
    if (Object.keys(cleanSnapshots).length) {
      originalRelationRows.value = { ...originalRelationRows.value,
        ...Object.fromEntries(Object.keys(cleanSnapshots).map(key => [key, relationRows[key]])) };
    }
    const sidecar = native ? receipts.flatMap(line => {
      if (!native.fields.has(line.field)) return [line];
      // Native commands own membership; the parallel carrier may only add values.
      return line.row_state === 'remove' ? [] : [{ ...line, row_state: 'keep' as const }];
    }) : receipts;
    const patchedRelationRows = applyRelationRowReceipts(relationRows, sidecar, relationBlocks.value, rememberRelationRemoval);
    nextData = {
      ...currentData,
      mainData: { ...asDict(currentData.mainData), ...mainData },
      tableRows: mergeRowsByDataKey(asDict(currentData.tableRows), tableRowsPatch, replaceRows),
      relationRows: patchedRelationRows,
      treeData: mergeRowsByDataKey(asDict(currentData.treeData), treeDataPatch, replaceRows),
      ganttData: { ...asDict(currentData.ganttData), ...ganttDataPatch },
      dictData: { ...asDict(currentData.dictData), ...dictDataPatch },
      pagination: { ...asDict(currentData.pagination), ...paginationPatch },
    };
  }
  const nextStatus = hasStatusPatch ? {
    ...currentStatus,
    globalStatus: Object.keys(globalPatch).length
      ? { ...asDict(currentStatus.globalStatus), ...globalPatch }
      : asDict(currentStatus.globalStatus),
    containerStatus: mergeStatusRows(asList(currentStatus.containerStatus), containerPatchRows, 'containerId'),
    selectorStatus: mergeStatusRows(asList(currentStatus.selectorStatus), selectorPatchRows, 'selector'),
    widgetStatus: mergeStatusRows(asList(currentStatus.widgetStatus), widgetPatchRows, 'widgetId'),
    buttonStatus: mergeStatusRows(asList(currentStatus.buttonStatus), buttonPatchRows, 'btnId'),
  } : currentStatus;
  const nextRuntime = hasRuntimePatch ? { ...currentRuntime, ...runtimePatch } : currentRuntime;
  contract.value = {
    ...current,
    layoutContract: nextLayout,
    dataContract: nextData,
    runtimeContract: nextRuntime,
    statusContract: nextStatus,
  };
  syncRecordsFromDataPatch(nextData, tableRowsPatch, treeDataPatch);
}

function isReplaceDataPatch(patch: Dict, dataPatch: Dict): boolean {
  const operation = asText(dataPatch.patchOperation || dataPatch.operation || patch.patchOperation || patch.operation).toLowerCase();
  return patch.updateType === 'full' || operation === 'replace';
}

function mergeRowsByDataKey(baseRowsByKey: Dict, patchRowsByKey: Dict, replaceRows: boolean): Dict {
  if (!Object.keys(patchRowsByKey).length) return baseRowsByKey;
  const out = { ...baseRowsByKey };
  Object.entries(patchRowsByKey).forEach(([key, patchValue]) => {
    const patchRows = extractPatchRows(patchValue);
    if (!patchRows) {
      out[key] = patchValue;
      return;
    }
    const rowOperation = asText(asDict(patchValue).operation || asDict(patchValue).patchOperation).toLowerCase();
    out[key] = replaceRows || rowOperation === 'replace'
      ? patchRows
      : mergeRowsById(asList(baseRowsByKey[key]).map((item) => asDict(item)), patchRows);
  });
  return out;
}

function extractPatchRows(value: unknown): Dict[] | null {
  if (Array.isArray(value)) {
    return value.map((item) => asDict(item)).filter((item) => Object.keys(item).length);
  }
  const row = asDict(value);
  const rows = row.rows || row.records || row.items;
  if (!Array.isArray(rows)) return null;
  return rows.map((item) => asDict(item)).filter((item) => Object.keys(item).length);
}

function syncRecordsFromDataPatch(nextData: Dict, tablePatch: Dict, treePatch: Dict) {
  const key = activeRecordDataKey.value;
  if (!key || !isListSurface.value) return;
  if (Object.prototype.hasOwnProperty.call(tablePatch, key)) {
    records.value = asList(asDict(nextData.tableRows)[key]).map(asDict);
  } else if (Object.prototype.hasOwnProperty.call(treePatch, key)) {
    records.value = asList(asDict(nextData.treeData)[key]).map(asDict);
  }
}

function mergeStatusRows(baseRows: unknown[], patchRows: Dict[], keyName: string): unknown[] {
  if (!patchRows.length) return baseRows;
  const byKey = new Map<string, Dict>();
  baseRows.map((item) => asDict(item)).forEach((row) => {
    const key = asText(row[keyName]);
    if (key) byKey.set(key, row);
  });
  patchRows.forEach((row) => {
    const key = asText(row[keyName]);
    if (!key) return;
    byKey.set(key, { ...(byKey.get(key) || {}), ...row });
  });
  return Array.from(byKey.values());
}

function collectButtonStatus(status: Dict): Record<string, Dict> {
  return asList(status.buttonStatus).reduce<Record<string, Dict>>((acc, item) => {
    const row = asDict(item);
    const btnId = asText(row.btnId || row.buttonId || row.actionId);
    if (btnId) acc[btnId] = row;
    return acc;
  }, {});
}

function collectActions(action: Dict, status: Dict): ContractAction[] {
  const buttonStatus = collectButtonStatus(status);
  const dependencyGraph = asDict(action.dependencyGraph);
  return asList(action.actionRuleList)
    .map((item) => {
      const row = asDict(item);
      const actionId = asText(row.actionId);
      const actionKey = asText(row.actionKey, actionId.replace(/^action\./, ''));
      const sourceWidgetId = asText(row.sourceWidgetId || row.source_widget_id);
      const targetIds = asTextList(row.targetIds || row.target_ids || row.targets);
      const dependencyTargets = collectActionDependencyTargets(dependencyGraph, actionId, actionKey, sourceWidgetId, targetIds);
      const matches = Object.entries(buttonStatus).filter(([key, state]) =>
        [actionId, actionKey, `btn.${actionId}`, `btn.${actionKey}`].includes(key)
        || Boolean(row.backendIdentity && state.backendIdentity === row.backendIdentity));
      const state = matches.length === 1 ? matches[0][1] : {};
      const intent = asText(row.intent, 'ui.contract');
      const target = asDict(row.target);
      const rowNavigation = isMobileRowNavigation(sourceWidgetId, intent, target);
      const semantics = asDict(row.actionSemantics);
      const saveAction = actionKey === 'form.save' || semantics.executor === 'record.save';
      const operation = saveAction ? persistenceOperation({ intent, target, semantics }, modelName.value) : null;
      const saveScopeMatches = operation !== null && authorizedPersistenceBaseline.value?.operation === operation;
      const denial = commandDenialMessage(row, state);
      return {
        actionId,
        backendIdentity: asText(row.backendIdentity),
        sourceChannel: asText(row.sourceChannel),
        executionScope: asText(row.executionScope),
        actionKey,
        label: asText(row.label, actionId),
        intent,
        triggerType: asText(row.triggerType || row.trigger_type, 'click'),
        sourceWidgetId,
        dispatchMode: asText(row.dispatchMode || row.dispatch_mode, 'server'),
        submitPolicy: asDict(row.submitPolicy || row.submit_policy),
        tracePolicy: asDict(row.tracePolicy || row.trace_policy),
        refreshMode: normalizeRefreshMode(row.refreshMode),
        targetScope: normalizeActionTargetScope(row.targetScope || row.target_scope || asDict(row.target).targetScope || asDict(row.target).target_scope),
        targetIds,
        dependencyTargets,
        target,
        semantics,
        button: asDict(row.button),
        safety: asDict(row.actionSafety),
        presentation: asDict(row.presentation),
        requiredParams: [...new Set([
          ...asTextList(row.required_params),
          ...(row.requires_reason === true || asDict(row.presentation).requires_reason === true ? ['reason'] : []),
        ])],
        denialMessage: denial || (saveAction && !saveScopeMatches
          ? (operation ? asText(asDict(globalStatus.value.recordDeniedReasons)[operation]) : '') || '当前表单暂不可保存'
          : ''),
        visible: state.visible !== false && row.visible !== false
          && (!rowNavigation || !matches.some(([, candidate]) => candidate.visible === false)),
        disabled: state.disabled === true || row.allowed === false || row.enabled === false || row.disabled === true
          || row.authorizationAllowed === false || row.businessAvailable === false
          || (saveAction && (!saveScopeMatches || row.entitlementEvaluated !== true || row.allowed !== true || row.enabled !== true || row.disabled !== false))
          || (row.intent === 'execute_button' && (row.entitlementEvaluated !== true || row.allowed !== true || row.enabled !== true
            || row.disabled !== false || state.visible !== true || state.disabled !== false))
          || (rowNavigation && matches.some(([, candidate]) => candidate.disabled === true))
          || (row.intent !== 'execute_button' && isPageReadonly.value && !rowNavigation) || !isPageReadable.value,
      };
    })
    .filter((item) => item.actionId && item.visible);
}

function collectActionDependencyTargets(graph: Dict, actionId: string, actionKey: string, sourceWidgetId: string, targetIds: string[]): string[] {
  const out = new Set(targetIds);
  for (const key of [actionId, actionKey, sourceWidgetId]) {
    for (const target of asTextList(graph[key])) {
      out.add(target);
    }
  }
  return Array.from(out);
}

function collectRelationBlocks(sourceWidgets: ContractWidget[], currentDataContract: Dict): RelationBlock[] {
  if (isListSurface.value) return [];
  const pageCanEdit = Boolean(formWriteBaseline.value);
  const relationRows = asDict(currentDataContract.relationRows);
  const pagination = asDict(currentDataContract.pagination);
  const dataMeta = asDict(currentDataContract.dataMeta);
  return sourceWidgets
    .filter((widget) => isPageReadable.value && widget.visible && widget.widgetAuth !== 'none' && widget.fieldCode && isRelationWidget(widget)
      && (!isMemberWidget(widget) || !relationRowIds(records.value[0]?.[widget.fieldCode])))
    .map((widget) => {
      const dataKey = asText(widget.dataKey, widget.fieldCode);
      const rows = relationRowsAt(relationRows[dataKey]);
      const meta = asDict(dataMeta[dataKey] || dataMeta[widget.fieldCode] || dataMeta[widget.widgetId]);
      const subviewFields = asDict(widget.subview.fields);
      const summaryFields = resolveRelationSummaryFields(widget, dataKey, dataMeta);
      const page = asDict(pagination[dataKey] || pagination[widget.fieldCode] || pagination[widget.widgetId]);
      const totalRaw = Number(page.total);
      const total = Number.isFinite(totalRaw) ? totalRaw : rows.length;
      const source = resolveRelationPage(currentDataContract, [dataKey, widget.fieldCode, widget.widgetId]);
      const writeColumns = relationWriteColumns(widget.subview);
      const declared = [...new Set([...widget.editFields, ...collectRelationEditFields(meta)])];
      const childFields = relationChildFieldNames(widget.subview, widget.relationInverse);
      const editFields = relationTextEditColumns(writeColumns, declared)
        .map(column => column.name).filter(name => childFields.includes(name));
      const entryModel = asText(widget.relationEntry.model);
      const readModel = widget.relationEntry.can_read === true && widget.relationModel
        && (!entryModel || entryModel === widget.relationModel) ? widget.relationModel : '';
      const pageSize = typeof widget.relationEntry.page_size === 'number' ? widget.relationEntry.page_size : 0;
      const canWrite = pageCanEdit && widgetAllowsFormEdit(widget)
        && widget.fieldType === 'one2many' && Boolean(readModel);
      const editPolicy = resolveRelationEditPolicy(
        canWrite ? widget.subview : null, editFields,
      );
      const patchFields = [...new Set([
        ...summaryFields, ...editFields, ...Object.keys(asDict(widget.subview.fields)),
      ])];
      const childProjection = { field: widget.fieldCode, model: readModel,
        fields: childFields, fieldContext: widget.relationContext, contextSource: widget.relationContextSource,
        nativeOccurrence: widget.nativeOccurrence };
      const readBinding = { fieldCode: widget.fieldCode, dataKey, fieldType: widget.fieldType, readModel, pageSize };
      const memberIds = relationRowIds(persistenceBaseline.value?.row[widget.fieldCode]);
      return {
        widgetId: widget.widgetId,
        ...readBinding,
        childProjection,
        writeColumns,
        label: widget.label,
        rowCount: rows.length,
        total,
        moreCount: Math.max(0, (memberIds?.length ?? total) - rows.length),
        canLoadMore: (Boolean(source) || relationIdsForNextPage(readBinding).length > 0) && !isRelationDraftDirty(dataKey),
        editFields,
        editPolicy,
        canWrite,
        patchFields,
        rows: rows.map((row, index) => {
          const identity = relationRowIdentity(row);
          const virtual = !identity.id && Boolean(identity.key);
          return {
            key: identity.key || (identity.id ? String(identity.id) : `${widget.widgetId}.${index}`),
            canEdit: virtual ? editPolicy.create : Boolean(identity.id) && editPolicy.edit,
            canRemove: virtual ? editPolicy.create : Boolean(identity.id) && editPolicy.remove,
            summary: formatRelationRow(row, summaryFields, subviewFields),
            raw: row,
          };
        }),
      };
    })
    .filter((block) => block.rowCount > 0 || block.editFields.length > 0 || !isPageReadonly.value);
}

function isRelationWidget(widget: ContractWidget): boolean {
  if (widget.attachment || isReadonlyStructuredType(widget.fieldType)) return false;
  const type = widget.widgetType.toLowerCase();
  const component = widget.componentKey.toLowerCase();
  return widget.fieldType === 'one2many' || widget.fieldType === 'many2many'
    || type === 'table' || type === 'relation' || component.includes('table') || component.includes('relation');
}

function collectSummaryFields(config: Dict): string[] {
  return [
    ...fieldNamesFromList(config.summaryFields || config.summary_fields),
    ...fieldNamesFromList(config.displayFields || config.display_fields),
    ...fieldNamesFromList(config.columns),
  ].filter((field, index, all) => field && all.indexOf(field) === index);
}

function collectRelationEditFields(config: Dict): string[] {
  return [
    ...fieldNamesFromList(config.editFields || config.edit_fields),
    ...fieldNamesFromList(config.formFields || config.form_fields),
    ...fieldNamesFromList(config.inlineFields || config.inline_fields),
  ].filter((field, index, all) => isRelationValueField(field) && all.indexOf(field) === index);
}

function resolveRelationSummaryFields(widget: ContractWidget, dataKey: string, dataMeta: Dict): string[] {
  const meta = asDict(dataMeta[dataKey] || dataMeta[widget.fieldCode] || dataMeta[widget.widgetId]);
  return [
    ...widget.summaryFields,
    ...fieldNamesFromList(meta.summaryFields || meta.summary_fields),
    ...fieldNamesFromList(meta.displayFields || meta.display_fields),
    ...fieldNamesFromList(meta.columns || meta.fields),
  ].filter((field, index, all) => field && all.indexOf(field) === index);
}

function fieldNamesFromList(value: unknown): string[] {
  return asList(value)
    .map((item) => {
      if (typeof item === 'string') return asText(item);
      const row = asDict(item);
      return asText(row.fieldCode || row.field || row.name || row.key);
    })
    .filter(Boolean);
}

function formatRelationRow(row: Dict, summaryFields: string[], subviewFields: Dict): string {
  const preferred = asText(row.display_name || row.name || row.label);
  if (preferred) return preferred;
  const entries = summaryFields.length
    ? summaryFields.map((field) => [field, row[field]] as [string, unknown]).filter(([, value]) => value !== undefined)
    : Object.entries(row).filter(([key]) => key !== 'id' && !key.startsWith('__')).slice(0, 3);
  const parts = entries.flatMap(([key, value]) => {
    const field = asDict(subviewFields[key]);
    const type = asText(field.fieldType || field.ttype || field.type);
    if (field.technical === true || type === 'properties_definition'
      || (!summaryFields.length && isReadonlyStructuredType(type))) return [];
    if (isAttachmentField(type, field.relation)) {
      return summaryFields.length ? [`${key}: ${attachmentFieldText(type, key, field.filename, row)}`] : [];
    }
    const text = isReadonlyStructuredType(type)
      ? structuredFieldText(type, key, asText(field.referenceModelField || field.model_field), row)
      : formatValue(value);
    return [`${key}: ${text}`];
  });
  return parts.join(' · ') || asText(row.id, '-');
}

function captureRelationDraft(block: RelationBlock, operation: keyof RelationBlock['editPolicy'], row?: RelationDisplayRow) {
  const generation = contractGeneration;
  const recordId = currentRecordId();
  const runtime = resolveRuntimeEndpoint();
  const parent = records.value[0];
  const baseline = formWriteBaseline.value;
  const relationFrame = dataContract.value.relationRows;
  const projectionIdentity = JSON.stringify(block.childProjection);
  const identity = row && relationRowIdentity(row.raw);
  const requiredPolicy = identity?.key && !identity.id ? 'create' : operation;
  return () => {
    const current = resolveRuntimeEndpoint();
    if (!pageActive || loading.value || runningActionId.value || generation !== contractGeneration || recordId !== currentRecordId()
      || !runtime || baseline?.endpoint !== runtime.endpoint || baseline.credential !== runtime.token
      || current?.endpoint !== runtime.endpoint || current.token !== runtime.token
      || records.value[0] !== parent || formWriteBaseline.value !== baseline
      || dataContract.value.relationRows !== relationFrame) return false;
    const live = relationBlocks.value.find(item => item.widgetId === block.widgetId
      && item.fieldCode === block.fieldCode && item.dataKey === block.dataKey);
    if (!live?.editPolicy[requiredPolicy] || live.editFields.join('\0') !== block.editFields.join('\0')
      || JSON.stringify(live.childProjection) !== projectionIdentity) return false;
    return !row || Boolean(identity && liveRelationDraftRow(block.dataKey, identity) === row.raw);
  };
}

function liveRelationDraftRow(dataKey: string, identity: RelationRowIdentity) {
  return uniqueRelationRow(relationRowsAt(currentRelationRows()[dataKey]), identity);
}

function replaceRelationDraftRows(dataKey: string, rows: Dict[]) {
  const current = contract.value;
  if (!current) return;
  const data = asDict(current.dataContract);
  contract.value = { ...current, dataContract: { ...data, relationRows: { ...currentRelationRows(), [dataKey]: rows } } };
}

function isRelationDraftDirty(dataKey: string) {
  return Boolean(relationMembership.value.get(dataKey)?.size)
    || !equalRecordValue(originalRelationRows.value[dataKey] ?? [], currentRelationRows()[dataKey] ?? []);
}

function hasRelationDraftChanges() {
  return [...new Set([...Object.keys(originalRelationRows.value), ...Object.keys(currentRelationRows()), ...relationMembership.value.keys()])]
    .some(isRelationDraftDirty);
}

function rememberRelationRemoval(dataKey: string, row: Dict) {
  const { id } = relationRowIdentity(row);
  if (!id) return;
  const changes = new Map(relationMembership.value.get(dataKey));
  if (changes.get(id) === 4) {
    changes.delete(id);
    originalRelationRows.value = { ...originalRelationRows.value,
      [dataKey]: relationRowsAt(originalRelationRows.value[dataKey]).filter(item => relationRowIdentity(item).id !== id) };
  } else {
    // The native child view exposes can_unlink from its delete capability.
    changes.set(id, 2);
  }
  relationMembership.value = new Map(relationMembership.value).set(dataKey, changes);
}

async function removeRelationRow(block: RelationBlock, row: RelationDisplayRow) {
  const ownsDraft = captureRelationDraft(block, 'remove', row);
  if (!ownsDraft() || !await confirmRelationRowRemove(block) || !ownsDraft()) return;
  rememberRelationRemoval(block.dataKey, row.raw);
  replaceRelationDraftRows(block.dataKey, relationRowsAt(currentRelationRows()[block.dataKey]).filter(item => item !== row.raw));
  pushWarningMessages([`已从${block.label}草稿移除该行`]);
}

function openCreateRelationRow(block: RelationBlock) {
  openRelationEditor(block, null);
}

function editRelationRow(block: RelationBlock, row: RelationDisplayRow) {
  const id = relationRowIdentity(row.raw).id;
  if (id && !relationRowIds(persistenceBaseline.value?.row[block.fieldCode])?.includes(id)) {
    pushWarningMessages(['请先保存新增关联，再编辑该明细。']);
    return;
  }
  openRelationEditor(block, row);
}

function openRelationEditor(block: RelationBlock, row: RelationDisplayRow | null) {
  const mode = row ? 'edit' : 'create';
  const ownsDraft = captureRelationDraft(block, mode, row ?? undefined);
  if (!ownsDraft()) return;
  clearRelationEditor();
  const values = projectedRelationValues(row?.raw, block.childProjection.fields);
  relationEditor.value = {
    ...emptyRelationEditor(), session: ++relationEditorSequence, visible: true, mode, block, row, values, ownsDraft,
    initialized: Boolean(row), phase: row ? 'ready' : 'initializing', modifiers: asDict(row?.raw.__child_modifiers),
  };
  if (!row) void runRelationChildInteraction();
}

function emptyRelationEditor(): RelationEditorState {
  return {
    session: 0,
    visible: false,
    mode: 'create',
    block: null,
    row: null,
    ownsDraft: null,
    values: {},
    initialized: false,
    phase: 'ready',
    changed: [],
    modifiers: {},
    warnings: [],
    error: '',
  };
}

function clearChildActionTimer() {
  if (childActionTimer) clearTimeout(childActionTimer);
  childActionTimer = null;
}

function clearRelationEditor() {
  clearChildActionTimer();
  childRequestOwner.invalidate();
  relationEditor.value = emptyRelationEditor();
}

function closeRelationEditor() {
  clearRelationEditor();
  queuePendingFieldActions(0);
}

function relationEditorColumnType(field: string) {
  return relationEditor.value.block?.writeColumns.find(column => column.name === field)?.type ?? '';
}

function relationEditorInputText(field: string) {
  const value = relationEditor.value.values[field];
  const type = relationEditorColumnType(field);
  if (isNumericFieldType(type)) return numericInputText(value);
  return type === 'char' || type === 'text' ? plainTextInput(value) : formatEditableValue(value);
}

function handleRelationEditorInput(field: string, event: unknown) {
  const editor = relationEditor.value;
  if (!editor.initialized || !editor.ownsDraft?.() || !relationEditorFields.value.includes(field)
    || !childModifierAllows(editor.modifiers, field, 'readonly')) return;
  const detail = asDict(asDict(event).detail);
  if (detail.value === undefined || equalRecordValue(editor.values[field], detail.value)) return;
  // Supersede the in-flight receipt immediately, before the debounce expires.
  childRequestOwner.invalidate();
  clearChildActionTimer();
  relationEditor.value = {
    ...editor, values: { ...editor.values, [field]: detail.value },
    changed: [...new Set([...editor.changed, field])], phase: 'changing', error: '',
  };
  childActionTimer = setTimeout(() => {
    childActionTimer = null;
    void runRelationChildInteraction();
  }, DEFAULT_ONCHANGE_DEBOUNCE_MS);
}

function retryRelationEditor() {
  if (relationEditor.value.phase === 'error') void runRelationChildInteraction();
}

async function runRelationChildInteraction() {
  const editor = relationEditor.value;
  const { block, session, row } = editor;
  if (!editor.visible || !block) return;
  const latest = childRequestOwner.begin(() => relationEditor.value.session === session);
  const ownsRequest = () => latest() && Boolean(editor.ownsDraft?.());
  relationEditor.value = { ...editor, phase: editor.initialized ? 'changing' : 'initializing', error: '' };
  try {
    const runtime = resolveRuntimeEndpoint();
    const baseline = persistenceBaseline.value;
    const current = records.value[0];
    if (!runtime || !baseline || !current || !ownsRequest()) {
      throw new Error('当前表单已变化，请重新打开明细。');
    }
    const parent = buildChildOnchangeParent(baseline, current);
    const scope = { ...baseline.scope, ...contractTraceParams(contract.value) };
    const send = (payload: Dict) => requestIntent(runtime.endpoint, runtime.token, payload);
    const projection = block.childProjection;
    const id = row ? relationRowIdentity(row.raw).id : 0;
    if (id && !relationRowIds(baseline.row[block.fieldCode])?.includes(id)) {
      throw new Error('请先保存新增关联，再编辑该明细。');
    }
    const values = { ...editor.values };
    for (const field of editor.changed) {
      const column = block.writeColumns.find(item => item.name === field);
      if (!column) throw new Error('明细字段缺少类型声明。');
      values[field] = normalizeLineValue(values[field], column);
    }
    const result = editor.initialized
      ? await changeRelationChild(send, projection, parent, scope, { id, values, changed: editor.changed }, ownsRequest)
      : await initializeRelationChild(send, projection, parent, scope, ownsRequest);
    if (!latest()) return;
    if (!result || !ownsRequest()) throw new Error('当前表单已变化，请重新打开明细。');
    const settled = { ...values, ...result.patch };
    for (const field of editor.changed) {
      const type = relationEditorColumnType(field);
      if (settled[field] === values[field] && ((isNumericFieldType(type) && typeof settled[field] === 'number')
        || ((type === 'char' || type === 'text') && typeof editor.values[field] === 'string'))) {
        settled[field] = editor.values[field];
      }
    }
    relationEditor.value = {
      ...editor, initialized: true, phase: 'ready', changed: [], error: '',
      values: settled, modifiers: mergeChildModifiers(editor.modifiers, result.modifiers),
      warnings: result.warnings,
    };
  } catch (err) {
    if (latest()) relationEditor.value = { ...editor, phase: 'error', error: normalizeError(err, '明细联动失败') };
  }
}

function saveRelationEditor() {
  const { block, row, values, ownsDraft, phase, modifiers } = relationEditor.value;
  if (phase !== 'ready') return;
  if (!block || !ownsDraft?.()) {
    pushWarningMessages(['明细已变化，请重新打开后编辑']);
    return;
  }
  const rows = relationRowsAt(currentRelationRows()[block.dataKey]);
  const fields = projectedRelationValues(values, block.childProjection.fields);
  if (Object.keys(modifiers).length) fields.__child_modifiers = modifiers;
  replaceRelationDraftRows(block.dataKey, row
    ? rows.map(item => item === row.raw ? { ...item, ...fields } : item)
    : [...rows, { row_key: `mobile-new-${Date.now()}-${++draftRowSequence}`, ...fields }]);
  closeRelationEditor();
  const parentField = widgets.value.find(item => item.widgetId === block.widgetId && item.fieldCode === block.fieldCode);
  if (parentField) scheduleFieldAction(parentField, 'change');
}

function confirmRelationRowRemove(block: RelationBlock): Promise<boolean> {
  return new Promise((resolve) => {
    uni.showModal({
      title: '确认移除',
      content: `移除 ${block.label} 中的该行？`,
      confirmColor: '#d14343',
      success: (result) => resolve(Boolean(result.confirm)),
      fail: () => resolve(false),
    });
  });
}

function contractRouteParams(query: Dict): Dict {
  const params: Dict = {};
  const recordId = Number(asText(query.record_id || query.recordId || query.res_id || query.resId));
  if (Number.isFinite(recordId) && recordId > 0) params.record_id = recordId;
  const profile = asText(query.render_profile || query.renderProfile);
  if (['create', 'edit', 'readonly'].includes(profile)) params.render_profile = profile;
  const domainRaw = asText(query.domain_raw || query.domainRaw);
  if (domainRaw) params.domain_raw = domainRaw;
  const contextRaw = asText(query.context_raw || query.contextRaw);
  if (contextRaw) params.context_raw = contextRaw;
  return params;
}

function contractTraceParams(sourceContract: Dict | null): Dict {
  const meta = asDict(sourceContract?.meta);
  const traceId = asText(meta.traceId || meta.trace_id);
  const requestId = asText(meta.requestId || meta.request_id);
  const out: Dict = {};
  if (traceId) out.trace_id = traceId;
  if (requestId) out.request_id = requestId;
  if (meta.etag) out.contract_etag = meta.etag;
  if (meta.snapshotId || meta.snapshot_id) out.snapshot_id = meta.snapshotId || meta.snapshot_id;
  return out;
}

function contractTraceContext(sourceContract: Dict | null): Dict {
  const params = contractTraceParams(sourceContract);
  const out: Dict = {};
  if (params.trace_id) out.trace_id = params.trace_id;
  if (params.request_id) out.request_id = params.request_id;
  return out;
}

function isMemberWidget(field: ContractWidget) {
  return !field.attachment && field.fieldType === 'many2many' && field.nativeWidget === 'many2many_tags';
}

function memberCount(value: unknown) {
  return relationRowIds(value)?.length ?? 0;
}

function isRelationPickerField(field: ContractWidget) {
  return !field.attachment && (field.fieldType === 'many2one' || isMemberWidget(field));
}

function relationSelectionIds(field: ContractWidget, value: unknown) {
  if (isMemberWidget(field)) return relationRowIds(value);
  const id = readMany2oneIdentity(value);
  return id === null ? null : id === false ? [] : [id];
}

function canUseRelationPicker(field: ContractWidget) {
  return editableRelationPickerFields.value.get(field.widgetId) === field
    && relationSelectionIds(field, records.value[0]?.[field.fieldCode]) !== null;
}

function normalizeFormDefaults(row: Dict, fields: readonly string[], readableFields: readonly string[]) {
  const result = { ...row };
  for (const field of widgets.value.filter(field => isRelationPickerField(field) || field.fieldType === 'selection' || isNumericFieldType(field.fieldType) || isTemporalFieldType(field.fieldType) || isPlainScalarType(field.nativeFieldType))) {
    const name = field.fieldCode;
    if (!fields.includes(name)) continue;
    if (!Object.prototype.hasOwnProperty.call(row, name)) {
      if (readableFields.includes(name)) {
        result[name] = isMemberWidget(field) ? [] : field.fieldType === 'many2one' || field.fieldType === 'selection' ? false : null;
      }
      continue;
    }
    if (!isMemberWidget(field)) continue;
    try {
      result[name] = applyMemberValue(row[name], []);
    } catch {
      // Preserve a default that is outside the association-only editor protocol.
      // A missing numeric membership baseline keeps this field out of the editor.
    }
  }
  return result;
}

function normalizeRelationOnchange(values: Dict): Dict {
  const normalized = { ...values };
  for (const field of widgets.value.filter(isRelationPickerField)) {
    const name = field.fieldCode;
    if (!Object.prototype.hasOwnProperty.call(values, name)) continue;
    if (field.fieldType === 'many2one') {
      if (readMany2oneIdentity(values[name]) === null) throw new Error('关系联动缺少有效的记录身份，已保留草稿。');
      continue;
    }
    const previous = relationRowIds(records.value[0]?.[name]);
    if (!previous) throw new Error('成员联动缺少完整的记录身份，已保留草稿。');
    normalized[name] = applyMemberValue(values[name], previous);
  }
  return normalized;
}

function hasRelationPickerDraftChanges() {
  const baseline = persistenceBaseline.value;
  const current = records.value[0];
  return Boolean(baseline && current && widgets.value.some(field => isRelationPickerField(field)
    && !equalRecordValue(relationSelectionIds(field, baseline.row[field.fieldCode]), relationSelectionIds(field, current[field.fieldCode]))));
}

function relationDomainDependency(record: Dict, name: string): unknown {
  if (name === 'id') return currentRecordId() || false;
  const value = record[name];
  const dependency = widgets.value.find(widget => widget.fieldCode === name);
  if (dependency?.fieldType === 'many2one') return readMany2oneIdentity(value) ?? undefined;
  if (dependency && isNumericFieldType(dependency.fieldType)) {
    const policy = numericPolicy(dependency);
    return policy ? numericOnchangeValue(value, persistenceBaseline.value?.row[name], policy) : undefined;
  }
  if (dependency && ['one2many', 'many2many'].includes(dependency.fieldType)) {
    if (dependency.fieldType === 'one2many' && relationBlocks.value.some(block => block.fieldCode === name && isRelationDraftDirty(block.dataKey))) {
      // The declared domain may depend on a child draft whose persisted membership has changed.
      return undefined;
    }
    return relationRowIds(value) ?? undefined;
  }
  return value;
}

async function openRelationPicker(requestedField: ContractWidget) {
  if (openingRelationPicker.value || !canUseRelationPicker(requestedField) || relationPicker.value
    || relationEditor.value.visible || runningActionId.value || relationLoadingKey.value) return;
  const generation = contractGeneration;
  if (pendingFieldActions.size) {
    openingRelationPicker.value = true;
    clearScheduledFieldAction();
    try {
      if (activeFieldFlush) await activeFieldFlush;
      if (generation === contractGeneration && pendingFieldActions.size) await flushPendingFieldActions(generation);
    } finally {
      if (generation === contractGeneration) openingRelationPicker.value = false;
    }
    if (pendingFieldActions.size || generation !== contractGeneration) return;
  }
  const field = editableRelationPickerFields.value.get(requestedField.widgetId);
  if (!field || field.fieldCode !== requestedField.fieldCode) return;
  const baseline = persistenceBaseline.value;
  const draft = records.value[0];
  const runtime = resolveRuntimeEndpoint();
  const selected = relationSelectionIds(field, draft?.[field.fieldCode]);
  if (!pageActive || !runtime || !baseline || !selected || relationPicker.value || relationEditor.value.visible
    || runningActionId.value || relationLoadingKey.value
    || runtime.endpoint !== baseline.endpoint || runtime.token !== baseline.credential) return;
  const viewId = formOnchangeViewId();
  const parent = { model: baseline.model, id: baseline.id, viewId, locator: asText(field.nativeOccurrence.nativeLocator) || undefined };
  const selection = emptyRelationSearchSelection();
  const ownsDraft = () => {
    const current = resolveRuntimeEndpoint();
    const active = editableRelationPickerFields.value.get(field.widgetId);
    return pageActive && contractGeneration === generation && persistenceBaseline.value === baseline && records.value[0] === draft
      && current?.endpoint === runtime.endpoint && current.token === runtime.token
      && active?.fieldCode === field.fieldCode && active.fieldType === field.fieldType && active.required === field.required
      && active.relationModel === field.relationModel && active.relationEntry === field.relationEntry
      && active.relationSearchEntry === field.relationSearchEntry && (asText(active.nativeOccurrence.nativeLocator) || undefined) === parent.locator
      && viewId === formOnchangeViewId() && active.relationContextSource === field.relationContextSource
      && active.relationDraftPolicy === field.relationDraftPolicy && active.relationQuickCreate === field.relationQuickCreate
      && active.relationContext === field.relationContext && active.descriptorDomain === field.descriptorDomain
      && active.domainExpression === field.domainExpression && active.runtimeDomain === field.runtimeDomain;
  };
  let controls: RelationSearchControls | undefined;
  try {
    controls = relationPickerSearchControls(field.relationSearchEntry, field, parent);
    if (!controls?.request) {
      relationCandidateParams(field, baseline.scope, name => relationDomainDependency(draft, name), '', 0, parent);
    }
  } catch (error) {
    pushWarningMessages([normalizeError(error, '无法读取关系候选。')]);
    return;
  }
  clearScheduledFieldAction();
  ++onchangeGeneration;
  const labels = projectedRelationLabels(field);
  const value = draft[field.fieldCode];
  if (field.fieldType === 'many2one' && Array.isArray(value) && selected.length && typeof value[1] === 'string' && value[1].trim()) {
    labels.set(selected[0], value[1].trim());
  }
  relationPicker.value = {
    multiple: isMemberWidget(field), field, ownsDraft, label: field.label, canSearch: Number.isSafeInteger(field.relationEntry.options_search_limit)
      && Number(field.relationEntry.options_search_limit) > 0,
    selected: new Set(selected), labels, options: [], searchInput: '', search: '', next: null, loading: false, error: '',
    controls, selection, searchPending: false, retryAppend: false, labelStatus: 'idle', stale: false,
  };
  void loadRelationCandidates(false);
}

function projectedRelationLabels(field: ContractWidget) {
  const labels = new Map<number, string>();
  if (!hasRelationCandidateAuthority(field)) return labels;
  const dataKey = field.dataKey || field.fieldCode;
  const displayField = asText(field.relationEntry.display_field);
  const options = relationRowsAt(currentRelationRows()[dataKey])
    .map(row => readRelationOption(row, displayField)).filter(option => option !== null);
  mergeRelationLabels(labels, options);
  return labels;
}

function mergeRelationLabels(labels: Map<number, string>, options: RelationOption[]) {
  for (const option of options) labels.set(option.id, option.label);
}

function pickerCandidateParams(field: ContractWidget, baseline: MobilePersistenceBaseline, keyword: string, offset: number) {
  const draft = records.value[0]!;
  return relationCandidateParams(field, baseline.scope, name => relationDomainDependency(draft, name), keyword, offset,
    { model: baseline.model, id: baseline.id, viewId: formOnchangeViewId(), locator: asText(field.nativeOccurrence.nativeLocator) || undefined });
}

async function loadSelectedRelationLabels() {
  const editor = relationPicker.value;
  const runtime = resolveRuntimeEndpoint();
  const baseline = persistenceBaseline.value;
  if (!editor?.ownsDraft() || !runtime || !baseline || editor.stale || editor.creating || editor.labelStatus === 'loading') return;
  const pending = [...editor.selected].filter(id => !editor.labels.has(id));
  if (!pending.length) return;
  const ownsRead = () => relationPicker.value?.ownsDraft === editor.ownsDraft && editor.ownsDraft() && !relationPicker.value.stale;
  relationPicker.value = { ...editor, labelStatus: 'loading' };
  try {
    const params = pickerCandidateParams(editor.field, baseline, '', 0);
    const trace = contractTraceParams(contract.value);
    const displayField = asText(editor.field.relationEntry.display_field);
    for (let start = 0; start < pending.length; start += params.limit) {
      const live = relationPicker.value;
      if (!ownsRead() || !live) return;
      const missingIds = pending.slice(start, start + params.limit).filter(id => live.selected.has(id) && !live.labels.has(id));
      if (!missingIds.length) continue;
      const query = relationCandidateLabelParams(params, baseline.scope, missingIds);
      const response = await requestIntent(runtime.endpoint, runtime.token, { intent: 'api.data', params: { ...query, ...trace } });
      const current: RelationPickerState | null = relationPicker.value;
      if (!ownsRead() || !current) return;
      const labels: Map<number, string> = new Map(current.labels);
      for (const row of asList(asDict(response.data).records)) {
        const option = readRelationOption(row, displayField);
        if (option && missingIds.includes(option.id) && current.selected.has(option.id)) labels.set(option.id, option.label);
      }
      relationPicker.value = { ...current, labels };
    }
  } catch (err) {
    if (!ownsRead() || !relationPicker.value) return;
    const stale = asDict(err).reason_code === 'RELATION_SEARCH_CHANGED';
    relationPicker.value = { ...relationPicker.value, labelStatus: 'failed',
      ...(stale && { stale, loading: false, error: '关系搜索配置已更新。请关闭选择器并刷新页面。' }) };
  } finally {
    if (relationPicker.value?.ownsDraft === editor.ownsDraft && relationPicker.value.labelStatus === 'loading') {
      relationPicker.value = { ...relationPicker.value, labelStatus: 'attempted' };
    }
  }
}

async function loadRelationCandidates(append: boolean) {
  const editor = relationPicker.value;
  const runtime = resolveRuntimeEndpoint();
  const baseline = persistenceBaseline.value;
  if (!editor?.ownsDraft() || !runtime || !baseline || editor.loading || editor.creating || editor.stale || (append && editor.next === null)) return;
  const offset = append ? (editor.next ?? 0) : 0;
  const ownsRead = pickerRequestOwner.begin(editor.ownsDraft);
  relationPicker.value = { ...editor, loading: true, error: '', retryAppend: append, searchPending: false,
    ...(!append ? { options: [], next: null, search: editor.searchInput.trim(),
      labels: new Map([...editor.labels].filter(([id]) => editor.selected.has(id))) } : {}) };
  const { field, search } = relationPicker.value;
  const displayField = asText(field.relationEntry.display_field);
  const trace = contractTraceParams(contract.value);
  try {
    const formal = relationPickerSearchParams(field, baseline.scope, editor.controls, editor.selection, search, offset);
    const params = formal ?? pickerCandidateParams(field, baseline, search, offset);
    const response = await requestIntent(runtime.endpoint, runtime.token, { intent: 'api.data', params: { ...params, ...trace } });
    if (!ownsRead() || !relationPicker.value || relationPicker.value.stale) return;
    const formalPage = formal && editor.controls
      ? readRelationPickerSearchPage(response.data, displayField, offset, params.limit, Boolean(formal.relation_search.group_by), editor.controls)
      : undefined;
    const page = formalPage
      ? { options: formalPage.result.rows, next: formalPage.next }
      : readRelationCandidatePage(response.data, displayField, offset, params.limit);
    const live = relationPicker.value;
    const labels = new Map(live.labels);
    mergeRelationLabels(labels, page.options);
    for (const group of formalPage?.result.groups ?? []) mergeRelationLabels(labels, group.rows);
    const previousIds = new Set(live.options.map(option => option.id));
    relationPicker.value = {
      ...live, labels, options: [...live.options, ...page.options.filter(option => !previousIds.has(option.id))],
      next: page.next, loading: false, result: formalPage?.result,
    };
    if (!offset && !search && live.labelStatus === 'idle') await loadSelectedRelationLabels();
  } catch (err) {
    if (ownsRead() && relationPicker.value?.loading) {
      const stale = asDict(err).reason_code === 'RELATION_SEARCH_CHANGED';
      relationPicker.value = { ...relationPicker.value, loading: false, stale,
        error: stale ? '关系搜索配置已更新。请关闭选择器并刷新页面。' : normalizeError(err, '无法读取关系候选。') };
    }
  }
}

function updateRelationSearch(event: unknown) {
  const editor = relationPicker.value;
  if (!editor || editor.creating) return;
  const searchInput = asText(asDict(asDict(event).detail).value);
  if (searchInput === editor.searchInput) return;
  invalidateRelationPickerResults(editor, { searchInput, selection: { ...editor.selection, groupOffset: 0, rowOffsets: {} } });
}

function searchRelationCandidates() {
  const editor = relationPicker.value;
  if (editor?.canSearch || editor?.controls?.request) void loadRelationCandidates(false);
}

function invalidateRelationPickerResults(editor: RelationPickerState, patch: Partial<RelationPickerState>) {
  if (editor.stale || !editor.ownsDraft()) return;
  pickerRequestOwner.invalidate();
  relationPicker.value = { ...editor, ...patch, options: [], error: '', createError: '', createMessage: '', next: null, loading: false, searchPending: true,
    result: editor.result && { rows: [], groups: [], facets: editor.result.facets },
    labels: new Map([...editor.labels].filter(([id]) => editor.selected.has(id))) };
}

function updateRelationSearchSelection(selection: RelationSearchSelection) {
  const editor = relationPicker.value;
  if (editor && !editor.creating) invalidateRelationPickerResults(editor, { selection });
}

function changeRelationGroupPage(key: string, offset: number) {
  const editor = relationPicker.value;
  if (!editor || editor.loading) return;
  updateRelationSearchSelection({ ...editor.selection, rowOffsets: { ...editor.selection.rowOffsets, [key]: offset } });
  void loadRelationCandidates(false);
}

function changeRelationGroupWindow(offset: number) {
  const editor = relationPicker.value;
  if (!editor || editor.loading) return;
  updateRelationSearchSelection({ ...editor.selection, groupOffset: offset, rowOffsets: {} });
  void loadRelationCandidates(false);
}

function chooseRelationOption(id: number, groupKey?: string) {
  const editor = relationPicker.value;
  if (!editor?.ownsDraft() || editor.creating || editor.stale || editor.selected.has(id)) return;
  const options = groupKey ? editor.result?.groups.find(group => group.key === groupKey)?.rows : editor.options;
  if (!options?.some(option => option.id === id)) return;
  const selected = editor.multiple ? toggleMemberSelection(editor.selected, options, id) : new Set([id]);
  relationPicker.value = { ...editor, selected };
}

function removeRelationSelection(id: number) {
  const editor = relationPicker.value;
  if (!editor?.ownsDraft() || editor.creating || editor.stale || (!editor.multiple && editor.field.required) || !editor.selected.has(id)) return;
  const selected = toggleMemberSelection(editor.selected, [], id);
  relationPicker.value = { ...editor, selected };
}

function closeRelationPicker() {
  pickerRequestOwner.invalidate();
  relationPicker.value = null;
  queuePendingFieldActions(0);
}

function confirmRelationSelection() {
  const editor = relationPicker.value;
  if (!editor?.ownsDraft() || !canApplyRelationSelection(editor)) return;
  const previous = records.value[0]?.[editor.field.fieldCode];
  if (editor.multiple) {
    const selection = [...editor.selected];
    const unchanged = memberWriteCommands(previous, selection, false).length === 0;
    closeRelationPicker();
    if (!unchanged) stageRelationPickerValue(editor.field, selection);
    return;
  }
  const result = commitMany2oneSelection(previous, editor.selected, editor.labels, editor.field.required);
  if (!result) return;
  closeRelationPicker();
  if (result.changed) {
    stageRelationPickerValue(editor.field, result.value);
    return;
  }
  const id = readMany2oneIdentity(previous);
  const label = id ? editor.labels.get(id) : undefined;
  if (id && label && (!Array.isArray(previous) || !asText(previous[1]))) updateDraftField(editor.field, [id, label]);
}

function relationPickerQuickCreateBinding(editor: RelationPickerState) {
  const baseline = formWriteBaseline.value;
  const record = records.value[0];
  if (!baseline || !record || !editor.ownsDraft() || editor.stale) return null;
  return bindRelationPickerQuickCreate(editor.field, baseline,
    name => !equalRecordValue(relationDomainDependency(record, name), relationDomainDependency(baseline.row, name))
      || relationBlocks.value.some(block => block.fieldCode === name && isRelationDraftDirty(block.dataKey)));
}

const relationPickerQuickCreate = computed(() => relationPicker.value && relationPickerQuickCreateBinding(relationPicker.value));

async function quickCreateRelationPickerOption() {
  const editor = relationPicker.value;
  const baseline = formWriteBaseline.value;
  const runtime = resolveRuntimeEndpoint();
  if (!editor || !baseline || !runtime || editor.loading || editor.creating) return;
  const declaration = relationPickerQuickCreateBinding(editor);
  if (!declaration || !editor.searchInput.trim()) return;
  const keyword = editor.searchInput;
  const fingerprint = JSON.stringify(declaration);
  relationPicker.value = { ...editor, creating: true, createError: '', createMessage: '' };
  const owns = () => {
    const live = relationPicker.value;
    return live?.ownsDraft === editor.ownsDraft && live.searchInput === keyword
      && JSON.stringify(relationPickerQuickCreateBinding(live)) === fingerprint;
  };
  try {
    const result = await executeRelationPickerQuickCreate(declaration, baseline.scope, keyword, owns, async params => {
      const response = await requestIntentOnce(runtime.endpoint, runtime.token, {
        intent: 'api.data', params: { ...contractTraceParams(contract.value), ...params },
      }, intentTimeoutMs(currentRuntimeRetryPolicy()));
      return response.data;
    });
    const live = relationPicker.value;
    if (!result || !live || !owns()) return;
    const selected = new Set(live.multiple ? [...live.selected, result.id] : [result.id]);
    const labels = new Map(live.labels).set(result.id, result.label);
    const outcome = result.outcome === 'created' ? '已创建' : '已匹配';
    relationPicker.value = { ...live, selected, labels, createMessage: `${outcome}“${result.label}”。` };
  } catch (err) {
    const live = relationPicker.value;
    if (live && owns()) {
      relationPicker.value = { ...live, createError: normalizeError(err, '快速创建结果待核对，请重新查询候选。') };
    }
  } finally {
    const live = relationPicker.value;
    if (live?.ownsDraft === editor.ownsDraft) relationPicker.value = { ...live, creating: false };
  }
}

function stageRelationPickerValue(field: ContractWidget, value: unknown) {
  if (!updateDraftField(field, value)) return;
  editedRelationFields.set(field.fieldCode, field);
  scheduleFieldAction(field, 'change');
}

function plainPolicy(field: ContractWidget): PlainScalarPolicy | null {
  if (!isPlainScalarType(field.nativeFieldType) || field.nativeFieldType !== field.fieldType) return null;
  return { type: field.nativeFieldType, label: field.label, required: field.required, size: field.fieldSize, trim: field.fieldTrim };
}

function widgetAllowsFormEdit(field: ContractWidget) {
  return !field.readonly && !field.disabled && (!field.widgetAuth || ['edit', 'admin'].includes(field.widgetAuth));
}

function writableFieldBaseline(field: ContractWidget) {
  const baseline = formWriteBaseline.value;
  return baseline?.fields.includes(field.fieldCode) && isBusinessDisplayField(field) && widgetAllowsFormEdit(field)
    ? baseline : null;
}

function canWritePlainScalar(field: ContractWidget) {
  const baseline = writableFieldBaseline(field);
  return Boolean(baseline && plainPolicy(field) && Object.prototype.hasOwnProperty.call(baseline.row, field.fieldCode)
    && (plainScalarControl(field.fieldType, field.widgetType) || isDictionarySelectionField(field)));
}

function plainScalarAuthorityPending(field: ContractWidget) {
  return Boolean(formWriteBaseline.value?.fields.includes(field.fieldCode) && plainPolicy(field)
    && !field.readonly && !field.disabled && field.widgetAuth === 'read');
}

function isEditableField(field: ContractWidget): boolean {
  if (isNumericFieldType(field.fieldType)) return canEditNumericField(field);
  const control = plainScalarControl(field.fieldType, field.widgetType);
  return (control === 'input' || control === 'textarea') && canWritePlainScalar(field);
}

function isBooleanField(field: ContractWidget) {
  return plainScalarControl(field.fieldType, field.widgetType) === 'switch' && canWritePlainScalar(field);
}

function collectNativePlainPolicies() {
  const policies = new Map<string, PlainScalarPolicy>();
  for (const field of widgets.value) {
    const policy = canWritePlainScalar(field) && plainPolicy(field);
    if (!policy) continue;
    const previous = policies.get(field.fieldCode);
    if (previous && (previous.size !== policy.size || previous.trim !== policy.trim)) {
      policy.size = null;
    }
    policy.required ||= Boolean(previous?.required);
    policies.set(field.fieldCode, policy);
  }
  return policies;
}

function isDictionarySelectionField(field: ContractWidget) {
  const type = `${field.widgetType} ${field.componentKey} ${field.valueType}`.toLowerCase();
  return !field.attachment && !isReadonlyStructuredType(field.fieldType) && !isRelationPickerField(field) && !['selection', 'boolean'].includes(field.fieldType)
    && (type.includes('select') || type.includes('selection') || type.includes('radio'));
}

function canEditSelectionField(field: ContractWidget) {
  const baseline = writableFieldBaseline(field);
  if (!baseline) return false;
  if (field.fieldType !== 'selection') {
    return isDictionarySelectionField(field) && (!isPlainScalarType(field.fieldType) || canWritePlainScalar(field));
  }
  return Object.prototype.hasOwnProperty.call(baseline.row, field.fieldCode);
}

function isSelectionField(field: ContractWidget): boolean {
  return canEditSelectionField(field) && selectionOptions(field).length > 0;
}

function isRemoteSelectionField(field: ContractWidget): boolean {
  return isDictionarySelectionField(field) && canEditSelectionField(field)
    && !selectionOptions(field).length && Boolean(resolveFieldOptionDataSource(field));
}

function temporalPolicy(field: ContractWidget): TemporalPolicy | null {
  if (!isTemporalFieldType(field.fieldType)) return null;
  const authority = temporalAuthority(field.fieldType, field.temporal);
  if (authority === 'not_applicable') return { type: 'date', label: field.label, required: field.required };
  if (authority === 'user' && sessionTimeZone.value) {
    return { type: 'datetime', label: field.label, required: field.required, timezone: sessionTimeZone.value };
  }
  return null;
}

function temporalFieldIssue(field: ContractWidget) {
  const baseline = formWriteBaseline.value;
  if (!baseline || field.readonly || field.disabled || !baseline.fields.includes(field.fieldCode) || temporalPolicy(field)) return '';
  const authority = temporalAuthority(field.fieldType, field.temporal);
  if (authority === 'user') return '缺少可用的账号时区，暂时无法编辑。';
  if (authority === 'record') return '缺少记录时区声明，暂时无法编辑。';
  return '缺少日期字段契约。';
}

function needsSessionTimeZone(field: ContractWidget) {
  return !sessionTimeZone.value && Boolean(temporalFieldIssue(field))
    && temporalAuthority(field.fieldType, field.temporal) === 'user';
}

function canEditTemporalField(field: ContractWidget) {
  const baseline = writableFieldBaseline(field);
  return Boolean(baseline && temporalPolicy(field) && Object.prototype.hasOwnProperty.call(baseline.row, field.fieldCode));
}

function temporalControlKey(field: ContractWidget) {
  return `${contractGeneration}:${currentRecordId()}:${field.widgetId}`;
}

function temporalPickerParts(field: ContractWidget): TemporalParts {
  const partial = temporalDrafts.value.get(field.fieldCode);
  if (partial) return partial;
  const value = records.value[0]?.[field.fieldCode];
  if (field.fieldType === 'date') return { date: readCalendarDate(value) ?? '', time: '' };
  const timezone = temporalPolicy(field)?.timezone;
  return (timezone ? datetimeParts(value, timezone) : null) ?? { date: '', time: '' };
}

function liveTemporalField(field: ContractWidget) {
  return pageActive && !runningActionId.value && !relationPicker.value && !selectionEditor.value
    && widgets.value.includes(field) && canEditTemporalField(field);
}

function deleteTemporalDraft(field: ContractWidget) {
  const drafts = new Map(temporalDrafts.value);
  drafts.delete(field.fieldCode);
  temporalDrafts.value = drafts;
}

function clearTemporalEdits() {
  editedTemporalFields.clear();
  temporalDrafts.value = new Map();
}

function cancelTemporalDraft(field: ContractWidget) {
  if (!pageActive || !widgets.value.includes(field) || !temporalDrafts.value.has(field.fieldCode)) return;
  deleteTemporalDraft(field);
  queuePendingFieldActions(0);
}

function setTemporalValue(field: ContractWidget, value: string | false) {
  deleteTemporalDraft(field);
  if (isTemporalFieldType(field.fieldType) && !sameTemporalValue(value, records.value[0]?.[field.fieldCode], field.fieldType)) {
    editedTemporalFields.add(field.fieldCode);
    setEditableFieldValue(field, value);
  }
  if (!fieldActionTimer) queuePendingFieldActions(0);
}

function clearTemporalField(field: ContractWidget) {
  if (liveTemporalField(field) && !field.required) setTemporalValue(field, false);
}

function setTemporalParts(field: ContractWidget, parts: TemporalParts) {
  const policy = temporalPolicy(field);
  const timezone = policy?.type === 'datetime' && policy.timezone;
  if (!timezone) return;
  try {
    const wire = localDatetimeWire(parts, timezone, records.value[0]?.[field.fieldCode]);
    setTemporalValue(field, wire);
  } catch (err) {
    ++onchangeGeneration;
    clearScheduledFieldAction();
    temporalDrafts.value = new Map(temporalDrafts.value).set(field.fieldCode, {
      ...parts, error: normalizeError(err, '请选择完整有效的日期和时间。'),
    });
  }
}

function handleTemporalDate(field: ContractWidget, event: unknown) {
  if (!liveTemporalField(field)) return;
  const date = readCalendarDate(asDict(asDict(event).detail).value);
  if (!date) return;
  if (field.fieldType === 'date') setTemporalValue(field, date);
  else setTemporalParts(field, { ...temporalPickerParts(field), date });
}

function handleTemporalTime(field: ContractWidget, event: unknown) {
  if (!liveTemporalField(field) || field.fieldType !== 'datetime') return;
  const parts = temporalPickerParts(field);
  const time = combinePickedTime(asDict(asDict(event).detail).value, parts.time);
  if (time) setTemporalParts(field, { ...parts, time });
}

function numericInputMode(type: string) {
  return isNumericFieldType(type) ? 'decimal' : 'text';
}

function numericPolicy(field: ContractWidget): NumericFieldPolicy | null {
  if (!isNumericFieldType(field.fieldType) || (field.fieldType === 'monetary' && !field.currencyField)) return null;
  return { type: field.fieldType, label: field.label, digits: field.numericDigits, required: field.required };
}

function canEditNumericField(field: ContractWidget) {
  const baseline = writableFieldBaseline(field);
  return Boolean(baseline && numericPolicy(field) && Object.prototype.hasOwnProperty.call(baseline.row, field.fieldCode));
}

function collectNativeNumericPolicies() {
  const policies = new Map<string, NumericFieldPolicy>();
  for (const field of widgets.value) {
    if (!canEditNumericField(field)) continue;
    const policy = numericPolicy(field)!;
    const previous = policies.get(field.fieldCode);
    if (previous && JSON.stringify(previous.digits) !== JSON.stringify(policy.digits)) policy.digits = null;
    policy.required ||= Boolean(previous?.required);
    policies.set(field.fieldCode, policy);
  }
  return policies;
}

function editableFieldText(field: ContractWidget, value: unknown) {
  if (isNumericFieldType(field.fieldType)) return numericInputText(value);
  return isPlainScalarType(field.fieldType) ? plainTextInput(value) : formatEditableValue(value);
}

function numericInputError(field: ContractWidget) {
  if (!editedNumericFields.has(field.fieldCode)) return '';
  const policy = nativeNumericPolicies.value.get(field.fieldCode);
  if (!policy) return '';
  try {
    normalizeNumericValue(records.value[0]?.[field.fieldCode], policy);
    return '';
  } catch (err) {
    return normalizeError(err, '请输入有效数值。');
  }
}

function numericDraftError(record: Dict) {
  const baseline = persistenceBaseline.value;
  for (const name of editedNumericFields) {
    if (equalRecordValue(record[name], baseline?.row[name])) continue;
    const policy = nativeNumericPolicies.value.get(name);
    if (!policy) return '已修改的数值字段当前不可写，请重新加载后核对。';
    try {
      normalizeNumericValue(record[name], policy);
    } catch (err) {
      return normalizeError(err, '请输入有效数值。');
    }
  }
  return '';
}

function formatEditableValue(value: unknown): string {
  if (value === null || value === undefined) return '';
  if (Array.isArray(value)) return asText(value[1] || value[0]);
  if (typeof value === 'object') return asText(asDict(value).display_name || asDict(value).name || asDict(value).label);
  return String(value);
}

function plainScalarInputError(field: ContractWidget) {
  if (!editedPlainFields.has(field.fieldCode)) return '';
  const policy = nativePlainPolicies.value.get(field.fieldCode);
  if (!policy) return '';
  try {
    normalizePlainScalarValue(records.value[0]?.[field.fieldCode], policy);
    return '';
  } catch (err) {
    return normalizeError(err, '请输入有效文本。');
  }
}

function plainScalarDraftError(record: Dict) {
  const baseline = persistenceBaseline.value;
  for (const name of editedPlainFields) {
    if (equalRecordValue(record[name], baseline?.row[name])) continue;
    const policy = nativePlainPolicies.value.get(name);
    if (!policy) return '已修改的文本或开关当前不可写，请重新加载后核对。';
    try {
      normalizePlainScalarValue(record[name], policy);
    } catch (err) {
      return normalizeError(err, '请输入有效文本。');
    }
  }
  return '';
}

function scalarDraftError(record: Dict) {
  return numericDraftError(record) || plainScalarDraftError(record);
}

function resumeBlockedFieldActions(field: ContractWidget) {
  if (!resolveFieldAction(field, 'change') && pendingFieldActions.size && !scalarDraftError(records.value[0])) {
    queuePendingFieldActions(0);
  }
}

function handleFieldInput(field: ContractWidget, event: unknown) {
  const record = records.value[0];
  const detail = asDict(asDict(event).detail);
  const active = widgets.value.find(item => item.widgetId === field.widgetId);
  if (!record || typeof detail.value !== 'string' || runningActionId.value || !active
    || active.fieldCode !== field.fieldCode || active.fieldType !== field.fieldType || !isEditableField(active)
    || editableFieldText(active, record[active.fieldCode]) === detail.value) return;
  if (isNumericFieldType(active.fieldType)) editedNumericFields.add(active.fieldCode);
  else editedPlainFields.add(active.fieldCode);
  setEditableFieldValue(active, detail.value);
  resumeBlockedFieldActions(active);
}

function handleBooleanChange(field: ContractWidget, event: unknown) {
  const value = asDict(asDict(event).detail).value;
  if (typeof value !== 'boolean' || !widgets.value.includes(field) || !isBooleanField(field)
    || !records.value[0] || runningActionId.value || records.value[0][field.fieldCode] === value) return;
  editedPlainFields.add(field.fieldCode);
  setEditableFieldValue(field, value);
  resumeBlockedFieldActions(field);
}

function openSelectionEditor(field: ContractWidget) {
  const runtime = resolveRuntimeEndpoint();
  const draft = records.value[0];
  const baseline = persistenceBaseline.value;
  if (!runtime || !draft || !pageActive || runningActionId.value || relationPicker.value || relationEditor.value.visible
    || !isSelectionField(field)) return;
  if (field.fieldType === 'selection' && (baseline?.endpoint !== runtime.endpoint || baseline.credential !== runtime.token)) return;
  const generation = contractGeneration;
  const ownsDraft = () => {
    const current = resolveRuntimeEndpoint();
    return pageActive && generation === contractGeneration && records.value[0] === draft && persistenceBaseline.value === baseline
      && current?.endpoint === runtime.endpoint && current.token === runtime.token && !runningActionId.value;
  };
  selectionEditor.value = { field, options: selectionOptions(field), current: draft[field.fieldCode], ownsDraft };
}

function closeSelectionEditor() {
  selectionEditor.value = null;
}

function currentSelectionOptions(editor: SelectionEditorState) {
  if (selectionEditor.value !== editor || !editor.ownsDraft()) return null;
  const live = widgets.value.find(field => field.widgetId === editor.field.widgetId);
  if (!live || live.fieldCode !== editor.field.fieldCode || live.fieldType !== editor.field.fieldType
    || live.required !== editor.field.required || !isSelectionField(live)) return null;
  const options = selectionOptions(live);
  return sameSelectionOptions(editor.options, options) ? options : null;
}

function applySelection(editor: SelectionEditorState, value: SelectionOption['value']) {
  const current = currentSelectionOptions(editor);
  const option = current?.find(option => option.value === value);
  if (!option || option.value === editor.current) return;
  closeSelectionEditor();
  updateSelectionDraft(editor.field, option.value);
}

function canClearNativeSelection(editor: SelectionEditorState) {
  return editor.field.fieldType === 'selection' && !editor.field.required && !isEmptyNativeSelection(editor.current);
}

function clearNativeSelection(editor: SelectionEditorState) {
  if (!currentSelectionOptions(editor) || !canClearNativeSelection(editor)) return;
  closeSelectionEditor();
  updateSelectionDraft(editor.field, false);
}

function updateSelectionDraft(field: ContractWidget, value: SelectionOption['value']) {
  if (field.fieldType === 'selection') editedNativeSelections.add(field.fieldCode);
  if (isPlainScalarType(field.fieldType)) {
    const policy = nativePlainPolicies.value.get(field.fieldCode);
    if (!policy) return;
    try {
      normalizePlainScalarValue(value, policy);
    } catch (err) {
      pushWarningMessages([normalizeError(err, '选项值与字段类型不一致。')]);
      return;
    }
    editedPlainFields.add(field.fieldCode);
  }
  setEditableFieldValue(field, value);
}

function setEditableFieldValue(field: ContractWidget, value: unknown) {
  if (updateDraftField(field, value)) scheduleFieldAction(field, 'change');
}

function updateDraftField(field: ContractWidget, value: unknown) {
  if (!pageActive || !records.value.length || runningActionId.value) return false;
  const live = widgets.value.find(widget => widget.widgetId === field.widgetId);
  if (!live || live.fieldCode !== field.fieldCode || !writableFieldBaseline(live)) return false;
  records.value = [
    {
      ...records.value[0],
      [field.fieldCode]: value,
    },
    ...records.value.slice(1),
  ];
  return true;
}

function selectionOptions(field: ContractWidget): readonly SelectionOption[] {
  if (field.fieldType === 'selection') return nativeSelectionPolicies.value.get(field.fieldCode)?.options ?? [];
  const dictData = asDict(dataContract.value.dictData);
  const dictKey = fieldOptionKey(field);
  return dictionarySelectionOptions(dictData[dictKey]);
}

function selectionButtonLabel(field: ContractWidget, value: unknown) {
  return value === undefined || value === null || value === '' || (value === false && field.fieldType === 'selection')
    ? '请选择' : formatFieldValue(field, value);
}

function fieldOptionKey(field: ContractWidget): string {
  return asText(field.dictKey, field.fieldCode || field.widgetId);
}

function resolveFieldOptionDataSource(field: ContractWidget) {
  const dataSources = asDict(contract.value?.dataContract).dataSource;
  return resolveOptionDataSource(dataSources, [fieldOptionKey(field), field.fieldCode, field.widgetId]);
}

async function loadFieldOptions(field: ContractWidget) {
  const runtime = resolveRuntimeEndpoint();
  if (!runtime || !contract.value || remoteSelectionLoadingKey.value || !isRemoteSelectionField(field)) return;
  const source = resolveFieldOptionDataSource(field);
  if (!source) {
    uni.showToast({ title: '当前字段缺少有效的选项数据源', icon: 'none' });
    return;
  }
  const generation = contractGeneration;
  const key = fieldOptionKey(field);
  const domain = fieldOptionDomainParams(field, source.params);
  const readFingerprint = JSON.stringify([source.intent, source.params, domain]);
  const readDraft = records.value[0];
  const readBaseline = persistenceBaseline.value;
  const optionSnapshot = asDict(dataContract.value.dictData)[key];
  const ownsRead = selectionRequestOwner.begin(() => {
    const liveRuntime = resolveRuntimeEndpoint();
    return pageActive && generation === contractGeneration && records.value[0] === readDraft && persistenceBaseline.value === readBaseline
      && liveRuntime?.endpoint === runtime.endpoint && liveRuntime.token === runtime.token
      && asDict(dataContract.value.dictData)[key] === optionSnapshot && !runningActionId.value;
  });
  remoteSelectionLoadingKey.value = key;
  try {
    const response = await requestIntent(runtime.endpoint, runtime.token, {
      intent: source.intent,
      params: {
        ...source.params,
        dataKey: key,
        data_key: key,
        ...domain,
        ...contractTraceParams(contract.value),
      },
    });
    if (!ownsRead()) return;
    const currentField = widgets.value.find((widget) => widget.widgetId === field.widgetId);
    const liveSource = currentField && resolveFieldOptionDataSource(currentField);
    if (currentField?.fieldCode === field.fieldCode && isRemoteSelectionField(currentField) && liveSource
      && readFingerprint === JSON.stringify([liveSource.intent, liveSource.params, fieldOptionDomainParams(currentField, liveSource.params)])) {
      mergeFieldOptions(currentField, asDict(response.data));
    }
  } catch (err) {
    if (ownsRead()) {
      uni.showToast({ title: normalizeError(err, '选项加载失败').slice(0, 48), icon: 'none' });
    }
  } finally {
    if (generation === contractGeneration) remoteSelectionLoadingKey.value = '';
  }
}

function mergeFieldOptions(field: ContractWidget, data: Dict) {
  const key = fieldOptionKey(field);
  const sourceRows = asDict(data.dictData)[key] ?? data.records ?? data.rows ?? data.items;
  if (!Array.isArray(sourceRows)) throw new Error('选项数据响应缺少选项列表');
  const rows = dictionarySelectionOptions(sourceRows);
  if (!rows.length) {
    uni.showToast({ title: '当前没有可选项', icon: 'none' });
    return;
  }
  if (!contract.value) return;
  const current = asDict(contract.value);
  const currentData = asDict(current.dataContract);
  const dictData = asDict(currentData.dictData);
  contract.value = {
    ...current,
    dataContract: {
      ...currentData,
      dictData: {
        ...dictData,
        [key]: rows,
      },
    },
  };
}

function fieldOptionDomainParams(field: ContractWidget, sourceParams: Dict): Dict {
  const params: Dict = {};
  const domainRaw = asText(field.optionDomainRaw || sourceParams.domain_raw || sourceParams.domainRaw);
  const contextRaw = asText(field.optionContextRaw || sourceParams.context_raw || sourceParams.contextRaw);
  if (domainRaw) params.domain_raw = domainRaw;
  if (contextRaw) params.context_raw = contextRaw;
  if (!domainRaw && field.optionDomain !== undefined) params.domain = field.optionDomain;
  return params;
}

function clearFieldOptionsByFieldCodes(fieldCodes: string[]) {
  if (!contract.value || !fieldCodes.length) return;
  const keys = widgets.value
    .filter((field) => fieldCodes.includes(field.fieldCode) && isDictionarySelectionField(field))
    .map((field) => fieldOptionKey(field))
    .filter((key, index, all) => key && all.indexOf(key) === index);
  if (!keys.length) return;
  if (keys.includes(remoteSelectionLoadingKey.value)) selectionRequestOwner.invalidate();
  const current = asDict(contract.value);
  const currentData = asDict(current.dataContract);
  const dictData = { ...asDict(currentData.dictData) };
  keys.forEach((key) => {
    delete dictData[key];
  });
  contract.value = {
    ...current,
    dataContract: {
      ...currentData,
      dictData,
    },
  };
}

function clearScheduledFieldAction() {
  if (fieldActionTimer) clearTimeout(fieldActionTimer);
  fieldActionTimer = null;
}

function fieldActionKey(field: ContractWidget, triggerType: string) {
  return JSON.stringify([field.fieldCode, isRelationPickerField(field) ? field.widgetId : '', triggerType]);
}

function scheduleFieldAction(field: ContractWidget, triggerType: string) {
  const action = resolveFieldAction(field, triggerType);
  if (!action) return;
  pendingFieldActions.set(fieldActionKey(field, triggerType), { field, triggerType });
  queuePendingFieldActions(resolveActionDebounceMs(action));
}

function queuePendingFieldActions(delay: number) {
  clearScheduledFieldAction();
  if (!pageActive || relationEditor.value.visible || relationPicker.value || openingRelationPicker.value || !pendingFieldActions.size) return;
  const pageGeneration = contractGeneration;
  fieldActionTimer = setTimeout(async () => {
    fieldActionTimer = null;
    const running = flushPendingFieldActions(pageGeneration);
    activeFieldFlush = running;
    try {
      await running;
    } finally {
      if (activeFieldFlush === running) activeFieldFlush = null;
    }
  }, delay);
}

async function flushPendingFieldActions(pageGeneration: number) {
  for (const [key, task] of [...pendingFieldActions]) {
    if (!pageActive || contractGeneration !== pageGeneration) return;
    if (pendingFieldActions.get(key) === task) await runFieldAction(task.field, task.triggerType);
  }
}

function resolveActionDebounceMs(action: ContractAction): number {
  if (action.dispatchMode !== 'serverDebounced') return 0;
  const debounceMs = Number(action.submitPolicy.debounceMs || action.submitPolicy.debounce_ms);
  if (!Number.isFinite(debounceMs)) return DEFAULT_ONCHANGE_DEBOUNCE_MS;
  return Math.max(0, debounceMs);
}

async function runFieldAction(field: ContractWidget, triggerType: string) {
  const action = resolveFieldAction(field, triggerType);
  const runtime = resolveRuntimeEndpoint();
  const baseline = formWriteBaseline.value;
  if (!action || !runtime || baseline?.endpoint !== runtime.endpoint || baseline.credential !== runtime.token
    || !records.value.length || !contract.value || !pageActive || loading.value || runningActionId.value) return;
  const key = fieldActionKey(field, triggerType);
  const task = { field, triggerType };
  pendingFieldActions.set(key, task);
  if (relationEditor.value.visible || relationPicker.value) return;
  const currentRecord = records.value[0];
  if (scalarDraftError(currentRecord) || temporalDrafts.value.size) return;
  const relationDraft = dataContract.value.relationRows;
  const recordId = currentRecordId();
  const generation = contractGeneration;
  const ticket = ++onchangeGeneration;
  const ownsDraft = () => {
    const current = resolveRuntimeEndpoint();
    return pageActive && !relationEditor.value.visible && !relationPicker.value && generation === contractGeneration && ticket === onchangeGeneration
      && current?.endpoint === runtime.endpoint && current.token === runtime.token && recordId === currentRecordId()
      && records.value[0] === currentRecord && dataContract.value.relationRows === relationDraft
      && formWriteBaseline.value === baseline;
  };
  const requestId = onchangeRequestId(action);
  const viewId = formOnchangeViewId();
  try {
    const values = formOnchangeValues(baseline, currentRecord);
    const response = await requestIntent(runtime.endpoint, runtime.token, {
      intent: 'api.onchange',
      params: {
        ...baseline?.scope,
        action_id: action.actionId,
        source_widget_id: action.sourceWidgetId,
        trigger_type: action.triggerType,
        model: modelName.value,
        res_id: recordId || undefined,
        ...(viewId ? { view_id: viewId } : {}),
        values,
        changed_fields: [field.fieldCode],
        include_v2_patch: true,
        contract_version: contractVersion.value,
        request_id: requestId,
        context: { ...asDict(baseline?.scope.context), ...contractTraceContext(contract.value) },
        ...contractTraceParams(contract.value),
      },
    });
    if (!ownsDraft() || !await applyOnchangeDataPatch(response, baseline, runtime, ownsDraft)) return;
    if (pendingFieldActions.get(key) === task) pendingFieldActions.delete(key);
    showActionResponseFeedback(response);
    if (normalizeRefreshMode(action.refreshMode) === 'full' || needsFullContractRefresh(actionRefreshTargets(action))) {
      if (hasRelationDraftChanges() || hasRelationPickerDraftChanges()
        || hasTypedScalarDraftChanges(baseline, records.value[0])) pushWarningMessages(['请先保存当前字段和明细的修改，再刷新表单。']);
      else await loadContract();
    }
  } catch (err) {
    if (ownsDraft()) {
      uni.showToast({ title: normalizeError(err, '字段联动失败').slice(0, 48), icon: 'none' });
    }
  }
}

function formOnchangeViewId() {
  const id = asDict(asDict(dataContract.value.dataMeta).sourceContext).formViewId;
  return typeof id === 'number' && Number.isSafeInteger(id) && id > 0 ? id : undefined;
}

function collectNativeSelectionPolicies() {
  const policies = new Map<string, NativeSelectionPolicy>();
  for (const field of widgets.value.filter(item => item.fieldType === 'selection' && canEditSelectionField(item))) {
    const previous = policies.get(field.fieldCode);
    const options = field.nativeSelection;
    const agrees = !previous || (previous.options && options && sameSelectionOptions(previous.options, options));
    policies.set(field.fieldCode, { label: field.label, required: field.required || Boolean(previous?.required),
      options: agrees ? options : null });
  }
  return policies;
}

function changedNativeSelectionFields(baseline: MobilePersistenceBaseline | null, draft: Dict | undefined) {
  if (!baseline || !draft) return [];
  return [...editedNativeSelections].filter(name => !equalRecordValue(baseline.row[name], draft[name]));
}

function hasTypedScalarDraftChanges(baseline: MobilePersistenceBaseline | null, record: Dict | undefined) {
  if (!baseline || !record) return false;
  if (changedNativeSelectionFields(baseline, record).length || temporalDrafts.value.size
    || [...editedTemporalFields].some(name => !equalRecordValue(baseline.row[name], record[name]))) return true;
  if ([...editedPlainFields].some(name => {
    if (equalRecordValue(baseline.row[name], record[name])) return false;
    const policy = nativePlainPolicies.value.get(name);
    if (!policy) return true;
    try {
      return !matchesPlainScalarBaseline(normalizePlainScalarValue(record[name], policy), baseline.row[name], policy.type);
    } catch {
      return true;
    }
  })) return true;
  return [...editedNumericFields].some(name => {
    if (equalRecordValue(baseline.row[name], record[name])) return false;
    const policy = nativeNumericPolicies.value.get(name);
    if (!policy) return true;
    try {
      return !matchesNumericBaseline(normalizeNumericValue(record[name], policy), baseline.row[name], policy);
    } catch {
      return true;
    }
  });
}

function formOnchangeValues(baseline: MobilePersistenceBaseline | null, record: Dict) {
  const values = { ...record };
  const normalizedPlainFields = new Set<string>();
  for (const field of widgets.value) {
    const name = field.fieldCode;
    const policy = nativePlainPolicies.value.get(name) ?? plainPolicy(field);
    if (!policy || normalizedPlainFields.has(name) || !Object.prototype.hasOwnProperty.call(values, name)) continue;
    normalizedPlainFields.add(name);
    const value = plainScalarOnchangeValue(record[name], baseline?.row[name], policy);
    if (value === undefined) delete values[name];
    else values[name] = value;
  }
  for (const field of widgets.value) {
    const name = field.fieldCode;
    if (!isTemporalFieldType(field.fieldType) || !Object.prototype.hasOwnProperty.call(values, name)) continue;
    const value = temporalOnchangeValue(record[name], baseline?.row[name], field.fieldType);
    if (value === undefined) delete values[name];
    else values[name] = value;
  }
  for (const field of widgets.value) {
    const name = field.fieldCode;
    if (!isNumericFieldType(field.fieldType) || !Object.prototype.hasOwnProperty.call(values, name)) continue;
    const policy = nativeNumericPolicies.value.get(name) ?? numericPolicy(field);
    const value = policy ? numericOnchangeValue(record[name], baseline?.row[name], policy) : undefined;
    if (value === undefined) delete values[name];
    else values[name] = value;
  }
  const adapted = new Set<string>();
  for (const field of widgets.value.filter(item => item.fieldType === 'selection')) {
    const name = field.fieldCode;
    if (adapted.has(name)) continue;
    adapted.add(name);
    const policy = nativeSelectionPolicies.value.get(name)
      ?? { label: field.label, required: field.required, options: field.nativeSelection };
    const value = nativeSelectionOnchangeValue(policy, record[name], baseline?.row[name]);
    if (value === undefined) delete values[name];
    else values[name] = value;
  }
  for (const field of widgets.value.filter(isRelationPickerField)) {
    if (field.fieldType === 'many2one') {
      const id = readMany2oneIdentity(record[field.fieldCode]);
      if (id !== null) values[field.fieldCode] = id;
    } else {
      const ids = relationRowIds(record[field.fieldCode]);
      if (ids) values[field.fieldCode] = [[6, 0, ids]];
    }
  }
  if (baseline && hasRelationDraftChanges()) {
    const changes = buildRelationWriteCommands({
      original: originalRelationRows.value, draft: currentRelationRows(), parent: baseline.row,
      creating: baseline.operation === 'create', bindings: relationBlocks.value,
      membership: relationMembership.value, mode: 'onchange',
    });
    for (const [name, commands] of Object.entries(changes)) {
      const ids = relationRowIds(baseline.row[name]) ?? [];
      values[name] = [[6, 0, ids], ...commands];
    }
  }
  return values;
}

function buildChildOnchangeParent(baseline: MobilePersistenceBaseline, record: Dict): RelationChildParent {
  const viewId = formOnchangeViewId();
  const fields = [...new Set(widgets.value.filter(field => field.fieldType).map(field => field.fieldCode))];
  const values = projectedRelationValues(formOnchangeValues(baseline, record), fields);
  const id = currentRecordId();
  if (id !== baseline.id || modelName.value !== baseline.model) throw new Error('明细所属父记录与当前读取范围不一致。');
  return { model: modelName.value, ...(id ? { res_id: id } : {}), ...(viewId ? { view_id: viewId } : {}), values };
}

function onchangeRequestId(action: ContractAction): string {
  const existing = asText(contractMeta.value.requestId || contractMeta.value.request_id);
  if (existing) return existing;
  if (action.tracePolicy.required === true) return `mobile.${action.actionId}.${Date.now()}`;
  return '';
}

function resolveFieldAction(field: ContractWidget, triggerType: string): ContractAction | null {
  if (isRelationPickerField(field)) {
    const exact = actions.value.find(action => action.triggerType === triggerType && action.sourceWidgetId === field.widgetId);
    if (exact || widgets.value.some(other => other.fieldCode === field.fieldCode && other.widgetId !== field.widgetId)) {
      return exact ?? null;
    }
  }
  const candidates = [field.widgetId, field.fieldCode, `field.${field.fieldCode}`].filter(Boolean);
  return actions.value.find((action) => action.triggerType === triggerType && candidates.includes(action.sourceWidgetId)) || null;
}

type NativeRelationStage = {
  values: Dict; rows: Dict; original: Dict; keys: Set<string>; fields: Set<string>;
  membership: Map<string, ReadonlyMap<number, MembershipOperation>>;
};

function hasNativeRelationValues(values: Dict) {
  return widgets.value.some(widget => widget.fieldType === 'one2many'
    && Object.prototype.hasOwnProperty.call(values, widget.fieldCode));
}

async function prepareNativeRelations(
  values: Dict, baseline: MobilePersistenceBaseline, mode: 'default' | 'onchange',
  runtime: { endpoint: string; token: string }, ownsRead: () => boolean,
): Promise<NativeRelationStage | null> {
  const byField = new Set(widgets.value.filter(widget => widget.fieldType === 'one2many').map(widget => widget.fieldCode));
  const currentRows = currentRelationRows();
  const originals = originalRelationRows.value;
  const membership = relationMembership.value;
  const bindings = relationBlocks.value;
  const batch = ++nativeRelationSequence;
  const plans = await Promise.all(Object.entries(values).filter(([name]) => byField.has(name)).map(async ([name, value]) => {
    const matches = bindings.filter(binding => binding.fieldCode === name);
    const binding = matches[0];
    if (!binding && mode === 'default') return null;
    if (matches.length !== 1 || !binding || bindings.filter(item => item.dataKey === binding.dataKey).length !== 1) {
      throw new Error('生效表单缺少唯一的明细联动声明。');
    }
    const key = binding.dataKey;
    const parentIds = mode === 'default' ? [] : relationRowIds(baseline.row[name]);
    if (!parentIds) throw new Error('明细联动缺少父记录成员基线。');
    const input = {
      mode, value, parentIds, fields: binding.patchFields, virtualPrefix: `mobile-native-${batch}`,
      draft: mode === 'default' ? [] : currentRows[key], original: mode === 'default' ? [] : originals[key],
      membership: mode === 'default' ? undefined : membership.get(key),
    };
    let staged = stageNativeRelation(input);
    if (staged.readIds.length) {
      const hydrated = await readOwnedRelationRows(binding, staged.readIds, baseline.scope, runtime);
      if (!ownsRead()) return null;
      staged = stageNativeRelation({ ...input, hydrated });
      if (staged.readIds.length) throw new Error('明细联动读回尚未完成。');
    }
    return { name, key, staged };
  }));
  if (!ownsRead()) return null;
  const accepted = plans.filter(plan => plan !== null);
  const fields = new Set(accepted.map(plan => plan.name));
  return {
    values: Object.fromEntries(Object.entries(values).flatMap(([name, value]) =>
      !fields.has(name) ? [[name, value]] : mode === 'default' ? [[name, []]] : [])),
    rows: { ...currentRows, ...Object.fromEntries(accepted.map(({ key, staged }) => [key, staged.rows])) },
    original: { ...originals, ...Object.fromEntries(accepted.map(({ key, staged }) => [key, staged.original])) },
    membership: new Map([...membership, ...accepted.map(({ key, staged }) => [key, staged.membership] as const)]),
    keys: new Set(accepted.map(plan => plan.key)),
    fields,
  };
}

async function applyOnchangeDataPatch(
  response: Dict, baseline: MobilePersistenceBaseline | null, runtime: { endpoint: string; token: string },
  ownsDraft: () => boolean,
) {
  const { patch, domainsOnly } = resolveOnchangePagePatch(response);
  const dataPatch = asDict(patch.dataPatch);
  const values = normalizeRelationOnchange(asDict(dataPatch.mainData));
  const current = records.value[0];
  for (const name of editedPlainFields) {
    const policy = nativePlainPolicies.value.get(name);
    const raw = current?.[name];
    if (policy && typeof raw === 'string' && Object.prototype.hasOwnProperty.call(values, name)
      && normalizePlainScalarValue(raw, policy) === values[name]) values[name] = raw;
  }
  for (const name of editedNumericFields) {
    const policy = nativeNumericPolicies.value.get(name);
    const raw = current?.[name];
    if (!policy || typeof raw !== 'string' || !Object.prototype.hasOwnProperty.call(values, name)) continue;
    if (normalizeNumericValue(raw, policy) === values[name]) values[name] = raw;
  }
  const projectedPatch = { ...patch, dataPatch: { ...dataPatch, mainData: values } };
  let native: NativeRelationStage | undefined;
  if (hasNativeRelationValues(values)) {
    if (!baseline) throw new Error('当前表单缺少联动明细的读取基线。');
    const result = await prepareNativeRelations(values, baseline, 'onchange', runtime, ownsDraft);
    if (!result) return false;
    native = result;
  }
  if (!ownsDraft()) return false;
  applyUnifiedPagePatchV2(projectedPatch, native);
  applyOnchangeModifiersPatch(asDict(response.data).modifiers_patch, domainsOnly);
  return true;
}

function applyOnchangeModifiersPatch(raw: unknown, domainsOnly: boolean) {
  const domainChangedFields: string[] = [];
  const rows = Object.entries(asDict(raw))
    .map(([fieldCode, modifiers]) => {
      const row = asDict(modifiers);
      const status: Dict = { widgetId: `field.${fieldCode}` };
      if (!domainsOnly) {
        if ('readonly' in row) status.readonly = Boolean(row.readonly);
        if ('required' in row) status.required = Boolean(row.required);
        if ('invisible' in row) status.visible = !row.invisible;
      }
      if ('domain' in row) {
        status.domain = row.domain;
        status.domain_raw = undefined;
        status.domainRaw = undefined;
        domainChangedFields.push(fieldCode);
      }
      if ('domain_raw' in row || 'domainRaw' in row) {
        if (!('domain' in row)) status.domain = undefined;
        status.domain_raw = row.domain_raw || row.domainRaw;
        status.domainRaw = undefined;
        domainChangedFields.push(fieldCode);
      }
      return status;
    })
    .filter((row) => Object.keys(row).length > 1);
  const current = contract.value;
  if (current && rows.length) {
    const modifiersByField = new Map(rows.map(row => [row.widgetId, row]));
    const widgetRows = widgets.value.flatMap(field => {
      const patch = modifiersByField.get(`field.${field.fieldCode}`);
      if (!patch) return [];
      const supportsLegacyModifiers = isRelationPickerField(field) || field.fieldType === 'selection'
        || isNumericFieldType(field.fieldType) || isTemporalFieldType(field.fieldType) || isPlainScalarType(field.fieldType);
      return field.widgetId === patch.widgetId || supportsLegacyModifiers ? [{ ...patch, widgetId: field.widgetId }] : [];
    });
    if (widgetRows.length) {
      const status = asDict(current.statusContract);
      contract.value = { ...current, statusContract: {
        ...status, widgetStatus: mergeStatusRows(asList(status.widgetStatus), widgetRows, 'widgetId'),
      } };
    }
  }
  clearFieldOptionsByFieldCodes(domainChangedFields);
}

function isExecutableCommandAction(action: ContractAction): boolean {
  if (isMobileRowNavigation(action.sourceWidgetId, action.intent, action.target)) return false;
  if (!['click', 'submit', 'confirm', 'delete', 'refresh', 'select'].includes(action.triggerType)) return false;
  if (action.intent === 'execute_button') return Boolean(asText(action.button.name || action.actionKey));
  if (isStandardFormAction(action)) return !isListSurface.value && Boolean(asText(action.actionKey || action.intent));
  if (action.intent === 'api.data') return true;
  if (action.intent === 'ui.contract') return hasContractTarget(action.target);
  return false;
}

function isStandardFormAction(action: ContractAction): boolean {
  return STANDARD_FORM_ACTIONS.includes(action.intent);
}

function hasContractTarget(target: Dict): boolean {
  return Boolean(asText(
    target.action_id
      || target.actionId
      || target.model
      || target.res_model
      || target.resModel
      || target.target_model
      || target.targetModel
      || target.scene_key
      || target.sceneKey,
  ));
}

function isBusinessDisplayField(widget: ContractWidget): boolean {
  if (!isPageReadable.value || !widget.visible || widget.technical || widget.widgetAuth === 'none') return false;
  const field = widget.fieldCode;
  const structured = isReadonlyStructuredType(widget.fieldType);
  if (structured && !isReadableStructuredField(widget)) return false;
  if (!structured && !widget.attachment && widget.widgetType === 'display') return false;
  if (!field || field === 'id' || field.startsWith('__')) return false;
  const technicalPrefixes = [
    'access_',
    'activity_',
    'message_',
    'website_',
  ];
  if (technicalPrefixes.some((prefix) => field.startsWith(prefix))) return false;
  const technicalFields = new Set([
    'active',
    'create_date',
    'create_uid',
    'display_name',
    'write_date',
    'write_uid',
  ]);
  return !technicalFields.has(field);
}

function invalidateCommand() {
  commandFailure.value = '';
  commandGeneration += 1;
  runningActionId.value = '';
}

async function selectAction(action: ContractAction) {
  if (!pageActive || loading.value || dataLoading.value || runningActionId.value || relationPicker.value || selectionEditor.value || structuredInspector.value || action.disabled || !contract.value) return;
  commandFailure.value = '';
  const runtime = resolveRuntimeEndpoint();
  if (!runtime) {
    await loadContract();
    return;
  }
  const { endpoint, token } = runtime;
  if (action.actionKey === 'form.save' || action.intent === 'form.save' || action.semantics.executor === 'record.save') {
    await saveMobileRecord(action, endpoint, token);
    return;
  }
  if (hasRelationDraftChanges() || hasRelationPickerDraftChanges()
    || hasTypedScalarDraftChanges(persistenceBaseline.value, records.value[0]) || persistenceRecovery.value) {
    pushWarningMessages([persistenceRecovery.value || '请先保存当前字段和明细的修改，再执行其他动作。']);
    return;
  }
  if (action.intent === 'api.data') {
    await applyActionRefreshMode(action.refreshMode, endpoint, token, action);
    return;
  }
  if (action.intent === 'ui.contract') {
    openContractTarget(action.target);
    return;
  }
  const snapshot = contract.value;
  const model = actionTargetModel(action);
  const resId = currentRecordId();
  const native = action.intent === 'execute_button'
    ? buildNativeCommand(action, snapshot, routeQuery.value, model, resId)
    : null;
  if (!model || (action.intent === 'execute_button' && !native)
    || (action.intent === 'record.delete' && !resId)) {
    uni.showToast({ title: '当前动作缺少契约执行参数', icon: 'none' });
    return;
  }

  const generation = ++commandGeneration;
  const pageGeneration = contractGeneration;
  const ownsCommand = () => {
    const current = resolveRuntimeEndpoint();
    return pageActive && pageGeneration === contractGeneration && generation === commandGeneration
      && current?.endpoint === endpoint && current.token === token && currentRecordId() === resId;
  };
  runningActionId.value = action.actionId;
  try {
    const actionParams = await prepareCommand(action, ownsCommand);
    if (!ownsCommand() || actionParams === null || currentRecordId() !== resId) return;
    const currentAction = actions.value.find(item => item.actionId === action.actionId);
    if (!currentAction || currentAction.disabled || JSON.stringify(currentAction) !== JSON.stringify(action)) return;
    const payload = native ? {
      intent: action.intent, meta: native.meta,
      params: { ...native.params, ...(Object.keys(actionParams).length ? { action_params: actionParams } : {}) },
      context: { ...actionExecutionContext(action), ...contractTraceContext(snapshot) },
    } : {
      intent: action.intent,
      params: {
        ...standardFormActionParams(action, model, resId),
        ...(Object.keys(actionParams).length ? { action_params: actionParams } : {}),
      },
    };
    const response = await requestIntentOnce(endpoint, token, payload, intentTimeoutMs(currentRuntimeRetryPolicy()));
    if (!ownsCommand()) return;
    const feedback = commandFeedbackFor(asDict(response.data), action.actionId);
    if (feedback?.rejected) {
      commandFailure.value = feedback.message || '动作未完成';
      return;
    }
    applyResponseUnifiedPagePatch(response);
    showActionResponseFeedback(response, feedback?.message);
    await applyActionEffect(asDict(asDict(response.data).effect), action, endpoint, token);
  } catch (err) {
    if (!ownsCommand()) return;
    const feedback = commandFeedbackFor(err, action.actionId);
    commandFailure.value = normalizeError(err, '动作执行失败', feedback?.rejected ? feedback.message : undefined);
  } finally {
    if (generation === commandGeneration) runningActionId.value = '';
  }
}

function standardFormActionParams(action: ContractAction, model: string, resId: number): Dict {
  const params: Dict = {
    model,
    action_key: asText(action.actionKey, action.intent),
    context: {
      ...actionExecutionContext(action),
      ...contractTraceContext(contract.value),
    },
    ...contractTraceParams(contract.value),
  };
  if (resId) {
    params.res_id = resId;
    params.record_id = resId;
  }
  return params;
}

async function saveMobileRecord(action: ContractAction, endpoint: string, token: string) {
  const snapshot = contract.value;
  const baseline = formWriteBaseline.value;
  const draft = records.value[0];
  const id = currentRecordId();
  const model = modelName.value;
  const operation = persistenceOperation(action, model);
  const generation = ++commandGeneration;
  const pageGeneration = contractGeneration;
  const ownsSave = () => {
    const runtime = resolveRuntimeEndpoint();
    return pageActive && pageGeneration === contractGeneration && generation === commandGeneration
      && runtime?.endpoint === endpoint && runtime.token === token && currentRecordId() === id;
  };
  runningActionId.value = action.actionId;
  let dispatched = false;
  let acknowledged = false;
  try {
    if (persistenceRecovery.value) throw new Error(persistenceRecovery.value);
    if (!operation) throw new Error('当前保存动作缺少有效的 record.save 契约。');
    if (!snapshot || !baseline || !draft || baseline.endpoint !== endpoint || baseline.credential !== token) {
      throw new Error('请在当前登录和业务范围内重新加载记录后保存。');
    }
    if (temporalDrafts.value.size) throw new Error('请完成或撤销正在编辑的日期时间。');
    const scalarError = scalarDraftError(draft);
    if (scalarError) throw new Error(scalarError);
    if (pendingFieldActions.size || fieldActionTimer || relationEditor.value.visible || relationPicker.value || selectionEditor.value || relationLoadingKey.value) {
      throw new Error('请先完成字段联动或明细编辑，再保存。');
    }
    if (action.requiredParams.length) throw new Error('当前保存动作包含移动端尚未接入的参数声明。');
    const confirmation = await prepareCommand(action, ownsSave);
    if (!confirmation || !ownsSave() || formWriteBaseline.value !== baseline || records.value[0] !== draft) return;
    const liveAction = actions.value.find(item => item.actionId === action.actionId);
    if (!liveAction || liveAction.disabled || JSON.stringify(liveAction) !== JSON.stringify(action)) return;
    const writable = new Map(widgets.value.filter(field => !isReadonlyStructuredType(field.fieldType) && !field.attachment
      && (field.fieldType === 'one2many' || field.fieldType === 'many2many'
        || (isTemporalFieldType(field.fieldType) ? canEditTemporalField(field)
          : isNumericFieldType(field.fieldType) ? canEditNumericField(field)
          : isPlainScalarType(field.fieldType) ? canWritePlainScalar(field)
          : isBusinessDisplayField(field) && !field.readonly && !field.disabled && field.fieldType)))
      .map(field => [field.fieldCode, field.fieldType]));
    const bindings = relationBlocks.value;
    const previousRelationRows = originalRelationRows.value;
    const relationCommands = buildRelationWriteCommands({
      original: previousRelationRows, draft: currentRelationRows(), parent: baseline.row, creating: operation === 'create',
      bindings, membership: relationMembership.value,
    });
    const memberFields = new Set([...editableRelationPickerFields.value.values()].filter(isMemberWidget).map(field => field.fieldCode));
    for (const [name, source] of editedRelationFields) {
      if (equalRecordValue(relationSelectionIds(source, baseline.row[name]), relationSelectionIds(source, draft[name]))) continue;
      const live = editableRelationPickerFields.value.get(source.widgetId);
      if (live?.fieldCode !== name || live.fieldType !== source.fieldType || live.relationModel !== source.relationModel
        || live.nativeOccurrence.nativeLocator !== source.nativeOccurrence.nativeLocator
        || isMemberWidget(live) !== isMemberWidget(source)) {
        throw new Error('已修改关系字段的原编辑位置当前不可写，请重新加载后核对。');
      }
    }
    const selectionFields = nativeSelectionPolicies.value;
    if (changedNativeSelectionFields(baseline, draft).some(name => !selectionFields.has(name))) {
      throw new Error('已修改的选择字段当前不可写，请重新加载后核对。');
    }
    const temporalFields = nativeTemporalPolicies.value;
    if ([...editedTemporalFields].some(name => !equalRecordValue(baseline.row[name], draft[name]) && !temporalFields.has(name))) {
      throw new Error('已修改的日期字段当前不可写，请重新加载后核对。');
    }
    const attachmentFields = new Set(widgets.value.filter(field => field.attachment).map(field => field.fieldCode));
    const params = buildMobilePersistence(baseline, operation, model, id, draft, writable, relationCommands, {
      attachmentFields, memberFields, selections: selectionFields, numerics: nativeNumericPolicies.value, temporals: temporalFields,
      plainScalars: nativePlainPolicies.value,
    });
    if (!params) {
      uni.showToast({ title: '当前记录没有需要保存的修改', icon: 'none' });
      return;
    }
    dispatched = true;
    const response = await requestIntentOnce(endpoint, token, {
      intent: 'api.data', params: { ...params, ...contractTraceParams(snapshot) },
    }, intentTimeoutMs(currentRuntimeRetryPolicy()));
    acknowledged = true;
    if (!ownsSave()) return;
    const receipt = asDict(response.data);
    const relationFields = Object.keys(relationCommands);
    const writtenMembers = Object.keys(params.vals).filter(name => writable.get(name) === 'many2many');
    if (operation === 'create') {
      const createdId = receipt.id;
      if (typeof createdId !== 'number' || !Number.isSafeInteger(createdId) || createdId <= 0) {
        throw new Error('创建回执缺少记录身份。');
      }
      routeQuery.value = { ...routeQuery.value, record_id: createdId, view_type: 'form' };
      const createdGeneration = contractGeneration + 1;
      await loadContract(!relationFields.length);
      const ownsCreated = () => {
        const runtime = resolveRuntimeEndpoint();
        return pageActive && contractGeneration === createdGeneration && currentRecordId() === createdId
          && runtime?.endpoint === endpoint && runtime.token === token;
      };
      if (!ownsCreated()) return;
      if (relationFields.length) {
        try {
          const created = persistenceBaseline.value;
          if (!created || created.id !== createdId) throw new Error('已创建记录的读回尚未完成。');
          await refreshWrittenRelations(relationCommands, bindings, {}, previousRelationRows, created.row, created.scope, ownsCreated);
        } catch {
          if (ownsCreated()) pushWarningMessages(['记录已创建，明细尚未读回，请刷新后核对。']);
          return;
        }
        if (!ownsCreated()) return;
      }
      if (writtenMembers.some(name => !relationRowIds(persistenceBaseline.value?.row[name]))) {
        pushWarningMessages(['记录已创建，成员尚未读回，请刷新后核对。']);
        return;
      }
      uni.showToast({ title: '记录已创建', icon: 'success' });
      return;
    }
    if (baseline.policy && baseline.token) {
      const returnedFields = params.return_fields ?? [];
      const result = inspectRecordWriteReceipt(receipt, id, baseline.token, returnedFields);
      if (result.kind === 'invalid') throw new Error('记录保存回执无效。');
      if (result.kind === 'unavailable') {
        retireWrittenRelationDrafts(bindings, returnedFields);
        persistenceRecovery.value = '修改已写入，当前范围已无法读取该记录。';
        persistenceBaseline.value = null;
        records.value = [];
        dataError.value = persistenceRecovery.value;
        pushWarningMessages([persistenceRecovery.value]);
        return;
      }
      const omittedFields = returnedFields.filter(name => !Object.prototype.hasOwnProperty.call(result.row, name));
      retireWrittenRelationDrafts(bindings, [...relationFields, ...omittedFields]);
      const current = contract.value ?? snapshot;
      editedRelationFields.clear();
      editedNativeSelections.clear();
      editedNumericFields.clear();
      editedPlainFields.clear();
      clearTemporalEdits();
      records.value = [result.row];
      persistenceBaseline.value = { ...baseline, row: result.row, token: result.token,
        fields: baseline.fields.filter(name => Object.prototype.hasOwnProperty.call(result.row, name)) };
      contract.value = { ...current, dataContract: { ...asDict(current.dataContract), mainData: result.row } };
      if (result.readbackFields?.length) {
        await loadRecords(endpoint, token, contract.value, false);
        if (!ownsSave()) return;
        const readback = persistenceBaseline.value?.row;
        if (!readback || result.readbackFields.some(name => !Object.prototype.hasOwnProperty.call(readback, name))) {
          persistenceRecovery.value = '修改已写入，部分字段尚未读回，请刷新后核对。';
          pushWarningMessages([persistenceRecovery.value]);
          return;
        }
      }
    } else {
      if (!Array.isArray(receipt.ids) || receipt.ids.length !== 1 || receipt.ids[0] !== id) {
        throw new Error('记录保存回执无效。');
      }
      retireWrittenRelationDrafts(bindings, relationFields);
      await loadRecords(endpoint, token, contract.value ?? snapshot, false);
      if (!ownsSave()) return;
    }
    if (relationFields.length) {
      const saved = persistenceBaseline.value;
      if (!saved || saved.id !== id) throw new Error('保存后的记录尚未读回。');
      await refreshWrittenRelations(relationCommands, bindings, baseline.row, previousRelationRows, saved.row, saved.scope, ownsSave);
      if (!ownsSave()) return;
    }
    if (writtenMembers.some(name => !relationRowIds(persistenceBaseline.value?.row[name]))) {
      persistenceRecovery.value = '修改已写入，成员尚未读回，请刷新后核对。';
      pushWarningMessages([persistenceRecovery.value]);
      return;
    }
    uni.showToast({ title: '记录已保存', icon: 'success' });
  } catch (err) {
    if (!ownsSave()) return;
    const reason = asText(asDict(err).reason_code);
    if (reason && reason === baseline?.policy?.conflictReasonCode) {
      persistenceRecovery.value = baseline.policy.conflictMessage;
    } else if (dispatched && (acknowledged || !asDict(err).code || Number(asDict(err).code) >= 500)) {
      persistenceRecovery.value = operation === 'create'
        ? '创建结果待核对，请先从记录列表确认，避免重复创建。'
        : acknowledged ? '保存已收到回执，请刷新记录后核对写入结果。'
          : '保存结果待核对，请重新加载记录后再试。';
    }
    pushWarningMessages([persistenceRecovery.value || normalizeError(err, '保存失败')]);
  } finally {
    if (generation === commandGeneration) runningActionId.value = '';
  }
}

function retireWrittenRelationDrafts(bindings: readonly RelationBlock[], fields: readonly string[]) {
  const current = contract.value;
  if (!fields.length || !current) return;
  const data = asDict(current.dataContract);
  const rows = { ...asDict(data.relationRows) };
  const original = { ...originalRelationRows.value };
  const membership = new Map(relationMembership.value);
  for (const binding of bindings) {
    if (!fields.includes(binding.fieldCode)) continue;
    delete rows[binding.dataKey];
    delete original[binding.dataKey];
    membership.delete(binding.dataKey);
  }
  originalRelationRows.value = original;
  relationMembership.value = membership;
  contract.value = { ...current, dataContract: { ...data, relationRows: rows } };
}

async function refreshWrittenRelations(
  commands: RelationWriteCommands, bindings: readonly RelationBlock[], before: Dict, beforeRows: Dict,
  after: Dict, scope: Dict, ownsRefresh: () => boolean,
) {
  const runtime = resolveRuntimeEndpoint();
  if (!runtime || !ownsRefresh()) return;
  const entries = Object.entries(commands);
  relationLoadingKey.value = bindings.find(binding => binding.fieldCode === entries[0]?.[0])?.dataKey ?? '';
  try {
    const refreshed = await Promise.all(entries.map(async ([field, operations]) => {
      const binding = bindings.find(item => item.fieldCode === field);
      if (!binding?.readModel) throw new Error('当前契约缺少明细读回权限。');
      const previous = before[field] ?? [];
      const ids = relationWriteReadbackIds(previous, after[field], beforeRows[binding.dataKey], operations);
      const rows = await readOwnedRelationRows(binding, ids, scope, runtime);
      return { binding, rows, membershipChanged: !equalRecordValue(previous, after[field]),
        total: relationRowIds(after[field])!.length };
    }));
    if (!ownsRefresh()) return;
    const current = asDict(contract.value);
    const data = asDict(current.dataContract);
    const rows = { ...asDict(data.relationRows) };
    const originals = { ...originalRelationRows.value };
    const pagination = { ...asDict(data.pagination) };
    for (const { binding, rows: readback, membershipChanged, total } of refreshed) {
      const { dataKey, fieldCode, widgetId } = binding;
      rows[dataKey] = readback;
      originals[dataKey] = readback;
      if (membershipChanged) pagination[dataKey] = {
        ...asDict(pagination[dataKey] || pagination[fieldCode] || pagination[widgetId]),
        total, next_offset: null, nextOffset: null,
      };
    }
    originalRelationRows.value = originals;
    contract.value = { ...current, dataContract: { ...data, relationRows: rows, pagination } };
  } finally {
    if (ownsRefresh()) relationLoadingKey.value = '';
  }
}

async function readOwnedRelationRows(
  binding: Pick<RelationBlock, 'readModel' | 'patchFields'>, ids: number[], scope: Dict,
  runtime: { endpoint: string; token: string },
) {
  if (!ids.length) return [];
  if (!binding.readModel) throw new Error('当前契约缺少明细读取权限。');
  const fields = [...new Set(['id', 'display_name', ...binding.patchFields])];
  const response = await requestIntent(runtime.endpoint, runtime.token, {
    intent: 'api.data', params: { ...scope, ...contractTraceParams(contract.value), op: 'read', model: binding.readModel, ids, fields },
  });
  const loaded = relationRowsAt(asDict(response.data).records);
  const indexed = new Map(loaded.map(row => [relationRowIdentity(row).id, row]));
  if (loaded.length !== ids.length || !ids.every(id => indexed.has(id))) {
    throw new Error('读取结果缺少已确认的明细行。');
  }
  return ids.map(id => indexed.get(id)!);
}

function currentRelationRows(): Dict {
  return asDict(dataContract.value.relationRows);
}

function requestCommandDialog(options: { title: string; content: string; editable?: boolean; placeholderText?: string; confirmText?: string; cancelText?: string }) {
  return new Promise<{ confirmed: boolean; content?: string }>((resolve) => {
    uni.showModal({
      ...options,
      success: (result) => resolve({ confirmed: Boolean(result.confirm), content: result.content }),
      fail: () => resolve({ confirmed: false }),
    });
  });
}

async function prepareCommand(action: ContractAction, ownsCommand: () => boolean): Promise<Dict | null> {
  const message = mobileCommandConfirmation(action.safety, action.presentation, action.intent);
  if (message !== null) {
    const result = await requestCommandDialog({ title: action.label, content: message });
    if (!result.confirmed || !ownsCommand()) return null;
  }
  if (!action.requiredParams.length) return {};
  if (action.requiredParams.some(name => name !== 'reason')) throw new Error('当前动作包含移动端未支持的必填参数');
  const reason = asDict(action.presentation.reason_input);
  const title = asText(reason.title);
  const label = asText(reason.label);
  const help = asText(reason.help);
  const confirmText = asText(reason.submit_label);
  const cancelText = asText(reason.cancel_label);
  if (!title || !label || !help || !confirmText || !cancelText) throw new Error('当前动作缺少契约原因输入声明');
  const result = await requestCommandDialog({ title, content: help, editable: true, placeholderText: label, confirmText, cancelText });
  if (!result.confirmed || !ownsCommand()) return null;
  const value = asText(result.content);
  if (!value) throw new Error('请填写操作原因');
  return { reason: value };
}

function actionTargetModel(action: ContractAction): string {
  const target = action.target;
  return asText(target.model || target.res_model || target.resModel || target.target_model || target.targetModel, modelName.value);
}

function actionExecutionContext(action: ContractAction): Dict {
  const target = action.target;
  const context = {
    ...parseMaybeJsonRecord(target.context || target.contextRaw || target.context_raw),
    ...parseMaybeJsonRecord(action.button.context || action.button.contextRaw || action.button.context_raw),
  };
  const contextRaw = asText(target.context_raw || target.contextRaw || action.button.context_raw || action.button.contextRaw);
  if (contextRaw) context.context_raw = contextRaw;
  return context;
}

function applyResponseUnifiedPagePatch(response: Dict): boolean {
  const patch = readUnifiedPagePatch(response);
  if (!patch) return false;
  applyUnifiedPagePatchV2(patch);
  return true;
}

function showActionResponseFeedback(response: Dict, declaredMessage?: string) {
  const data = asDict(response.data);
  const result = asDict(data.result);
  const effect = asDict(data.effect);
  const warnings = collectResponseWarnings(response);
  if (warnings.length) pushWarningMessages(warnings);
  const warning = firstResponseWarning(response);
  const message = warning || declaredMessage || asText(effect.message || result.message || data.message);
  if (message) uni.showToast({ title: message.slice(0, 48), icon: warning ? 'none' : 'success' });
}

function firstResponseWarning(response: Dict): string {
  return collectResponseWarnings(response)[0] || '';
}

function collectResponseWarnings(response: Dict): string[] {
  const data = asDict(response.data);
  const rows = [
    ...asList(response.warnings),
    ...asList(data.warnings),
    ...asList(data.warning ? [data.warning] : []),
  ];
  return rows
    .map((item) => {
      if (typeof item === 'string') return asText(item);
      const row = asDict(item);
      return asText(row.message || row.title || row.reason_code || row.reasonCode);
    })
    .filter((message, index, all) => message && all.indexOf(message) === index)
    .slice(0, 3);
}

function pushWarningMessages(messages: string[]) {
  const next = [...messages, ...warningMessages.value]
    .filter((message, index, all) => message && all.indexOf(message) === index)
    .slice(0, 4);
  warningMessages.value = next;
  if (warningTimer) clearTimeout(warningTimer);
  warningTimer = setTimeout(() => {
    warningMessages.value = [];
    warningTimer = null;
  }, 8000);
}

function clearWarningMessages() {
  warningMessages.value = [];
  if (warningTimer) {
    clearTimeout(warningTimer);
    warningTimer = null;
  }
}

function normalizeRefreshMode(value: unknown): string {
  const mode = asText(value, 'partial').toLowerCase();
  return ['none', 'partial', 'full'].includes(mode) ? mode : 'partial';
}

function resolveRuntimeEndpoint() {
  const session = readMobileIntentSession(readStorage);
  return sameMobileIntentSession(contractSession, session) ? session : null;
}

function currentRecordId(): number {
  const fromRoute = Number(asText(routeQuery.value.record_id || routeQuery.value.recordId || routeQuery.value.res_id || routeQuery.value.resId));
  if (Number.isFinite(fromRoute) && fromRoute > 0) return fromRoute;
  if (isListSurface.value) return 0;
  const fromRecord = Number(asText(records.value[0]?.id));
  return Number.isFinite(fromRecord) && fromRecord > 0 ? fromRecord : 0;
}

async function applyActionEffect(effect: Dict, action: ContractAction, endpoint: string, token: string) {
  const type = asText(effect.type);
  const target = asDict(effect.target);
  if (type === 'navigate') {
    const kind = asText(target.kind);
    if (kind === 'entry_target') {
      const entry = asDict(target.entry_target);
      const sceneKey = asText(entry.scene_key);
      if (!sceneKey) throw new Error('动作缺少已生效场景入口');
      const record = asDict(entry.record_entry);
      openContractTarget({
        scene_key: sceneKey, view_type: record.view_type,
        record_id: record.record_id, domain_raw: target.domain_raw, context_raw: target.context_raw,
      });
      return;
    }
    if (kind === 'action') {
      const actionId = asText(target.action_id || target.actionId);
      if (actionId) {
        openContractTarget({ action_id: actionId });
        return;
      }
    }
    if (kind === 'record') {
      const model = asText(target.model);
      const recordId = asText(target.id || target.res_id || target.record_id);
      if (model && recordId) {
        const entry = contract.value ? commandEntryAuthority(contract.value, routeQuery.value) : null;
  openContractTarget({
    model, ...entry, view_type: 'form', record_id: recordId,
    context_raw: routeQuery.value.context_raw || routeQuery.value.contextRaw,
  });
        return;
      }
    }
  }
  await applyActionRefreshMode(action.refreshMode, endpoint, token, action);
}

async function applyActionRefreshMode(refreshMode: string, endpoint: string, token: string, action?: ContractAction) {
  const mode = normalizeRefreshMode(refreshMode);
  if (mode === 'none') return;
  if (mode === 'full' || !contract.value) {
    await loadContract();
    return;
  }
  const targetScope = action ? normalizeActionTargetScope(action.targetScope) : '';
  if (targetScope === 'runtime' || targetScope === 'contract') {
    await loadContract();
    return;
  }
  if (targetScope === 'dataSource' || targetScope === 'data_source') {
    await loadRecords(endpoint, token, contract.value, false);
    return;
  }
  const targets = action ? actionRefreshTargets(action) : [];
  if (targets.length && needsFullContractRefresh(targets)) {
    await loadContract();
    return;
  }
  await loadRecords(endpoint, token, contract.value, false);
}

function normalizeActionTargetScope(value: unknown): string {
  const scope = asText(value).replace(/-/g, '_').toLowerCase();
  if (scope === 'datasource') return 'dataSource';
  if (scope === 'data_source') return 'data_source';
  if (scope === 'runtime') return 'runtime';
  if (scope === 'contract' || scope === 'page') return 'contract';
  return scope;
}

function actionRefreshTargets(actionOrMode: ContractAction | string): string[] {
  if (typeof actionOrMode === 'string') return [];
  return Array.from(new Set([...actionOrMode.targetIds, ...actionOrMode.dependencyTargets]));
}

function needsFullContractRefresh(targets: string[]): boolean {
  return targets.some((item) => {
    const target = item.toLowerCase();
    return target === 'page.root'
      || target.startsWith('layout.')
      || target.startsWith('status.')
      || target.startsWith('container.')
      || target.startsWith('btn.')
      || target.startsWith('button.')
      || target.startsWith('relationrows.')
      || target.startsWith('relation_rows.');
  });
}

function openContractTarget(target: Dict) {
  const query: string[] = [];
  const actionId = asText(target.action_id || target.actionId);
  if (actionId) query.push(`action_id=${encodeURIComponent(actionId)}`);
  const menuId = asText(target.menu_id || target.menuId);
  if (menuId) query.push(`menu_id=${encodeURIComponent(menuId)}`);
  const model = asText(target.model || target.res_model || target.resModel || target.target_model || target.targetModel);
  if (model) query.push(`model=${encodeURIComponent(model)}`);
  const viewMode = asText(target.view_mode || target.viewMode);
  const viewType = asText(target.view_type || target.viewType, viewMode.split(',').map((item) => item.trim()).find(Boolean) || '');
  if (viewType) query.push(`view_type=${encodeURIComponent(viewType)}`);
  const recordId = asText(target.record_id || target.recordId || target.res_id || target.resId || target.id);
  if (recordId) query.push(`record_id=${encodeURIComponent(recordId)}`);
  const profile = asText(target.render_profile || target.renderProfile);
  if (profile) query.push(`render_profile=${encodeURIComponent(profile)}`);
  const sceneKey = asText(target.scene_key || target.sceneKey);
  if (sceneKey) query.push(`scene_key=${encodeURIComponent(sceneKey)}`);
  const domainRaw = asText(target.domain_raw || target.domainRaw);
  if (domainRaw) query.push(`domain_raw=${encodeURIComponent(domainRaw)}`);
  const contextRaw = asText(target.context_raw || target.contextRaw);
  if (contextRaw) query.push(`context_raw=${encodeURIComponent(contextRaw)}`);
  if (!query.length) {
    void loadContract();
    return;
  }
  uni.navigateTo({ url: `/pages/contract/index?${query.join('&')}` });
}

function openRecord(record: Dict, selected?: ContractAction) {
  const actions = rowOpenActions.value;
  const action = selected ?? (actions.length === 1 ? actions[0] : undefined);
  if (!pageActive || !isListSurface.value || !action || !actions.includes(action) || !records.value.includes(record)
    || !contract.value || !resolveRuntimeEndpoint()) return;
  const envelope = asDict(contract.value.sceneEnvelope);
  const active = asDict(asDict(contract.value.nativeActionContract).identity);
  const entry = resolveMobileRowOpen(action.target, record, {
    sceneKey: asText(asDict(envelope.identity).key),
    actionId: active.actionId,
    contextRaw: routeQuery.value.context_raw || routeQuery.value.contextRaw,
  });
  if (entry.kind === 'gap') {
    pushWarningMessages([entry.message]);
    return;
  }
  openContractTarget(entry.target);
}

function recordKey(record: Dict): string {
  return asText(record.id, JSON.stringify(record));
}

function structuredFieldLabel(field: ContractWidget, record: Dict, inspect = false) {
  const label = structuredFieldText(field.fieldType, field.fieldCode, field.referenceModelField, record);
  return inspect ? `查看内容（${label}）` : label;
}

function openStructuredInspector(field: ContractWidget, record: Dict) {
  const runtime = resolveRuntimeEndpoint();
  if (!runtime || !pageActive || runningActionId.value || structuredInspector.value || !isBusinessDisplayField(field)
    || !records.value.includes(record) || !canInspectStructuredValue(field.fieldType, record, field.fieldCode)) return;
  const generation = contractGeneration;
  const ownsRead = () => {
    const current = resolveRuntimeEndpoint();
    const live = widgets.value.find(item => item.widgetId === field.widgetId && item.fieldCode === field.fieldCode);
    return pageActive && generation === contractGeneration && current?.endpoint === runtime.endpoint && current.token === runtime.token
      && records.value.includes(record) && Boolean(live && live.fieldType === field.fieldType && isBusinessDisplayField(live));
  };
  try {
    const pages = structuredValuePages(record[field.fieldCode]);
    if (!pages.length) throw new Error('当前值缺少可显示的内容。');
    structuredInspector.value = { label: field.label, pages, page: 0, ownsRead };
  } catch (err) {
    pushWarningMessages([normalizeError(err, '结构化内容无法显示。')]);
  }
}

function closeStructuredInspector() {
  structuredInspector.value = null;
}

function changeStructuredPage(delta: number) {
  const inspector = structuredInspector.value;
  if (!inspector?.ownsRead()) return;
  const page = inspector.page + delta;
  if (page >= 0 && page < inspector.pages.length) structuredInspector.value = { ...inspector, page };
}

function formatFieldValue(field: ContractWidget, value: unknown, record = records.value[0]): string {
  if (field.attachment) return attachmentFieldText(field.fieldType, field.fieldCode, field.filename, record ?? {});
  if (record && isReadonlyStructuredType(field.fieldType)) return structuredFieldLabel(field, record);
  if (field.fieldType === 'boolean' && typeof value === 'boolean') return value ? '是' : '否';
  if (field.fieldType === 'datetime' && !temporalEmpty(value)) {
    const timezone = temporalPolicy(field)?.timezone;
    const parts = timezone && datetimeParts(value, timezone);
    if (parts) return `${parts.date} ${parts.time}`;
    try {
      const wire = temporalWireValue(value, 'datetime');
      if (wire) return `${wire} UTC`;
    } catch {
      return formatValue(value);
    }
  }
  if (field.fieldType === 'many2many') {
    const members = relationRowIds(value);
    if (!members) return '-';
    const count = `${members.length} 位成员`;
    if (isListSurface.value || !isMemberWidget(field) || !members.length) return count;
    const labels = projectedRelationLabels(field);
    const names = members.flatMap(id => labels.has(id) ? [labels.get(id)] : []);
    return names.length ? `${names.join('、')}（${count}）` : count;
  }
  if (field.fieldType === 'many2one') {
    const id = readMany2oneIdentity(value);
    if (!id) return '-';
    return (Array.isArray(value) ? asText(value[1]) : '') || `#${id}`;
  }
  if (field.fieldType === 'selection') return selectionOptionLabel(field.nativeSelection ?? [], value) ?? formatValue(value);
  if (isDictionarySelectionField(field)) return selectionOptionLabel(selectionOptions(field), value) ?? formatValue(value);
  const dictLabel = resolveDictLabel(field, value);
  return dictLabel || formatValue(value);
}

function resolveDictLabel(field: ContractWidget, value: unknown): string {
  const dictData = asDict(asDict(contract.value?.dataContract).dictData);
  const dictKey = asText(field.dictKey, field.fieldCode);
  const rows = asList(dictData[dictKey]);
  const rawValue = Array.isArray(value) ? value[0] : value;
  const rawText = asText(rawValue);
  if (!rawText) return '';
  for (const item of rows) {
    const row = asDict(item);
    const optionValue = asText(row.value || row.key || row.id);
    if (optionValue === rawText) return asText(row.label || row.name || row.display_name);
  }
  return '';
}

function formatValue(value: unknown): string {
  if (Array.isArray(value)) {
    if (value.length >= 2) return asText(value[1], asText(value[0], '-'));
    return value.map((item) => asText(item)).filter(Boolean).join(', ') || '-';
  }
  if (value && typeof value === 'object') {
    const row = asDict(value);
    return asText(row.display_name || row.name || row.label || row.value, '-');
  }
  if (value === false || value === null || value === undefined || value === '') return '-';
  return String(value);
}

onLoad((query) => {
  routeQuery.value = asDict(query);
});

onShow(() => {
  pageActive = true;
  const returning = attachmentPicker.value?.returning;
  void loadContract().finally(() => returning?.resolve());
});
function leavePage() {
  pageActive = false;
  invalidateCommand();
  clearRelationEditor();
  pickerRequestOwner.invalidate();
  relationPicker.value = null;
  closeSelectionEditor();
  closeStructuredInspector();
  closeAttachmentTimeline();
  editedRelationFields.clear();
  editedNativeSelections.clear();
  editedNumericFields.clear();
  editedPlainFields.clear();
  clearTemporalEdits();
  selectionRequestOwner.invalidate();
  openingRelationPicker.value = false;
  activeFieldFlush = null;
  clearScheduledFieldAction();
  pendingFieldActions.clear();
  contractGeneration += 1;
}
onHide(() => {
  const picker = attachmentPicker.value;
  if (picker && !runningActionId.value && !picker.returning) {
    let resolve = () => {};
    const ready = new Promise<void>(done => { resolve = done; });
    picker.returning = { ready, resolve };
  }
  leavePage();
});
onUnload(() => {
  attachmentPicker.value?.returning?.resolve();
  attachmentPicker.value = null;
  clearAttachmentFilePreview();
  leavePage();
});
</script>

<style scoped>
.page {
  min-height: 100vh;
  box-sizing: border-box;
  padding: 34rpx 28rpx 44rpx;
  background: #f4f6f8;
  color: #17202a;
}

.header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20rpx;
  margin-bottom: 24rpx;
}

.kicker {
  color: #5d7188;
  font-size: 23rpx;
  font-weight: 600;
}

.title {
  margin-top: 8rpx;
  color: #17202a;
  font-size: 36rpx;
  font-weight: 700;
  line-height: 1.25;
}

.subtitle {
  margin-top: 8rpx;
  color: #607083;
  font-size: 23rpx;
  line-height: 1.35;
}

.header__action {
  width: 108rpx;
  height: 56rpx;
  margin: 0;
  border-radius: 8rpx;
  background: #ffffff;
  color: #344154;
  font-size: 23rpx;
  line-height: 56rpx;
}

.summary,
.section,
.state {
  border: 1rpx solid #dfe5ec;
  border-radius: 8rpx;
  background: #ffffff;
}

.summary {
  display: flex;
  flex-wrap: wrap;
  margin-bottom: 22rpx;
}

.summary__item {
  flex: 1 1 30%;
  min-width: 0;
  padding: 18rpx 14rpx;
  border-right: 1rpx solid #edf1f5;
  border-bottom: 1rpx solid #edf1f5;
}

.summary__item:nth-child(3n),
.summary__item:last-child {
  border-right: 0;
}

.summary__item:nth-last-child(-n + 2) {
  border-bottom: 0;
}

.summary__label {
  display: block;
  color: #667789;
  font-size: 21rpx;
  line-height: 1.25;
}

.summary__value {
  display: block;
  margin-top: 8rpx;
  color: #17202a;
  font-size: 24rpx;
  font-weight: 600;
  line-height: 1.25;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.readiness-notice {
  display: flex;
  flex-direction: column;
  gap: 8rpx;
  margin-bottom: 20rpx;
  padding: 20rpx 24rpx;
  border: 1rpx solid #cbd6e2;
  border-radius: 10rpx;
  background: #f2f6fa;
  color: #23364b;
  font-size: 25rpx;
  line-height: 1.5;
}

.readiness-notice--success {
  border-color: #b8d8c9;
  background: #edf7f1;
}

.readiness-notice--error {
  border-color: #e7bfbf;
  background: #fff3f3;
}

.readiness-notice__label {
  font-weight: 600;
}

.warning-stack {
  display: flex;
  flex-direction: column;
  gap: 10rpx;
  margin-bottom: 22rpx;
}

.warning-stack__item {
  padding: 16rpx 18rpx;
  border: 1rpx solid #f0d28a;
  border-radius: 8rpx;
  background: #fff8e6;
  color: #7a4d05;
  font-size: 23rpx;
  line-height: 1.35;
}

.state {
  padding: 26rpx 24rpx;
  color: #607083;
  font-size: 25rpx;
}

.state--error {
  color: #9f2f2f;
}

.section {
  margin-top: 22rpx;
  padding: 22rpx;
}

.section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16rpx;
}

.section__title {
  color: #344154;
  font-size: 26rpx;
  font-weight: 700;
}

.section__count {
  color: #667789;
  font-size: 22rpx;
}

.field-list {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.relation-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
  margin-top: 14rpx;
}

.relation-block {
  padding: 16rpx;
  border: 1rpx solid #e1e8ee;
  border-radius: 8rpx;
  background: #f8fafb;
}

.relation-block__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  margin-bottom: 10rpx;
}

.relation-block__head-actions {
  display: flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 10rpx;
}

.relation-block__title,
.relation-block__count,
.relation-block__more,
.relation-block__error {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.relation-block__title {
  color: #17202a;
  font-size: 24rpx;
  font-weight: 700;
}

.relation-block__count {
  flex: 0 0 auto;
  color: #667789;
  font-size: 21rpx;
}

.relation-block__add,
.relation-block__edit {
  flex: 0 0 auto;
  height: 48rpx;
  margin: 0;
  border: 1rpx solid #bdd4ec;
  border-radius: 8rpx;
  background: #f2f8ff;
  color: #1f5f99;
  font-size: 21rpx;
  line-height: 48rpx;
}

.relation-block__add {
  width: 92rpx;
}

.relation-block__edit {
  width: 86rpx;
}

.relation-block__row {
  display: flex;
  align-items: center;
  gap: 12rpx;
  padding: 8rpx 0;
  color: #344154;
  font-size: 22rpx;
  border-top: 1rpx solid #e8edf2;
}

.relation-block__summary {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.relation-block__remove {
  flex: 0 0 auto;
  width: 92rpx;
  height: 48rpx;
  margin: 0;
  border: 1rpx solid #efc6c6;
  border-radius: 8rpx;
  background: #fff7f7;
  color: #a33a3a;
  font-size: 21rpx;
  line-height: 48rpx;
}

.relation-editor {
  margin-top: 16rpx;
  padding: 16rpx;
  border: 1rpx solid #cdd8e4;
  border-radius: 8rpx;
  background: #ffffff;
}

.relation-editor__head,
.relation-editor__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12rpx;
}

.relation-editor__title {
  color: #17202a;
  font-size: 25rpx;
  font-weight: 700;
}

.relation-editor__close,
.relation-editor__cancel,
.relation-editor__save {
  height: 52rpx;
  margin: 0;
  border-radius: 8rpx;
  font-size: 22rpx;
  line-height: 52rpx;
}

.relation-editor__close,
.relation-editor__cancel {
  width: 104rpx;
  border: 1rpx solid #d8e0e8;
  background: #ffffff;
  color: #344154;
}

.relation-editor__save {
  width: 148rpx;
  border: 1rpx solid #1f5f99;
  background: #1f5f99;
  color: #ffffff;
}

.relation-editor__body {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
  margin: 16rpx 0;
}

.relation-editor__field {
  display: flex;
  align-items: center;
  gap: 14rpx;
}

.relation-editor__label {
  flex: 0 0 170rpx;
  min-width: 0;
  color: #5d7188;
  font-size: 22rpx;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.relation-editor__input {
  flex: 1;
  min-width: 0;
  height: 58rpx;
  box-sizing: border-box;
  padding: 0 14rpx;
  border: 1rpx solid #d8e0e8;
  border-radius: 8rpx;
  background: #ffffff;
  color: #17202a;
  font-size: 23rpx;
}

.relation-block__more {
  padding-top: 8rpx;
  color: #667789;
  font-size: 21rpx;
  border-top: 1rpx solid #e8edf2;
}

.relation-block__more--button {
  width: 100%;
  margin: 0;
  padding: 8rpx 0 0;
  border: 0;
  border-top: 1rpx solid #e8edf2;
  border-radius: 0;
  background: transparent;
  color: #1f5f99;
  font-size: 21rpx;
  line-height: 1.4;
  text-align: left;
}

.relation-block__more--button[disabled] {
  color: #8b9aac;
}

.relation-block__error {
  padding-top: 8rpx;
  color: #b42318;
  font-size: 21rpx;
}

.field-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18rpx;
  padding: 18rpx 16rpx;
  border: 1rpx solid #e6ebf1;
  border-radius: 8rpx;
  background: #fbfcfd;
}

.field-row__main {
  min-width: 0;
}

.field-row__label,
.field-row__code {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field-row__label {
  color: #17202a;
  font-size: 26rpx;
  font-weight: 600;
  line-height: 1.25;
}

.field-row__code {
  margin-top: 6rpx;
  color: #667789;
  font-size: 21rpx;
  line-height: 1.25;
}

.field-row__meta {
  flex: 0 0 auto;
  max-width: 220rpx;
  color: #3d6f6a;
  font-size: 21rpx;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field-row--value {
  align-items: flex-start;
}

.field-row__value {
  flex: 1;
  min-width: 0;
  color: #17202a;
  font-size: 24rpx;
  line-height: 1.35;
  text-align: right;
  word-break: break-word;
}

.structured-value {
  display: block;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font-family: monospace;
  font-size: 23rpx;
}

.field-row__editor {
  min-width: 0;
}

.field-row__input {
  flex: 1;
  min-width: 180rpx;
  height: 56rpx;
  padding: 0 14rpx;
  border: 1rpx solid #cfd8e3;
  border-radius: 8rpx;
  background: #fff;
  color: #17202a;
  font-size: 24rpx;
  line-height: 56rpx;
  text-align: right;
}

.field-row__input.field-row__textarea,
.relation-editor__input.field-row__textarea {
  min-height: 112rpx;
  height: 140rpx;
  line-height: 1.45;
  white-space: pre-wrap;
}

.field-row__picker {
  min-width: 180rpx;
  max-width: 320rpx;
  height: 56rpx;
  padding: 0 14rpx;
  border: 1rpx solid #cfd8e3;
  border-radius: 8rpx;
  background: #fff;
  color: #17202a;
  font-size: 24rpx;
  line-height: 56rpx;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.field-row__datetime {
  display: flex;
  flex: 0 0 auto;
  gap: 8rpx;
  justify-content: flex-end;
}

.field-row__remote {
  display: flex;
  flex: 1;
  min-width: 0;
  gap: 8rpx;
  justify-content: flex-end;
}

.field-row__search {
  flex: 1 1 120rpx;
  min-width: 110rpx;
  max-width: 180rpx;
  height: 56rpx;
  padding: 0 12rpx;
  border: 1rpx solid #cfd8e3;
  border-radius: 8rpx;
  background: #fff;
  color: #17202a;
  font-size: 23rpx;
  line-height: 56rpx;
}

.field-row__picker--remote {
  min-width: 150rpx;
  max-width: 190rpx;
}

.field-row__picker--datetime {
  min-width: 170rpx;
  max-width: 190rpx;
}

.field-row__picker--time {
  min-width: 120rpx;
  max-width: 130rpx;
}

.field-row__load {
  flex: 0 0 auto;
  min-width: 150rpx;
  height: 56rpx;
  padding: 0 16rpx;
  border: 1rpx solid #cfd8e3;
  border-radius: 8rpx;
  background: #fff;
  color: #245f9e;
  font-size: 23rpx;
  line-height: 56rpx;
}

.empty {
  color: #667789;
  font-size: 24rpx;
}

.empty--error {
  color: #9f2f2f;
}

.record-list {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
}

.record-card {
  padding: 18rpx 16rpx;
  border: 1rpx solid #e6ebf1;
  border-radius: 8rpx;
  background: #fbfcfd;
}

.record-row {
  display: flex;
  align-items: flex-start;
  gap: 18rpx;
  padding: 8rpx 0;
}

.record-row:first-child {
  padding-top: 0;
}

.record-row:last-child {
  padding-bottom: 0;
}

.record-row__label {
  flex: 0 0 168rpx;
  color: #667789;
  font-size: 22rpx;
  line-height: 1.35;
}

.record-row__value {
  flex: 1;
  min-width: 0;
  color: #17202a;
  font-size: 25rpx;
  line-height: 1.35;
  word-break: break-word;
}

.load-more {
  height: 66rpx;
  margin-top: 4rpx;
  border-radius: 8rpx;
  background: #ffffff;
  color: #1f3a5f;
  border: 1rpx solid #cbd6e2;
  font-size: 24rpx;
  line-height: 66rpx;
}

.action-list {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}

.action-item__reason {
  display: block;
  padding: 4rpx 12rpx;
  color: #465568;
  font-size: 24rpx;
  line-height: 1.45;
}

.action {
  height: 68rpx;
  border-radius: 8rpx;
  background: #1f3a5f;
  color: #ffffff;
  font-size: 23rpx;
  line-height: 68rpx;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.action--disabled {
  background: #8a98a8;
  color: #eef2f6;
}
</style>
