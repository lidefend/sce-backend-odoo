<template>
  <ScCard appearance="main-surface" class="edit-panel approval-panel" body-class-name="config-editor-panel">
    <div class="edit-panel-head">
      <div>
        <h2>审批规则</h2>
        <p>{{ policyLabel }}</p>
      </div>
      <ScButton type="button" class="ghost small" :disabled="loading" @click="$emit('close')">
        返回工作台
      </ScButton>
    </div>
    <label class="approval-target-row">
      <span>审批对象</span>
      <ScSelect
        aria-label="审批对象" :model-value="targetModel" :options="targetOptions"
        :disabled="loading || hasDraftChanges" @update:model-value="$emit('selectTarget', String($event))" />
    </label>
    <aside class="approval-rule-panel" aria-label="审批规则设置">
      <div class="approval-guide">
        <strong>审批配置怎么生效</strong>
        <span>{{ effectGuideText }}</span>
      </div>
      <div class="approval-rule-head">
        <strong>规则开关</strong>
        <span>{{ runtimeText }}</span>
      </div>
      <div class="approval-config-grid">
        <ScCheckbox
          class="approval-toggle"
          :disabled="!editable"
          :checked="form.approval_required"
          @update:checked="$emit('updateFormField', 'approval_required', $event); $emit('approvalRequiredChange')"
        >启用审批</ScCheckbox>
        <label>
          <span>审批方式</span>
          <ScSelect
            :model-value="form.mode"
            :disabled="!editable || !form.approval_required"
            :options="modeOptions.map((option) => ({ ...option, disabled: form.approval_required && option.value === 'none' }))"
            @update:model-value="$emit('updateFormField', 'mode', $event)"
          />
        </label>
        <label>
          <span>默认审批岗位</span>
          <ScSelect
            aria-label="默认审批岗位"
            :model-value="form.manager_scope_key"
            :disabled="!editable || !form.approval_required"
            :options="[{ value: '', label: '暂不指定' }, ...scopeOptions]"
            @update:model-value="$emit('updateFormField', 'manager_scope_key', $event)"
          />
        </label>
      </div>
      <div class="edit-meta approval-rule-summary">
        <span>当前步骤：{{ activeStepCount }} 个</span>
        <span>保存状态：{{ hasDraftChanges ? '有未保存调整' : '已同步' }}</span>
        <span v-if="advancedPanelOpen">生效来源：{{ boundaryText }}</span>
        <span v-if="hasDraftChanges" class="edit-dirty">配置已调整，可保存</span>
      </div>
      <div class="approval-impact-summary">
        <strong>{{ hasDraftChanges ? '本次调整' : '当前规则' }}</strong>
        <span>{{ impactSummaryText }}</span>
      </div>
      <div class="approval-diagnostic-summary">
        <strong>配置诊断</strong>
        <span>{{ diagnosticSummary }}</span>
      </div>
      <section v-if="scopeFacts.length" class="approval-scope-facts" aria-label="审批岗位资格">
        <strong>审批岗位当前资格</strong>
        <div v-for="fact in scopeFacts" :key="fact.scope_key" class="approval-scope-fact">
          <span>{{ fact.scope_label }}</span>
          <span v-if="fact.resolution_mode === 'project_owner_runtime'">
            办理时按项目负责人动态判定（资格池 {{ fact.qualified_pool_count }} 人）
          </span>
          <span v-else>当前公司有效 {{ fact.effective_user_count }} 人</span>
          <span v-if="fact.role_sources?.length">
            企业角色来源：{{ fact.role_sources.map((source) => source.label || source.role_code).join('、') }}
          </span>
        </div>
      </section>
      <div v-if="diagnosticIssues.length" class="approval-diagnostic-issues">
        <div
          v-for="issue in diagnosticIssues"
          :key="`${issue.code}:${issue.step_id || 0}:${issue.scope_key || ''}`"
          class="approval-diagnostic-issue"
          :class="`approval-diagnostic-issue--${issue.severity}`"
        >
          <strong>
            {{ issue.severity === 'error' ? '阻断' : issue.severity === 'warning' ? '提醒' : '说明' }}
          </strong>
          <span>{{ issue.message }}</span>
        </div>
      </div>
    </aside>
    <section class="approval-steps">
      <header>
        <div>
          <strong>审批步骤编排</strong>
          <span>{{ form.approval_required ? `${activeStepCount} 个启用步骤，拖动整行调整顺序` : '草稿步骤可先保存，启用时再检查办理资格' }}</span>
          <em v-if="steps.length" class="approval-step-action-hint">也可以用上移、下移精确调整步骤顺序。</em>
        </div>
        <ScButton type="button" class="ghost small" :disabled="loading || !editable" @click="$emit('addStep')">
          添加步骤
        </ScButton>
      </header>
      <p class="approval-amount-message" role="status">{{ amountMessage }}</p>
      <div v-if="steps.length" class="approval-step-table" :class="{ 'approval-step-table--without-amount': !amountSupported }" role="table" aria-label="审批步骤">
        <div class="approval-step-table-head" role="row">
          <span>序号</span>
          <span>步骤名称</span>
          <span>审批岗位</span>
          <span v-if="amountSupported">金额下限</span>
          <span v-if="amountSupported">金额上限</span>
          <span>操作</span>
        </div>
        <div
          v-for="(step, index) in steps"
          :key="step.key"
          class="approval-step-row"
          :class="{
            'approval-step-row--dragging': dragIndex === index,
            'approval-step-row--drop-target': dropIndex === index && dragIndex !== index,
          }"
          role="row"
          :draggable="editable"
          :aria-label="`拖动第${index + 1}步调整顺序`"
          @dragstart="$emit('startStepDrag', index, $event)"
          @dragover.prevent
          @dragenter.prevent="$emit('setStepDropIndex', index)"
          @drop.prevent="$emit('dropStep', index)"
          @dragend="$emit('clearStepDrag')"
        >
          <span class="approval-step-seq">{{ index + 1 }}</span>
          <div class="approval-step-cell">
          <ScInput v-model="step.name" type="text" placeholder="例如：业务复核" :disabled="!editable" :aria-label="`第${index + 1}步名称`" />
          </div>
          <div class="approval-step-cell">
            <ScSelect v-model="step.approval_scope_key" :disabled="!editable" :options="[{ value: '', label: '请选择' }, ...scopeOptions]" :aria-label="`第${index + 1}步审批岗位`" />
          </div>
          <div v-if="amountSupported" class="approval-step-cell">
            <ScInput v-model="step.amount_min" type="number" min="0" step="0.01" placeholder="不限制" :disabled="!editable" :aria-label="`第${index + 1}步金额下限`" />
          </div>
          <div v-if="amountSupported" class="approval-step-cell">
            <ScInput v-model="step.amount_max" type="number" min="0" step="0.01" placeholder="不限制" :disabled="!editable" :aria-label="`第${index + 1}步金额上限`" />
          </div>
          <div class="approval-step-actions">
            <ScButton type="button" title="上移" :aria-label="`上移第${index + 1}步`" :disabled="loading || !editable || index === 0" @click="$emit('moveStep', index, -1)">上移</ScButton>
            <ScButton type="button" title="下移" :aria-label="`下移第${index + 1}步`" :disabled="loading || !editable || index === steps.length - 1" @click="$emit('moveStep', index, 1)">下移</ScButton>
            <ScButton type="button" title="移除" :aria-label="`移除第${index + 1}步`" :disabled="loading || !editable" @click="$emit('removeStep', index)">移除</ScButton>
          </div>
        </div>
      </div>
      <ScEmptyState v-else class="approval-step-empty" density="compact" :heading-level="4" title="当前没有审批步骤" description="启用审批后可添加办理节点。">
        <template #actions>
          <ScButton type="button" class="ghost small" :disabled="loading || !editable" @click="$emit('enableWithDefaultStep')">启用并添加步骤</ScButton>
        </template>
      </ScEmptyState>
      <div v-if="validationMessage" class="approval-validation">{{ validationMessage }}</div>
    </section>
    <div class="edit-panel-actions">
      <ScButton type="button" class="ghost small primary" :disabled="loading || !canSaveDraft" @click="$emit('save')">
        {{ loading ? '保存中...' : '保存审批设置' }}
      </ScButton>
      <ScButton type="button" class="ghost small" :disabled="loading || !hasDraftChanges" @click="$emit('reset')">
        放弃调整
      </ScButton>
      <ScButton type="button" class="ghost small" :disabled="!canOpenFullRule" @click="$emit('openFullRule')">
        打开完整规则
      </ScButton>
    </div>
  </ScCard>
</template>

<script setup lang="ts">
import ScButton from '../../components/design-system/ScButton.vue';
import ScCard from '../../components/design-system/ScCard.vue';
import ScCheckbox from '../../components/design-system/ScCheckbox.vue';
import ScInput from '../../components/design-system/ScInput.vue';
import ScSelect from '../../components/design-system/ScSelect.vue';
import ScEmptyState from '../../components/design-system/ScEmptyState.vue';

type ApprovalForm = {
  approval_required: boolean;
  mode: string;
  manager_scope_key: string;
};

type ApprovalStepDraft = {
  key: string;
  id: number;
  name: string;
  approval_scope_key: string;
  active: boolean;
  amount_min: string;
  amount_max: string;
  condition_note: string;
  note: string;
};

type Option = { value: string; label: string };

type ApprovalScopeFact = {
  scope_key: string;
  scope_label: string;
  effective_user_count: number | null;
  qualified_pool_count: number;
  resolution_mode: string;
  role_sources?: Array<{ role_code: string; label: string }>;
};

type ApprovalDiagnosticIssue = {
  code: string;
  severity: string;
  message: string;
  step_id?: number;
  scope_key?: string;
};

defineProps<{
  targetModel: string;
  targetOptions: Option[];
  policyLabel: string;
  effectGuideText: string;
  runtimeText: string;
  impactSummaryText: string;
  boundaryText: string;
  form: ApprovalForm;
  steps: ApprovalStepDraft[];
  modeOptions: Option[];
  scopeOptions: Option[];
  scopeFacts: ApprovalScopeFact[];
  diagnosticSummary: string;
  diagnosticIssues: ApprovalDiagnosticIssue[];
  amountSupported: boolean;
  editable: boolean;
  amountMessage: string;
  activeStepCount: number;
  hasDraftChanges: boolean;
  canSaveDraft: boolean;
  canOpenFullRule: boolean;
  validationMessage: string;
  loading: boolean;
  advancedPanelOpen: boolean;
  dragIndex: number | null;
  dropIndex: number | null;
}>();

defineEmits<{
  selectTarget: [model: string];
  close: [];
  updateFormField: [field: keyof ApprovalForm, value: string | boolean];
  approvalRequiredChange: [];
  addStep: [];
  enableWithDefaultStep: [];
  removeStep: [index: number];
  moveStep: [index: number, delta: number];
  startStepDrag: [index: number, event: DragEvent];
  setStepDropIndex: [index: number];
  dropStep: [index: number];
  clearStepDrag: [];
  save: [];
  reset: [];
  openFullRule: [];
}>();
</script>
