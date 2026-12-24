<template>
  <div v-if="field.type === 'many2many'" class="relation-editor">
    <div
      v-if="isAttachmentField(field)"
      class="relation-attachment-editor"
      data-semantic-component="RelationAttachmentEditor"
      :data-control-state="field.readonly ? 'readonly' : 'editable'"
    >
      <header class="relation-attachment-heading">
        <strong>单据附件</strong>
        <span>随当前单据保存的资料</span>
      </header>
      <div v-if="attachmentOptions.length" class="attachment-list">
        <div
          v-for="att in attachmentOptions"
          :key="`${field.name}-att-${att.id}`"
          class="attachment-item"
        >
          <ScIcon name="file-text" :size="16" />
          <span class="attachment-name" :title="attachmentDisplayName(att)">{{ attachmentDisplayName(att) }}</span>
          <ScButton variant="ghost" size="small" @click="downloadAttachment(att)">下载</ScButton>
          <ScButton
            v-if="!field.readonly"
            variant="ghost"
            size="small"
            :disabled="adapter.busy"
            :aria-label="`解除关联${att.label}`"
            @click="unlinkDisplayedAttachment(field.name, att.id)"
          >解除关联</ScButton>
        </div>
      </div>
      <ScInlineState
        v-else-if="field.readonly"
        class="attachment-empty"
        state="empty"
        label="暂无附件"
      />
      <ScFileField
        v-if="!field.readonly && attachmentUpload?.canUpload()"
        :key="uploadTick"
        class="attachment-upload"
        :disabled="adapter.busy || attachmentUploading"
        :multiple="true"
        choose-label="上传附件"
        empty-label="未选择文件"
        @change="handleAttachmentUpload(field, $event)"
      />
      <ScInlineState
        v-if="attachmentError"
        class="attachment-error"
        state="error"
        :label="attachmentError"
      />
    </div>
    <ProfessionalManyToManySelect
      v-else
      :field="field"
      :adapter="adapter"
    />
  </div>
  <div v-else-if="field.type === 'one2many'" class="relation-editor">
    <div v-if="field.readonly" class="o2m-readonly" data-readonly-relation>
      <header v-if="!field.hideLabel || one2manyRows.length" class="o2m-toolbar o2m-toolbar--readonly" data-detail-collection-heading>
        <span v-if="!field.hideLabel" class="o2m-title" data-detail-collection-title>{{ field.label }}</span>
        <span v-if="one2manyRows.length" class="o2m-count" data-detail-collection-count>共 {{ one2manyRows.length }} 条</span>
      </header>
      <div v-if="one2manyRows.length && !adapter.isOne2manyHydrating(field.name)" class="o2m-readonly-table">
        <div class="o2m-table-scroll" data-detail-collection-content="desktop-table">
          <ScTable
            :data="o2mTableData"
            :columns="readonlyO2mTableColumns"
            row-key="id"
            size="small"
            :hover="true"
            :stripe="false"
            appearance="relation-detail"
            :label="`${field.label}明细列表`"
          >
            <template
              v-for="column in displayOne2manyColumns"
              :key="`readonly-cell-${column.name}`"
              #[column.name]="{ row }"
            >
              <NativeWeightedRelationDisplay
                v-if="column.widget === 'analytic_distribution' || column.widgetSemantics?.kind === 'weighted_relation'"
                :declaration="column.widgetSemantics" :value="row._row.values[column.name]" :context="adapter.readContext"
              />
              <NativeColorPicker
                v-else-if="column.widget === 'color_picker'"
                :value="row._row.values[column.name]"
                :label="column.label"
                readonly
              />
              <ScPopover
                v-else-if="readonlyCellCanExpand(column, row[column.name])"
                trigger="click"
                placement="bottom-left"
                overlay-class-name="o2m-readonly-overlay"
              >
                <span class="o2m-readonly-full-value">{{ readonlyCellValue(row[column.name]) }}</span>
                <template #trigger>
                  <ScButton
                    type="button"
                    class="o2m-readonly-value-trigger"
                    appearance="structured-content"
                    variant="ghost"
                    size="small"
                    :title="readonlyCellValue(row[column.name])"
                    :aria-label="`查看完整${column.label}：${readonlyCellValue(row[column.name])}`"
                  >{{ readonlyCellValue(row[column.name]) }}</ScButton>
                </template>
              </ScPopover>
              <span v-else class="o2m-readonly-cell-value" :title="readonlyCellValue(row[column.name])">
                {{ readonlyCellValue(row[column.name]) }}
              </span>
            </template>
            <template #_action="{ row }">
            <ScButton
              v-if="adapter.one2manyCanOpenRow(field.name, row._row)"
              class="o2m-row-open"
              type="button"
              variant="ghost"
              size="small"
              :aria-label="`打开${adapter.one2manyRowLabel(field.name, row._row)}`"
              :disabled="adapter.busy"
              @click="adapter.openOne2manyRow(field.name, row._row)"
            >打开</ScButton>
            </template>
          </ScTable>
        </div>
      </div>
      <div v-if="one2manyRows.length && !adapter.isOne2manyHydrating(field.name)" class="o2m-readonly-list" data-detail-collection-content="mobile-cards">
        <article
          v-for="(row, rowIndex) in paginatedOne2manyRows"
          :key="row.key"
          class="o2m-readonly-row"
        >
            <ScButton
              v-if="adapter.one2manyCanOpenRow(field.name, row)"
              class="o2m-row-open"
              type="button"
              variant="ghost"
              size="small"
              :aria-label="`打开${adapter.one2manyRowLabel(field.name, row)}`"
              :disabled="adapter.busy"
              @click="adapter.openOne2manyRow(field.name, row)"
            >打开</ScButton>
          <p class="o2m-readonly-state">
            第 {{ (one2manyPage - 1) * (one2manyPageSize || 1) + rowIndex + 1 }} 条
          </p>
          <dl class="o2m-readonly-facts">
            <div
              v-for="column in readonlyMobilePrimaryColumns"
              :key="`${row.key}-readonly-${column.name}`"
              class="o2m-readonly-fact"
            >
              <dt>{{ column.label }}</dt>
              <dd :title="readonlyOne2manyValue(row, column) || FIELD_VALUE_EMPTY_TEXT">
                <NativeWeightedRelationDisplay
                  v-if="column.widget === 'analytic_distribution' || column.widgetSemantics?.kind === 'weighted_relation'"
                  :declaration="column.widgetSemantics" :value="row.values[column.name]" :context="adapter.readContext"
                />
                <template v-else>{{ readonlyOne2manyValue(row, column) || FIELD_VALUE_EMPTY_TEXT }}</template>
              </dd>
            </div>
          </dl>
          <ScDisclosure
            v-if="readonlyMobileAdditionalColumns.length"
            class="o2m-readonly-additional"
            :title="`查看其余 ${readonlyMobileAdditionalColumns.length} 项信息`"
          >
            <dl class="o2m-readonly-facts o2m-readonly-facts--additional">
              <div
                v-for="column in readonlyMobileAdditionalColumns"
                :key="`${row.key}-readonly-additional-${column.name}`"
                class="o2m-readonly-fact"
              >
                <dt>{{ column.label }}</dt>
                <dd :title="readonlyOne2manyValue(row, column) || FIELD_VALUE_EMPTY_TEXT">
                <NativeWeightedRelationDisplay
                  v-if="column.widget === 'analytic_distribution' || column.widgetSemantics?.kind === 'weighted_relation'"
                  :declaration="column.widgetSemantics" :value="row.values[column.name]" :context="adapter.readContext"
                />
                <template v-else>{{ readonlyOne2manyValue(row, column) || FIELD_VALUE_EMPTY_TEXT }}</template>
              </dd>
              </div>
            </dl>
          </ScDisclosure>
        </article>
      </div>
      <ScInlineState
        v-else-if="adapter.isOne2manyHydrating(field.name)"
        class="relation-readonly-loading"
        state="loading"
        label="正在加载关系记录"
        data-readonly-relation-loading
      />
      <ScEmptyState v-else class="relation-readonly-empty" density="compact" title="暂无可展示记录" :heading-level="4" data-readonly-relation-empty />
    </div>
    <div v-else-if="adapter.isOne2manyHydrating(field.name)" class="o2m-card">
      <header v-if="!field.hideLabel" class="o2m-toolbar" data-detail-collection-heading>
        <span class="o2m-title" data-detail-collection-title>{{ field.label }}</span>
      </header>
      <ScInlineState state="loading" label="正在加载关系记录" />
    </div>
        <template v-else>
    <div class="o2m-card">
      <header class="o2m-toolbar" data-detail-collection-heading>
        <span v-if="!field.hideLabel" class="o2m-title" data-detail-collection-title>{{ field.label }}</span>
        <span v-if="adapter.visibleOne2manyRows(field.name).length" class="o2m-count" data-detail-collection-count>共 {{ adapter.visibleOne2manyRows(field.name).length }} 条</span>
        <span v-if="adapter.one2manySummary(field.name)" class="o2m-summary" data-detail-collection-summary>{{ adapter.one2manySummary(field.name) }}</span>
        <span class="o2m-spacer" />
        <span class="o2m-actions" data-detail-collection-actions><slot name="collection-actions" /></span>
        <template v-if="adapter.one2manyCanCreate(field.name) && sectionCreateControls.length">
          <ScButton
            v-for="control in sectionCreateControls"
            :key="control.key"
            type="button"
            variant="ghost"
            size="small"
            :disabled="adapter.busy"
            @click="adapter.addOne2manyRow(field.name, control.key)"
          >{{ control.label }}</ScButton>
        </template>
        <ScButton
          v-else-if="adapter.one2manyCanCreate(field.name)"
          class="o2m-create"
          type="button"
          variant="primary"
          size="small"
          :disabled="adapter.busy"
          @click="adapter.addOne2manyRow(field.name)"
        >
          {{ adapter.one2manyCreateLabel(field.name, field.label) }}
        </ScButton>
      </header>

      <div
        v-if="displayOne2manyColumns.length && adapter.visibleOne2manyRows(field.name).length"
        class="o2m-table-scroll"
        data-detail-collection-content="desktop-table"
      >
        <ScTable
          :data="o2mTableData"
          :columns="o2mTableColumns"
          row-key="id"
          size="small"
          :hover="true"
          :stripe="false"
          :foot-data="o2mTableFootData"
          :rowspan-and-colspan="one2manySectionCellSpan"
          appearance="relation-detail"
          label="明细列表"
        >
          <template #_state="{ row }">
            <div class="o2m-state-cell">
              <span class="o2m-state-badge">{{ row._stateLabel }}</span>
              <ScInlineState
                v-for="message in row._messages"
                :key="`${row._key}-${message.state}-${message.label}`"
                class="o2m-row-message"
                :state="message.state"
                :label="message.label"
              />
            </div>
          </template>
          <template
            v-for="column in displayOne2manyColumns"
            :key="`cell-${column.name}`"
            #[column.name]="{ row }"
          >
            <One2ManyCellEditor
              v-if="!one2manySectionColumn(row._row) || column.name === one2manySectionColumn(row._row)"
              :adapter="adapter"
              :field-name="field.name"
              :row-key="row._key"
              :row-display-type="row._row.values.display_type"
              :column="adapter.one2manyEffectiveColumn(field.name, row._row, column)"
              :value="row._row.values[column.name]"
              :amount="isO2mAmountColumn(column)"
              :error="one2manyCellError(field.name, row._key, column.name)"
              :relation-error="one2manyRelationError(field.name, row._key, column.name)"
              :control-id="one2manyCellControlId(field.name, row._key, column.name)"
              :error-id="one2manyCellErrorId(field.name, row._key, column.name)"
              :validation-target="one2manyValidationTarget(field.name, row._key, column.name)"
              :relation-options="one2manyRelationOptions(field.name, row._key, column)"
              :relation-loading="one2manyRelationIsLoading(field.name, row._key, column.name)"
              :relation-empty-text="one2manyRelationEmptyText(field.name, row._key, column)"
              :relation-placeholder="one2manyRelationPlaceholder(field.name, row._key, column)"
              :relation-query-diagnostic="one2manyRelationDiagnostic(field.name, row._key, column.name)"
              @update="adapter.setOne2manyRowField(field.name, row._key, column, $event)"
              @search="scheduleOne2manyRelationSearch(field.name, row._key, column, $event)"
              @popup-change="handleOne2manyRelationPopup(field.name, row._key, column, $event)"
              @retry="retryOne2manyRelationOptions(field.name, row._key, column)"
            />
          </template>
          <template #_action="{ row }">
            <ScButton
              v-if="adapter.one2manyCanOpenRow(field.name, row._row)"
              class="o2m-row-open"
              type="button"
              variant="ghost"
              size="small"
              :aria-label="`打开${adapter.one2manyRowLabel(field.name, row._row)}`"
              :disabled="adapter.busy"
              @click="adapter.openOne2manyRow(field.name, row._row)"
            >打开</ScButton>
            <ScButton
              v-if="adapter.one2manyCanUnlink(field.name)"
              class="o2m-row-remove"
              type="button"
              variant="danger"
              size="small"
              :aria-label="`${one2manyRowRemovalLabel(row._row)}${adapter.one2manyRowLabel(field.name, row._row)}`"
              :disabled="adapter.busy"
              @click="adapter.removeOne2manyRow(field.name, row._key)"
            >{{ one2manyRowRemovalLabel(row._row) }}</ScButton>
          </template>
        </ScTable>
      </div>

      <div
        v-if="displayOne2manyColumns.length && adapter.visibleOne2manyRows(field.name).length"
        class="o2m-mobile-list"
        data-detail-collection-content="mobile-cards"
      >
        <article
          v-for="row in paginatedOne2manyRows"
          :key="`mobile-${row.key}`"
          class="o2m-mobile-row"
          data-o2m-row
          :data-o2m-row-key="row.key"
        >
          <header class="o2m-mobile-row-header">
            <strong class="o2m-mobile-row-identity" :title="adapter.one2manyRowLabel(field.name, row)">{{ adapter.one2manyRowLabel(field.name, row) }}</strong>
            <span class="o2m-state-badge">行变更：{{ adapter.one2manyRowStateLabel(row) }}</span>
            <span v-if="o2mRowHasMessages(row)" class="o2m-mobile-row-status">需要检查</span>
            <ScButton
              v-if="adapter.one2manyCanOpenRow(field.name, row)"
              class="o2m-row-open"
              type="button"
              variant="ghost"
              size="small"
              :aria-label="`打开${adapter.one2manyRowLabel(field.name, row)}`"
              :disabled="adapter.busy"
              @click="adapter.openOne2manyRow(field.name, row)"
            >打开</ScButton>
            <ScButton
              v-if="adapter.one2manyCanUnlink(field.name)"
              type="button"
              variant="danger"
              size="small"
              :aria-label="`${one2manyRowRemovalLabel(row)}${adapter.one2manyRowLabel(field.name, row)}`"
              :disabled="adapter.busy"
              @click="adapter.removeOne2manyRow(field.name, row.key)"
            >{{ one2manyRowRemovalLabel(row) }}</ScButton>
          </header>
          <div class="o2m-mobile-fields">
            <label
              v-for="column in one2manySectionColumns(row)"
              :key="`${row.key}-mobile-${column.name}`"
              class="o2m-mobile-field"
              :for="one2manyCellControlId(field.name, row.key, column.name, 'mobile')"
              :data-validation-target="one2manyValidationTarget(field.name, row.key, column.name)"
            >
              <span class="o2m-mobile-label">
                {{ column.label }}<span v-if="column.required" class="required">*</span>
              </span>
              <One2ManyCellEditor
                :adapter="adapter"
                :field-name="field.name"
                :row-key="row.key"
                :row-display-type="row.values.display_type"
                :column="adapter.one2manyEffectiveColumn(field.name, row, column)"
                :value="row.values[column.name]"
                :amount="isO2mAmountColumn(column)"
                :error="one2manyCellError(field.name, row.key, column.name)"
                :relation-error="one2manyRelationError(field.name, row.key, column.name)"
                :control-id="one2manyCellControlId(field.name, row.key, column.name, 'mobile')"
                :error-id="one2manyCellErrorId(field.name, row.key, column.name, 'mobile')"
                :validation-target="one2manyValidationTarget(field.name, row.key, column.name)"
                :relation-options="one2manyRelationOptions(field.name, row.key, column)"
                :relation-loading="one2manyRelationIsLoading(field.name, row.key, column.name)"
                :relation-empty-text="one2manyRelationEmptyText(field.name, row.key, column)"
                :relation-placeholder="one2manyRelationPlaceholder(field.name, row.key, column)"
                :relation-query-diagnostic="one2manyRelationDiagnostic(field.name, row.key, column.name)"
                show-readonly-reason
                @update="adapter.setOne2manyRowField(field.name, row.key, column, $event)"
                @search="scheduleOne2manyRelationSearch(field.name, row.key, column, $event)"
                @popup-change="handleOne2manyRelationPopup(field.name, row.key, column, $event)"
                @retry="retryOne2manyRelationOptions(field.name, row.key, column)"
              />
            </label>
          </div>
          <div v-if="o2mRowMessages(row).length" class="o2m-mobile-messages">
            <ScInlineState
              v-for="message in o2mRowMessages(row)"
              :key="`${row.key}-mobile-${message.state}-${message.label}`"
              :state="message.state"
              :label="message.label"
            />
          </div>
        </article>
      </div>

      <ScEmptyState
        v-else-if="displayOne2manyColumns.length"
        class="o2m-empty"
        density="compact"
        :title="`暂无明细，可使用「${adapter.one2manyCreateLabel(field.name, field.label)}」新增`"
        :heading-level="4"
        data-o2m-empty
        data-detail-collection-content="empty"
      />

      <div v-if="adapter.removedOne2manyRows(field.name).length" class="o2m-removed">
        <ScInlineState
          class="meta"
          state="info"
          :label="adapter.one2manyRemovalLabels(field.name, adapter.removedOne2manyRows(field.name).length).removedSummary"
        />
        <div class="chips">
          <ScButton
            v-for="row in adapter.removedOne2manyRows(field.name)"
            :key="`rm-${row.key}`"
            class="o2m-row-restore"
            type="button"
            variant="ghost"
            size="small"
            :disabled="adapter.busy"
            @click="adapter.restoreOne2manyRow(field.name, row.key)"
          >
            {{ adapter.one2manyRemovalLabels(field.name).restore }} · {{ adapter.one2manyRowLabel(field.name, row) }} · {{ adapter.one2manyRemovalLabels(field.name).pendingRemoval }}
          </ScButton>
        </div>
      </div>
    </div>
    </template>
    <nav v-if="one2manyPageCount > 1" class="o2m-pagination" aria-label="明细分页" data-detail-collection-pagination>
      <ScButton type="button" class="o2m-page-action" variant="ghost" size="small" :disabled="one2manyPage <= 1" @click="one2manyPage -= 1">上一页</ScButton>
      <span>第 {{ one2manyPage }} / {{ one2manyPageCount }} 页</span>
      <ScButton type="button" class="o2m-page-action" variant="ghost" size="small" :disabled="one2manyPage >= one2manyPageCount" @click="one2manyPage += 1">下一页</ScButton>
    </nav>
  </div>
  <ScInput
  v-else-if="field.type !== 'many2many' && field.type !== 'one2many'"
    :model-value="adapter.inputFieldValue(field.name)"
    :type="adapter.fieldInputType(field.type)"
    :placeholder="adapter.inputPlaceholder(field.label)"
    @update:model-value="adapter.setTextField(field.name, $event)"
  />
</template>

<script setup lang="ts">
import { computed, inject, onBeforeUnmount, ref, watch } from 'vue';
import { businessRowErrorKey } from '../../app/businessValidationError';
import { currentContextEpoch } from '../../app/contextEpoch';
import { FIELD_VALUE_EMPTY_TEXT } from '../../utils/fieldSemantics';
import type { FormSectionFieldSchema } from './formSection.types';
import ScButton from '../design-system/ScButton.vue';
import ScDisclosure from '../design-system/ScDisclosure.vue';
import ScEmptyState from '../design-system/ScEmptyState.vue';
import ScFileField from '../design-system/ScFileField.vue';
import ScIcon from '../design-system/ScIcon.vue';
import ScInput from '../design-system/ScInput.vue';
import ScInlineState from '../design-system/ScInlineState.vue';
import ScPopover from '../design-system/ScPopover.vue';
import ScTable from '../design-system/ScTable.vue';
import ProfessionalManyToManySelect from '../professional-fields/ProfessionalManyToManySelect.vue';
import NativeColorPicker from './NativeColorPicker.vue';
import NativeWeightedRelationDisplay from './NativeWeightedRelationDisplay.vue';
import One2ManyCellEditor from './One2ManyCellEditor.vue';
import {
  createOne2manyRelationPopupAuthority,
  createOne2manyRelationRequestAuthority,
  isExplicitOne2manyRelationPopupClose,
  isExplicitOne2manyRelationPopupOpen,
  preserveSelectedOne2manyRelationOption,
  selectedOne2manyRelationOption,
} from './one2manyRelationQuery';
import { downloadFile, fileToBase64 } from '../../api/files';
import { nativeFormAttachmentUpload } from '../../pages/contractForm/nativeAttachmentUpload';
import { one2manyCreateControls } from '../../pages/contractForm/one2manyUtils';
import { mergeUploadedAttachmentIds } from './attachmentRelationMerge';
import { readRecord } from '../../api/data';
import type { RelationFieldColumn, RelationFieldRow, X2ManyRelationRendererProps } from './relationField.types';
import {
  detailCollectionAggregateColumn,
  detailCollectionColumnPresentation,
  detailCollectionMobileColumnSplit,
} from '../professional-fields/professionalDetailCollectionModel';
import {
  detailCollectionPageCount,
  paginateDetailCollectionRows,
  resolveDetailCollectionPageSize,
} from './detailCollectionPagination';

const props = defineProps<X2ManyRelationRendererProps>();
const one2manyPage = ref(1);
// P0 契约声明：主从关系明细集合每页记录数来自 relation_entry.page_size。
// 前端只消费声明值；缺失或非法即 ContractGapError 停机，回声明层要结果，
// 不再用硬编码 20 决定实际可见记录集合（消除第二套参数来源）。
// 非 one2many 集合不参与分页，声明不适用（null），而非补一个默认值。
const one2manyPageSize = computed<number | null>(() => resolveDetailCollectionPageSize(
  props.field.one2manyPageSize,
  { name: props.field.name, type: props.field.type },
));
const displayOne2manyColumns = computed(() => (
  props.adapter.one2manyVisibleColumns?.(props.field.name)
  || props.adapter.one2manyColumns(props.field.name)
));
const sectionTextColumn = computed(() => displayOne2manyColumns.value.find(column => column.widget === 'section_and_note_text'));
const sectionCreateControls = computed(() => sectionTextColumn.value
  ? one2manyCreateControls((props.field.descriptor as { subview?: unknown } | undefined)?.subview)
  : []);

function one2manySectionColumn(row: RelationFieldRow | undefined) {
  const kind = row?.values.display_type;
  return kind === 'line_section' || kind === 'line_note' ? sectionTextColumn.value?.name : undefined;
}

function one2manySectionColumns(row: RelationFieldRow) {
  const name = one2manySectionColumn(row);
  return name ? displayOne2manyColumns.value.filter(column => column.name === name) : displayOne2manyColumns.value;
}

function one2manySectionCellSpan({ row, col }: { row: Record<string, unknown>; col: { colKey?: string } }) {
  const name = one2manySectionColumn(row._row as RelationFieldRow | undefined);
  if (!name || col.colKey !== name) return { rowspan: 1, colspan: 1 };
  const index = displayOne2manyColumns.value.findIndex(column => column.name === name);
  return { rowspan: 1, colspan: displayOne2manyColumns.value.length - index };
}
const one2manyRows = computed(() => {
  if (props.field.type !== 'one2many') return [];
  // The declared visible set is authoritative.  Presentation must not drop a
  // declared-visible record because every visible column happens to be empty
  // (a legitimate blank value is still a declared row).  The adapter already
  // excludes contract-invisible/removed rows.
  return props.adapter.visibleOne2manyRows(props.field.name);
});
const one2manyPageCount = computed(() => detailCollectionPageCount(
  one2manyRows.value.length,
  one2manyPageSize.value,
));
const paginatedOne2manyRows = computed(() => paginateDetailCollectionRows(
  one2manyRows.value,
  one2manyPage.value,
  one2manyPageSize.value,
));
const readonlyMobileColumns = computed(() => detailCollectionMobileColumnSplit(
  displayOne2manyColumns.value,
));
const readonlyMobilePrimaryColumns = computed(() => readonlyMobileColumns.value.primary);
const readonlyMobileAdditionalColumns = computed(() => readonlyMobileColumns.value.additional);
watch(one2manyPageCount, (count) => {
  if (one2manyPage.value > count) one2manyPage.value = count;
});


function isO2mAmountColumn(column: RelationFieldColumn) {
  return String(column.ttype).toLowerCase() === 'monetary';
}

function one2manyRowRemovalLabel(row: RelationFieldRow) {
  const labels = props.adapter.one2manyRemovalLabels(props.field.name);
  const recordId = Number(row.id || 0);
  return row.isNew === true || !Number.isFinite(recordId) || recordId <= 0
    ? labels.cancelCreate
    : labels.remove;
}

function readonlyCellValue(value: unknown) {
  const text = String(value ?? '').trim();
  return text || FIELD_VALUE_EMPTY_TEXT;
}

function readonlyCellCanExpand(column: RelationFieldColumn, value: unknown) {
  const type = String(column.ttype || '').trim().toLowerCase();
  return readonlyCellValue(value) !== FIELD_VALUE_EMPTY_TEXT
    && ['char', 'text', 'many2one', 'selection'].includes(type);
}


// ===== TDesign Table 列定义与行数据 =====
const o2mTableColumns = computed(() => {
  const fieldColumns = displayOne2manyColumns.value.map((column, columnIndex) => ({
    colKey: column.name,
    title: column.label,
    ...detailCollectionColumnPresentation(column, columnIndex, false),
  }));
  return [
    { colKey: '_state', title: '行变更', width: 90, fixed: 'left' },
    ...fieldColumns,
    { colKey: '_action', title: '操作', width: 80, fixed: 'right' },
  ];
});
const readonlyO2mTableColumns = computed(() => {
  return [
    ...displayOne2manyColumns.value.map((column, columnIndex) => ({
      colKey: column.name,
      title: column.label,
      ...detailCollectionColumnPresentation(column, columnIndex, true),
    })),
    ...(one2manyRows.value.some(row => props.adapter.one2manyCanOpenRow(props.field.name, row))
      ? [{ colKey: '_action', title: '操作', width: 80, fixed: 'right' }] : []),
  ];
});

const o2mTableData = computed(() => paginatedOne2manyRows.value.map((row) => {
  const rowData: Record<string, unknown> = {
    id: String(row.key),
    _row: row,
    _key: row.key,
    _stateLabel: props.adapter.one2manyRowStateLabel(row),
    _hasMessages: o2mRowHasMessages(row),
    _messages: o2mRowMessages(row),
  };
  // 展开字段值到行对象，供 TDesign Table 普通列渲染
  const columns = displayOne2manyColumns.value;
  columns.forEach((column) => {
    rowData[column.name] = props.adapter.one2manyColumnDisplayValue(
      props.adapter.one2manyEffectiveColumn(props.field.name, row, column),
      row.values[column.name],
    );
  });
  return rowData;
}));

function readonlyOne2manyValue(row: RelationFieldRow, column: RelationFieldColumn) {
  return props.adapter.one2manyColumnDisplayValue(
    props.adapter.one2manyEffectiveColumn(props.field.name, row, column),
    row.values[column.name],
  );
}

const o2mRelationOptionMap = ref<Record<string, Array<{ value: number; label: string }>>>({});
const o2mRelationLoading = ref<Record<string, boolean>>({});
const o2mRelationErrors = ref<Record<string, string>>({});
const o2mRelationSearchMap = ref<Record<string, string>>({});
const o2mRelationDiagnostics = ref<Record<string, string>>({});
const relationPopupAuthority = createOne2manyRelationPopupAuthority();
const relationQueryAuthority = createOne2manyRelationRequestAuthority();
const relationQueryTimers: Record<string, ReturnType<typeof setTimeout>> = {};
const relationCloseTimers: Record<string, ReturnType<typeof setTimeout>> = {};
const relationActiveRequestRevisions: Record<string, number> = {};
const relationStartedSessions = new Set<string>();
const relationClosedSessions = new Set<string>();

function invalidateAllOne2manyRelationQueries() {
  Object.keys(relationQueryTimers).forEach(clearRelationQueryTimer);
  Object.keys(relationCloseTimers).forEach((key) => {
    clearTimeout(relationCloseTimers[key]);
    delete relationCloseTimers[key];
  });
  Object.keys(relationActiveRequestRevisions).forEach((key) => delete relationActiveRequestRevisions[key]);
  relationQueryAuthority.clear();
  relationPopupAuthority.clear();
  relationStartedSessions.clear();
  relationClosedSessions.clear();
  o2mRelationOptionMap.value = {};
  o2mRelationLoading.value = {};
  o2mRelationErrors.value = {};
  o2mRelationSearchMap.value = {};
  o2mRelationDiagnostics.value = {};
}

onBeforeUnmount(() => {
  invalidateAllOne2manyRelationQueries();
});

function relationCellKey(fieldName: string, rowKey: string, columnName: string) {
  return `${fieldName}:${rowKey}:${columnName}`;
}

function one2manyRelationOptions(fieldName: string, rowKey: string, column: RelationFieldColumn) {
  const options = o2mRelationOptionMap.value[relationCellKey(fieldName, rowKey, column.name)] || [];
  const selected = selectedOne2manyRelationOption(
    currentOne2manyRelationValue(fieldName, rowKey, column.name),
  );
  if (!selected || options.some((option) => option.value === selected.value)) return options;
  return [selected, ...options];
}

function one2manyRelationError(fieldName: string, rowKey: string, columnName: string) {
  return o2mRelationErrors.value[relationCellKey(fieldName, rowKey, columnName)] || '';
}

function one2manyRelationIsLoading(fieldName: string, rowKey: string, columnName: string) {
  return o2mRelationLoading.value[relationCellKey(fieldName, rowKey, columnName)] === true;
}

function one2manyRelationSearchValue(fieldName: string, rowKey: string, columnName: string) {
  return o2mRelationSearchMap.value[relationCellKey(fieldName, rowKey, columnName)] || '';
}

function one2manyRelationDiagnostic(fieldName: string, rowKey: string, columnName: string) {
  return o2mRelationDiagnostics.value[relationCellKey(fieldName, rowKey, columnName)] || '';
}

function one2manyRelationEmptyText(fieldName: string, rowKey: string, column: RelationFieldColumn) {
  const key = relationCellKey(fieldName, rowKey, column.name);
  if (o2mRelationErrors.value[key]) return '可选内容加载失败';
  if (String(o2mRelationSearchMap.value[key] || '').trim()) return '未找到匹配的可选内容';
  return '暂无可选内容';
}

function one2manyRelationPlaceholder(fieldName: string, rowKey: string, column: RelationFieldColumn) {
  const key = relationCellKey(fieldName, rowKey, column.name);
  if (column.disabledReason) return column.disabledReason;
  if (o2mRelationLoading.value[key]) return '正在加载可选内容…';
  if (o2mRelationErrors.value[key]) return '加载失败';
  if (!one2manyRelationOptions(fieldName, rowKey, column).length) return '暂无可选内容';
  return props.adapter.selectPlaceholder(column.label);
}

function relationColumnCanQuery(fieldName: string, column: RelationFieldColumn) {
  const relationSelector = column.ttype === 'many2one' || column.widget === 'autosave_many2many_tags';
  if (!relationSelector || column.readonly || column.relationReadable !== true) return false;
  return column.relationDomainSupported !== false && props.adapter.one2manyCanInlineEdit(fieldName);
}

function currentOne2manyRelationValue(fieldName: string, rowKey: string, columnName: string) {
  return props.adapter.visibleOne2manyRows(fieldName)
    .find((row) => row.key === rowKey)?.values[columnName];
}

function clearRelationQueryTimer(key: string) {
  if (!relationQueryTimers[key]) return;
  clearTimeout(relationQueryTimers[key]);
  delete relationQueryTimers[key];
}

function invalidateOne2manyRelationQuery(key: string) {
  clearRelationQueryTimer(key);
  relationQueryAuthority.invalidate(key);
  delete relationActiveRequestRevisions[key];
  o2mRelationLoading.value = { ...o2mRelationLoading.value, [key]: false };
}

function closeOne2manyRelationQuery(key: string) {
  clearRelationQueryTimer(key);
  o2mRelationLoading.value = { ...o2mRelationLoading.value, [key]: false };
}

function one2manyRelationResponseIsRelevant(key: string, revision: number) {
  return relationQueryAuthority.isCurrent(key, revision)
    || (relationActiveRequestRevisions[key] === revision
      && !relationQueryTimers[key]);
}

async function runOne2manyRelationOptionsQuery(
  fieldName: string,
  rowKey: string,
  column: RelationFieldColumn,
  keyword: string,
  revision: number,
) {
  const key = relationCellKey(fieldName, rowKey, column.name);
  if (!relationColumnCanQuery(fieldName, column)) {
    if (relationQueryAuthority.isCurrent(key, revision)) {
      o2mRelationLoading.value = { ...o2mRelationLoading.value, [key]: false };
    }
    return;
  }
  relationActiveRequestRevisions[key] = revision;
  o2mRelationLoading.value = { ...o2mRelationLoading.value, [key]: true };
  o2mRelationErrors.value = { ...o2mRelationErrors.value, [key]: '' };
  try {
    const options = await props.adapter.queryOne2manyColumnOptions(fieldName, rowKey, column, keyword);
    const relevant = one2manyRelationResponseIsRelevant(key, revision);
    o2mRelationDiagnostics.value = {
      ...o2mRelationDiagnostics.value,
      [key]: JSON.stringify({
        keyword,
        revision,
        relevant,
        current: relationQueryAuthority.isCurrent(key, revision),
        active: relationActiveRequestRevisions[key] || 0,
        timer: Boolean(relationQueryTimers[key]),
        incoming: options.length,
      }),
    };
    if (!relevant) return;
    o2mRelationOptionMap.value = {
      ...o2mRelationOptionMap.value,
      [key]: preserveSelectedOne2manyRelationOption({
        incoming: options.map((option) => ({ value: option.id, label: option.label })),
        previous: o2mRelationOptionMap.value[key] || [],
        currentValue: currentOne2manyRelationValue(fieldName, rowKey, column.name),
      }),
    };
    o2mRelationDiagnostics.value = {
      ...o2mRelationDiagnostics.value,
      [key]: JSON.stringify({ keyword, revision, relevant, incoming: options.length, applied: o2mRelationOptionMap.value[key]?.length || 0 }),
    };
  } catch {
    if (!one2manyRelationResponseIsRelevant(key, revision)) return;
    o2mRelationOptionMap.value = {
      ...o2mRelationOptionMap.value,
      [key]: preserveSelectedOne2manyRelationOption({
        incoming: [],
        previous: o2mRelationOptionMap.value[key] || [],
        currentValue: currentOne2manyRelationValue(fieldName, rowKey, column.name),
      }),
    };
    o2mRelationErrors.value = { ...o2mRelationErrors.value, [key]: '可选内容加载失败，请重试' };
  } finally {
    if (relationActiveRequestRevisions[key] === revision) {
      delete relationActiveRequestRevisions[key];
      o2mRelationLoading.value = { ...o2mRelationLoading.value, [key]: false };
    }
  }
}

function loadOne2manyRelationOptions(fieldName: string, rowKey: string, column: RelationFieldColumn, keyword = '') {
  const key = relationCellKey(fieldName, rowKey, column.name);
  clearRelationQueryTimer(key);
  if (!relationColumnCanQuery(fieldName, column)) {
    invalidateOne2manyRelationQuery(key);
    return Promise.resolve();
  }
  const revision = relationQueryAuthority.begin(key);
  return runOne2manyRelationOptionsQuery(fieldName, rowKey, column, keyword, revision);
}

function scheduleOne2manyRelationSearch(fieldName: string, rowKey: string, column: RelationFieldColumn, keyword: string) {
  const key = relationCellKey(fieldName, rowKey, column.name);
  const normalizedKeyword = String(keyword || '');
  if (o2mRelationSearchMap.value[key] === normalizedKeyword) return;
  o2mRelationSearchMap.value = { ...o2mRelationSearchMap.value, [key]: normalizedKeyword };
  clearRelationQueryTimer(key);
  const revision = relationQueryAuthority.begin(key);
  o2mRelationErrors.value = { ...o2mRelationErrors.value, [key]: '' };
  relationQueryTimers[key] = setTimeout(() => {
    delete relationQueryTimers[key];
    void runOne2manyRelationOptionsQuery(fieldName, rowKey, column, normalizedKeyword, revision);
  }, 180);
}

function handleOne2manyRelationPopup(
  fieldName: string,
  rowKey: string,
  column: RelationFieldColumn,
  event: { visible: boolean; ownerId: string; trigger: string },
) {
  const key = relationCellKey(fieldName, rowKey, column.name);
  const transition = relationPopupAuthority.update(key, event.ownerId, event.visible);
  if (transition === 'unchanged') return;
  if (transition === 'opened') {
    if (relationCloseTimers[key]) {
      clearTimeout(relationCloseTimers[key]);
      delete relationCloseTimers[key];
      return;
    }
    if (relationStartedSessions.has(key) && !relationClosedSessions.has(key)) return;
    if (relationStartedSessions.has(key) && !isExplicitOne2manyRelationPopupOpen(event.trigger)) return;
    relationStartedSessions.add(key);
    relationClosedSessions.delete(key);
    invalidateOne2manyRelationQuery(key);
    o2mRelationSearchMap.value = { ...o2mRelationSearchMap.value, [key]: '' };
    void loadOne2manyRelationOptions(fieldName, rowKey, column, '');
    return;
  }
  relationCloseTimers[key] = setTimeout(() => {
    delete relationCloseTimers[key];
    if (relationPopupAuthority.isOpen(key)) return;
    closeOne2manyRelationQuery(key);
    if (isExplicitOne2manyRelationPopupClose(event.trigger)) {
      relationClosedSessions.add(key);
    }
  }, 0);
}

function retryOne2manyRelationOptions(fieldName: string, rowKey: string, column: RelationFieldColumn) {
  void loadOne2manyRelationOptions(
    fieldName,
    rowKey,
    column,
    one2manyRelationSearchValue(fieldName, rowKey, column.name),
  );
}

watch(
  [() => props.field.type, () => props.field.name],
  ([fieldType, fieldName]) => {
    if (fieldType !== 'one2many') return;
    void Promise.resolve(props.adapter.prepareOne2manyColumns(fieldName));
  },
  { immediate: true },
);

watch(() => {
  const fieldName = props.field.name;
  return props.adapter.visibleOne2manyRows(fieldName).flatMap((row) => (
    props.adapter.one2manyColumns(fieldName)
      .filter((column) => column.ttype === 'many2one')
      .map((column) => ({
        fieldName,
        rowKey: row.key,
        columnName: column.name,
        scope: props.adapter.one2manyColumnQueryScope(fieldName, row.key, column),
      }))
  ));
}, (current, previous = []) => {
  const previousScopes = new Map(previous.map((entry) => [
    relationCellKey(entry.fieldName, entry.rowKey, entry.columnName),
    entry.scope,
  ]));
  const currentKeys = new Set(current.map((entry) => relationCellKey(entry.fieldName, entry.rowKey, entry.columnName)));
  previousScopes.forEach((_scope, key) => {
    if (currentKeys.has(key)) return;
    invalidateOne2manyRelationQuery(key);
  });
  current.forEach((entry) => {
    const key = relationCellKey(entry.fieldName, entry.rowKey, entry.columnName);
    if (previousScopes.get(key) === entry.scope) return;
    const column = props.adapter.one2manyColumns(entry.fieldName).find((item) => item.name === entry.columnName);
    if (!column) return;
    invalidateOne2manyRelationQuery(key);
    const remaining = { ...o2mRelationOptionMap.value };
    delete remaining[key];
    o2mRelationOptionMap.value = remaining;
    o2mRelationSearchMap.value = { ...o2mRelationSearchMap.value, [key]: '' };
    o2mRelationErrors.value = { ...o2mRelationErrors.value, [key]: '' };
    // Scope changes invalidate stale options, but candidate enumeration remains
    // interaction-time work. Re-query only while the user has this cell open.
    if (relationPopupAuthority.isOpen(key) && relationColumnCanQuery(entry.fieldName, column)) {
      void loadOne2manyRelationOptions(entry.fieldName, entry.rowKey, column);
    }
  });
}, { immediate: true });

watch(
  () => props.adapter.relationRuntimeGeneration?.() ?? 0,
  () => invalidateAllOne2manyRelationQueries(),
  { flush: 'sync' },
);

function one2manyCellError(fieldName: string, rowKey: string, columnName: string) {
  return props.adapter.showOne2manyErrors
    ? props.adapter.one2manyCellError(fieldName, rowKey, columnName)
    : '';
}

function one2manyCellErrorId(fieldName: string, rowKey: string, columnName: string, suffix = 'desktop') {
  return `o2m-error-${[fieldName, rowKey, columnName, suffix].join('-').replace(/[^A-Za-z0-9_-]/g, '-')}`;
}

function one2manyCellControlId(fieldName: string, rowKey: string, columnName: string, suffix = 'desktop') {
  return `o2m-control-${[fieldName, rowKey, columnName, suffix].join('-').replace(/[^A-Za-z0-9_-]/g, '-')}`;
}

function one2manyValidationTarget(fieldName: string, rowKey: string, columnName: string) {
  return businessRowErrorKey(fieldName, rowKey, columnName);
}

const o2mTableFootData = computed(() => {
  const footRow: Record<string, unknown> = {
    id: '__total__',
    _stateLabel: `全部 ${one2manyRows.value.length} 条合计`,
    _messages: [],
  };
  const amountColumns = aggregateAmountColumns.value;
  if (!amountColumns.length || !one2manyRows.value.length) return [];
  amountColumns.forEach((column) => {
    const effectiveColumn = detailCollectionAggregateColumn(
      column,
      one2manyRows.value,
      (row, current) => props.adapter.one2manyEffectiveColumn(props.field.name, row, current),
    );
    if (!effectiveColumn) return;
    footRow[column.name] = props.adapter.one2manyColumnDisplayValue(effectiveColumn, o2mAmountTotal(column));
  });
  return [footRow];
});

function o2mAmountTotal(column: RelationFieldColumn) {
  // The footer is the collection total, so pagination must not narrow the
  // authoritative business amount to the currently visible window.
  return one2manyRows.value.reduce((sum, row) => {
    const value = Number(row.values[column.name]);
    return sum + (Number.isFinite(value) ? value : 0);
  }, 0);
}

const aggregateAmountColumns = computed(() => (
  displayOne2manyColumns.value.filter(isO2mAmountColumn)
));

function o2mRowHasMessages(row: RelationFieldRow) {
  const name = props.field.name;
  const errors = props.adapter.showOne2manyErrors ? props.adapter.one2manyRowErrors(name, row.key) : [];
  const hints = props.adapter.one2manyRowHints(name, row);
  return errors.length > 0 || hints.length > 0;
}

function o2mRowMessages(row: RelationFieldRow) {
  const name = props.field.name;
  const errors = props.adapter.showOne2manyErrors ? props.adapter.one2manyRowErrors(name, row.key) : [];
  const hints = props.adapter.one2manyRowHints(name, row);
  return [
    ...errors.map((label) => ({ state: 'error' as const, label })),
    ...hints.map((label) => ({ state: 'info' as const, label })),
  ];
}

const attachmentUpload = inject(nativeFormAttachmentUpload, null);
const attachmentError = ref('');
const confirmedAttachmentLinks = ref<Array<{ id: number; label: string }>>([]);
const attachmentOptions = computed(() => {
  const selected = props.adapter.selectedRelationOptions(props.field.name);
  return [...selected, ...confirmedAttachmentLinks.value.filter(link => !selected.some(option => option.id === link.id))];
});

function unlinkDisplayedAttachment(field: string, id: number) {
  const ids = mergeUploadedAttachmentIds(props.adapter.relationIds(field), confirmedAttachmentLinks.value.map(link => link.id));
  props.adapter.setRelationIds(field, ids.filter(link => link !== id));
  confirmedAttachmentLinks.value = [];
}
const attachmentUploading = ref(false);
const uploadTick = ref(0);
const attachmentNameMap = ref<Record<number, string>>({});
const attachmentNameAttempted = new Set<number>();
let attachmentNamesDisposed = false;
onBeforeUnmount(() => {
  attachmentNamesDisposed = true;
  attachmentUploading.value = false;
});
watch(
  () => props.adapter.relationRuntimeGeneration?.() ?? 0,
  () => {
    attachmentNameAttempted.clear();
    attachmentNameMap.value = {};
    confirmedAttachmentLinks.value = [];
    attachmentError.value = '';
    attachmentUploading.value = false;
  },
  { flush: 'sync' },
);

function attachmentDisplayName(option: { id: number; label: string }) {
  const label = String(option.label || '');
  // label 不是 "#id" 形式（附件名已由选项携带）时直接使用
  if (!/^#\d+$/.test(label)) return label;
  const cached = attachmentNameMap.value[option.id];
  if (cached) return cached;
  void lazyLoadAttachmentName(option.id);
  return label;
}

async function lazyLoadAttachmentName(id: number) {
  if (attachmentNamesDisposed || attachmentNameAttempted.has(id)) return;
  // Metadata lookup must not fetch file content merely to render its name.
  // Keep failures attempted for this mounted component: reactive renders are
  // not an authority to retry denied/missing metadata indefinitely.
  attachmentNameAttempted.add(id);
  const requestKey = `attachment-name:${id}`;
  const revision = relationQueryAuthority.begin(requestKey);
  const contextEpoch = currentContextEpoch();
  const generation = props.adapter.relationRuntimeGeneration?.() ?? 0;
  const isCurrent = () => !attachmentNamesDisposed
    && relationQueryAuthority.isCurrent(requestKey, revision)
    && currentContextEpoch() === contextEpoch
    && (props.adapter.relationRuntimeGeneration?.() ?? 0) === generation;
  try {
    const result = await readRecord({ model: 'ir.attachment', ids: [id], fields: ['id', 'name'] });
    const record = result.records?.find(row => Number(row.id) === id);
    if (isCurrent() && typeof record?.name === 'string' && record.name.trim()) {
      attachmentNameMap.value = { ...attachmentNameMap.value, [id]: record.name };
    }
  } catch {
    // Keep the declared placeholder. Explicit download retains its own error.
  }
}

function isAttachmentField(field: FormSectionFieldSchema) {
  const relation = (field as { descriptor?: { relation?: string } }).descriptor?.relation;
  return String(relation || '').trim().toLowerCase() === 'ir.attachment';
}

async function handleAttachmentUpload(field: FormSectionFieldSchema, files: File[]) {
  attachmentError.value = '';
  if (field.readonly || !attachmentUpload?.canUpload()) return;
  if (!files || files.length === 0) return;
  if (attachmentUploading.value) return;
  const model = props.adapter.currentModel;
  const resId = props.adapter.currentRecordId;
  if (!model || !resId) {
    attachmentError.value = '请先保存单据后再上传附件';
    return;
  }
  const requestKey = `attachment-upload:${field.name}`;
  const revision = relationQueryAuthority.begin(requestKey);
  const contextEpoch = currentContextEpoch();
  const generation = props.adapter.relationRuntimeGeneration?.() ?? 0;
  const isCurrent = () => !attachmentNamesDisposed
    && relationQueryAuthority.isCurrent(requestKey, revision)
    && currentContextEpoch() === contextEpoch
    && (props.adapter.relationRuntimeGeneration?.() ?? 0) === generation
    && props.adapter.currentModel === model
    && props.adapter.currentRecordId === resId;
  if (!isCurrent()) return;
  attachmentUploading.value = true;
  try {
    for (const file of files) {
      const { data, mimetype } = await fileToBase64(file);
      if (!isCurrent()) return;
      const created = await attachmentUpload.upload({ model, res_id: resId, name: file.name, mimetype, data },
        () => isCurrent() && !props.field.readonly && attachmentUpload.canUpload());
      if (!created || !isCurrent()) return;
      const label = created.name || file.name;
      if (attachmentUpload.ownsParentLink(field.name)
        && (created.effect === 'parent_link' || created.effect === 'versioned_parent_link')) {
        confirmedAttachmentLinks.value = [...confirmedAttachmentLinks.value, { id: created.id, label }];
      } else {
        props.adapter.setRelationIds(field.name,
          mergeUploadedAttachmentIds(props.adapter.relationIds(field.name), [created.id]));
      }
      attachmentNameMap.value = { ...attachmentNameMap.value, [created.id]: label };
      if (created.warning) {
        attachmentError.value = created.warning;
        return;
      }
    }
  } catch (err) {
    if (isCurrent()) attachmentError.value = err instanceof Error ? err.message : '附件上传失败';
  } finally {
    if (isCurrent()) {
      attachmentUploading.value = false;
      uploadTick.value += 1;
    }
  }
}

async function downloadAttachment(att: { id?: number; name?: string }) {
  if (!att?.id) return;
  attachmentError.value = '';
  try {
    const res = await downloadFile({ id: att.id });
    if (res?.url && !String(res.url).startsWith('legacy-file')) {
      window.open(res.url, '_blank', 'noopener');
      return;
    }
    if (res?.datas) {
      const binary = atob(res.datas);
      const bytes = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
      const blob = new Blob([bytes], { type: res.mimetype || 'application/octet-stream' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = res.name || att.name || 'attachment';
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    }
  } catch (err) {
    attachmentError.value = err instanceof Error ? err.message : '附件下载失败';
  }
}

</script>

<style scoped>
.relation-editor {
  display: grid;
  gap: 6px;
}

.relation-readonly {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-height: 24px;
  align-items: center;
  color: var(--sc-app-text-primary);
}

.relation-readonly-item {
  padding: 3px 8px;
  border-radius: 999px;
  background: var(--sc-app-muted-bg);
}

.relation-readonly-summary,
.relation-readonly-empty {
  color: var(--sc-app-text-secondary);
}

.relation-readonly-empty {
  margin: 0;
  padding: 10px 12px;
  border: 1px dashed var(--sc-app-border);
  border-radius: 8px;
  background: var(--sc-app-muted-bg);
  font-size: 13px;
}

.o2m-readonly-list {
  display: none;
}

.o2m-readonly-table {
  display: grid;
  gap: 0;
  border: 1px solid var(--sc-app-border);
  border-radius: 6px;
  overflow: hidden;
}

.o2m-readonly-row {
  display: grid;
  grid-template-columns: minmax(72px, max-content) minmax(0, 1fr);
  gap: 12px;
  padding: 8px 12px;
  border: 0;
  border-bottom: 1px solid var(--sc-app-border);
  border-radius: 0;
  background: var(--sc-app-panel);
}

.o2m-readonly-row:last-child { border-bottom: 0; }

.o2m-readonly-state {
  margin: 0;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
  white-space: nowrap;
}

.o2m-readonly-facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 6px 18px;
  margin: 0;
}

.o2m-readonly-fact {
  min-width: 0;
}

.o2m-readonly-fact dt,
.o2m-readonly-fact dd {
  margin: 0;
}

.o2m-readonly-cell-value {
  display: -webkit-box;
  min-width: 0;
  overflow: hidden;
  overflow-wrap: anywhere;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.o2m-readonly :deep(.o2m-readonly-value-trigger) {
  display: -webkit-box;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  padding: 0;
  cursor: pointer;
  overflow: hidden;
  font: inherit;
  line-height: inherit;
  text-align: left;
  overflow-wrap: anywhere;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.o2m-readonly :deep(.o2m-readonly-value-trigger .sc-btn__content) {
  display: -webkit-box;
  overflow: hidden;
  overflow-wrap: anywhere;
  white-space: normal;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.o2m-readonly-full-value {
  display: block;
  max-width: min(480px, calc(100vw - 32px));
  color: var(--sc-app-text-primary);
  overflow-wrap: anywhere;
}

:global(.o2m-readonly-overlay) {
  max-width: min(480px, calc(100vw - 32px));
  white-space: normal;
  overflow-wrap: anywhere;
}

.o2m-readonly-additional {
  min-width: 0;
}

.o2m-readonly-facts--additional {
  padding-top: 4px;
}

.o2m-readonly-fact dt {
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}

.o2m-readonly-fact dd {
  margin-top: 2px;
  overflow: hidden;
  overflow-wrap: anywhere;
  white-space: normal;
  color: var(--sc-app-text-primary);
  font-size: 14px;
}

@media (max-width: 760px) {
  .o2m-readonly-table { display: none; }
  .o2m-readonly-list { display: grid; }
  .o2m-readonly-row { grid-template-columns: 1fr; gap: 6px; }
  .o2m-readonly-facts { grid-template-columns: 1fr; }
  .o2m-readonly-fact dd { white-space: normal; overflow-wrap: anywhere; }
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.relation-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.relation-tag-picker,
.relation-select-editor,
.relation-attachment-editor {
  display: grid;
  gap: 8px;
}
.relation-attachment-heading { display: grid; gap: 2px; }
.relation-attachment-heading strong { color: var(--sc-app-text-primary); font-size: 14px; }
.relation-attachment-heading span { color: var(--sc-app-text-secondary); font-size: 12px; }

.attachment-list {
  display: grid;
  gap: 6px;
}

.attachment-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border: 1px solid var(--sc-app-border-default);
  border-radius: var(--sc-product-radius-control);
  background: var(--sc-app-input-bg);
}

.attachment-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--sc-app-text-primary);
  font-size: 14px;
}

.attachment-upload {
  width: 100%;
}

.attachment-error {
  margin-top: 4px;
}

.relation-multi-options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: var(--sc-space-xs);
  max-height: 240px;
  overflow: auto;
  padding: var(--sc-space-sm);
  border: 1px solid var(--sc-app-border-strong);
  border-radius: var(--sc-product-radius-control);
  background: var(--sc-app-input-bg);
}

.relation-select-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 6px;
  padding: 6px 8px;
  border: 1px dashed var(--sc-app-border-strong);
  border-radius: var(--sc-product-radius-control);
  background: var(--sc-app-subtle-bg, var(--sc-app-panel));
}

.relation-select-hint {
  flex: 1 1 160px;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
  line-height: 1.4;
}

.relation-tags-control {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-height: 40px;
  padding: 5px 8px;
  border: 1px solid var(--sc-app-border-strong);
  border-radius: 6px;
  background: var(--sc-app-input-bg);
}

.relation-tags-input {
  flex: 1 1 140px;
  min-width: 120px;
  line-height: 1.4;
}

.relation-tag-dropdown {
  position: absolute;
  z-index: var(--sc-component-relation-dropdown-z-index);
  top: calc(100% + 2px);
  left: 0;
  right: 0;
  display: none;
  max-height: var(--sc-component-relation-dropdown-max-height);
  overflow: auto;
  border: 1px solid var(--sc-app-border-strong);
  border-radius: 6px;
  background: var(--sc-app-panel);
  box-shadow: var(--sc-component-relation-dropdown-shadow);
}

.relation-tags-control:focus-within .relation-tag-dropdown {
  display: grid;
}

.relation-tag-hint {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 32px;
  border: 0;
  border-bottom: 1px solid var(--sc-app-border);
  background: var(--sc-app-panel);
  padding: 6px 10px;
  color: var(--sc-app-text-primary);
  text-align: left;
  cursor: pointer;
  font-size: 12px;
  line-height: 1.25;
}

.relation-tag-actions {
  display: grid;
  border-top: 1px solid var(--sc-app-border);
}

.relation-tag-action {
  width: 100%;
  justify-content: flex-start;
}

.relation-tag-hint {
  color: var(--sc-app-text-secondary);
  cursor: default;
}

.relation-tag-swatch {
  flex: 0 0 auto;
  width: 10px;
  height: 10px;
  border-radius: 999px;
  background: var(--tag-bg, var(--sc-app-muted-bg));
  border: 1px solid var(--sc-app-border);
}

.relation-choice-panel {
  border: 1px solid var(--sc-app-border-strong);
  border-radius: 6px;
  background: var(--sc-app-panel);
}

.relation-choice-panel > summary {
  min-height: 32px;
  padding: 7px 10px;
  color: var(--sc-app-text-primary);
  cursor: pointer;
  font-size: 12px;
  font-weight: 600;
}

.relation-choice-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 10px;
  max-height: 220px;
  overflow: auto;
  padding: 0 8px 8px;
}

.relation-choice {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  min-height: 28px;
  padding: 5px 8px;
  border: 1px solid var(--sc-app-border-strong);
  border-radius: 6px;
  background: var(--sc-app-input-bg);
  color: var(--sc-app-text-primary);
  font-size: 12px;
  line-height: 1.35;
}

.relation-choice-check {
  margin-top: 1px;
  flex: 0 0 auto;
}

.relation-tag {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 100%;
  line-height: 1.35;
}

.meta {
  margin: 1px 0;
  color: var(--sc-app-text-secondary);
  font-size: 12px;
}

.required {
  color: var(--sc-app-danger-text);
  margin-left: 2px;
}

.o2m-card {
  border: 1px solid var(--sc-app-border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--sc-app-panel);
}

.o2m-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
}

.o2m-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--sc-app-text-primary);
}

.o2m-spacer {
  flex: 1;
}
.o2m-actions:empty { display: none; }

.o2m-count {
  font-size: 12px;
  color: var(--sc-app-text-secondary);
}

.o2m-summary {
  font-size: 12px;
  color: var(--sc-app-text-secondary);
}

/* o2m-table renders as a semantic grid: the wrapper uses role="table" and the
 * native thead/tbody/tr/th/td children keep table display via explicit CSS so
 * the markup stays free of a raw native table element. */
.o2m-table thead { display: table-header-group; }
.o2m-table tbody { display: table-row-group; }
.o2m-table tr { display: table-row; }
.o2m-table th,
.o2m-table td { display: table-cell; }
.o2m-table-scroll {
  overflow-x: auto;
  border-top: 1px solid var(--sc-app-border);
}

.o2m-mobile-list {
  display: none;
}

.o2m-table {
  display: table;
  width: 100%;
  border-collapse: collapse;
  width: 100%;
  min-width: 1120px;
  border-collapse: collapse;
  font-size: 13px;
}

.o2m-table thead th {
  padding: 8px 10px;
  background: var(--sc-app-muted-bg);
  color: var(--sc-app-text-secondary);
  font-size: 12px;
  font-weight: 600;
  text-align: left;
  white-space: nowrap;
  border-bottom: 1px solid var(--sc-app-border);
}

.o2m-table tbody td {
  padding: 6px 10px;
  border-bottom: 1px solid var(--sc-app-border);
  vertical-align: middle;
}

.o2m-table tbody tr:hover td {
  background: var(--sc-app-hover-bg);
}

.o2m-table tbody tr:last-child td {
  border-bottom: 0;
}

.o2m-th-state {
  width: 84px;
}

.o2m-th-action {
  width: 72px;
  text-align: center;
}

.o2m-td-action {
  text-align: center;
}

.o2m-th-amount,
.o2m-td-amount {
  text-align: right;
}

.o2m-state-badge {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 4px;
  background: var(--sc-app-info-bg);
  color: var(--sc-app-info-text);
  font-size: 12px;
  white-space: nowrap;
}

.o2m-state-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: flex-start;
}

.o2m-tr-msgs td {
  background: var(--sc-app-panel);
}

.o2m-row-message {
  margin: 2px 0;
}

.o2m-empty {
  padding: 12px;
  text-align: center;
  color: var(--sc-app-text-secondary);
  border-top: 1px solid var(--sc-app-border);
}

.o2m-empty-title {
  margin: 8px 0 2px;
  font-size: 14px;
  font-weight: 600;
  color: var(--sc-app-text-primary);
}

.o2m-empty-hint {
  margin: 0;
  font-size: 12px;
}

.o2m-total {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-top: 1px solid var(--sc-app-border);
  background: var(--sc-app-muted-bg);
  font-size: 13px;
}

.o2m-total-label {
  color: var(--sc-app-text-secondary);
}

.o2m-total-value {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.o2m-removed {
  display: grid;
  gap: 4px;
  padding: 8px 12px;
  border-top: 1px solid var(--sc-app-border);
}


.relation-search {
  font-size: 14px;
}

@media (max-width: 760px) {
  .o2m-table-scroll {
    display: none;
  }

  .o2m-mobile-list {
    display: grid;
    gap: 10px;
    padding: 10px;
    border-top: 1px solid var(--sc-app-border);
  }

  .o2m-mobile-row {
    min-width: 0;
    padding: 12px;
    border: 1px solid var(--sc-app-border);
    border-radius: 8px;
    background: var(--sc-app-panel);
  }

  .o2m-mobile-row-header {
    display: flex;
    align-items: center;
    gap: 8px;
    padding-bottom: 10px;
    border-bottom: 1px solid var(--sc-app-border);
  }

  .o2m-mobile-row-header > :last-child {
    margin-inline-start: auto;
  }

  .o2m-mobile-row-identity {
    min-width: 0;
    overflow-wrap: anywhere;
    color: var(--sc-app-text-primary);
    font-size: 14px;
  }

  .o2m-mobile-row-status {
    color: var(--sc-app-danger-text);
    font-size: 12px;
  }

  .o2m-mobile-fields {
    display: grid;
    gap: 12px;
    padding-top: 12px;
  }

  .o2m-mobile-field {
    display: grid;
    min-width: 0;
    gap: 5px;
  }

  .o2m-mobile-label {
    color: var(--sc-app-text-secondary);
    font-size: 12px;
    font-weight: 600;
  }

  .o2m-mobile-messages {
    display: grid;
    gap: 6px;
    padding-top: 10px;
  }

  .o2m-toolbar {
    align-items: flex-start;
    flex-wrap: wrap;
  }

  .o2m-spacer {
    display: none;
  }

  .o2m-create {
    margin-inline-start: auto;
  }

  .o2m-header {
    display: none;
  }

  .o2m-row {
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: start;
    gap: 10px;
    padding: 12px;
    border: 1px solid var(--sc-app-border);
    border-radius: 8px;
    background: var(--sc-app-panel);
  }

  .o2m-row-state {
    grid-column: 1 / -1;
    padding-bottom: 7px;
    border-bottom: 1px solid var(--sc-app-border);
    font-weight: 600;
  }

  .o2m-row-remove {
    align-self: start;
    min-height: 44px;
    white-space: nowrap;
  }

  .o2m-create,
  .o2m-row-restore,
  .o2m-page-action {
    min-height: 44px;
  }

  .o2m-fields {
    grid-template-columns: 1fr;
  }

  .o2m-field {
    gap: 4px;
  }

  .o2m-field .meta {
    display: block;
  }
}

</style>
