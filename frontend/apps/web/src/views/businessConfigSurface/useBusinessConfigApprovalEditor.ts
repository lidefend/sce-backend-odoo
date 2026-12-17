import { computed, onScopeDispose, ref, type ComputedRef, type Ref } from 'vue';
import {
  beginBooleanActivity,
  createContextRequestOwner,
  currentContextEpoch,
  onContextEpochChange,
  type ContextRequestIdentity,
  type ContextRequestTicket,
} from '../../app/contextEpoch';
import type { BusinessConfigEditorIntentOwner } from './useBusinessConfigEditorIntent';
import {
  diagnoseApprovalPolicyConfig,
  loadApprovalPolicyConfig,
  saveApprovalPolicySteps,
  type ApprovalConfigurationDiagnostic,
  type ApprovalPolicyConfigPayload,
} from '../../api/businessConfig';

export type ApprovalStepDraft = {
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

type UseBusinessConfigApprovalEditorOptions = {
  currentModel: ComputedRef<string>;
  targetOptions: ComputedRef<Array<{ value: string; label: string }>>;
  selectedPageLabel: Ref<string>;
  error: Ref<string>;
  setMessage: (text: string, detail?: string) => void;
  clearMessage: () => void;
  loadSurface: () => Promise<void>;
  focusActiveEditorPanel: () => Promise<void>;
  onOpenPanel: () => void;
  requestIdentity: () => ContextRequestIdentity;
  editorIntentOwner: BusinessConfigEditorIntentOwner;
};

export type ApprovalSaveIntent = Readonly<{
  request: ContextRequestTicket;
  readIdentity: string;
  targetModel: string;
  parentModel: string;
}>;

export function useBusinessConfigApprovalEditor(options: UseBusinessConfigApprovalEditorOptions) {
  const approvalLoading = ref(false);
  const approvalTargetModel = ref('');
  const approvalAudit = ref<ApprovalPolicyConfigPayload | null>(null);
  const approvalDiagnostics = ref<ApprovalConfigurationDiagnostic | null>(null);
  const approvalPanelOpen = ref(false);
  const approvalAuditParentModel = ref('');
  const approvalForm = ref({ approval_required: false, mode: 'none', manager_scope_key: '' });
  const approvalBase = ref({ approval_required: false, mode: 'none', manager_scope_key: '' });
  const approvalSteps = ref<ApprovalStepDraft[]>([]);
  const approvalStepsBaseJson = ref('[]');
  const approvalStepDragIndex = ref<number | null>(null);
  const approvalStepDropIndex = ref<number | null>(null);
  let approvalStepTempId = 0;
  let loadedApprovalIdentity = '';
  let loadedEditorIntent: ContextRequestTicket | null = null;
  const requestOwner = createContextRequestOwner(options.requestIdentity);
  const approvalContextRevision = ref(currentContextEpoch());
  const stopContextEpochListener = onContextEpochChange(() => {
    approvalContextRevision.value = currentContextEpoch();
    loadedApprovalIdentity = '';
    loadedEditorIntent = null;
    approvalAudit.value = null;
    approvalDiagnostics.value = null;
    approvalTargetModel.value = '';
    approvalAuditParentModel.value = '';
    approvalPanelOpen.value = false;
    approvalLoading.value = false;
  });
  onScopeDispose(() => {
    stopContextEpochListener();
    requestOwner.dispose();
  });

  function approvalReadIdentityKey(model = approvalTargetModel.value) {
    return requestOwner.currentIdentityKey({ viewType: 'approval', targetModel: model });
  }

  function hasCurrentApprovalReadContext(model = approvalTargetModel.value) {
    return approvalContextRevision.value === currentContextEpoch()
      && Boolean(loadedApprovalIdentity)
      && loadedApprovalIdentity === approvalReadIdentityKey(model)
      && model === approvalTargetModel.value;
  }

  function hasCurrentApprovalRead(model = approvalTargetModel.value) {
    return hasCurrentApprovalReadContext(model)
      && loadedEditorIntent !== null
      && options.editorIntentOwner.isCurrent(loadedEditorIntent);
  }

  const approvalModeOptions = computed(() => approvalAudit.value?.mode_options?.length
    ? approvalAudit.value.mode_options
    : [
        { value: 'none', label: '无需审核' },
        { value: 'single', label: '单级审核' },
        { value: 'linear', label: '多级顺序审核' },
      ]);
  const approvalAmountCondition = computed(() => {
    const audit = approvalAudit.value;
    if (approvalLoading.value || approvalAuditParentModel.value !== options.currentModel.value
      || !audit || audit.model !== approvalTargetModel.value
      || !hasCurrentApprovalRead()) return null;
    return audit.amount_condition || null;
  });
  const approvalEditorReady = computed(() => Boolean(approvalAmountCondition.value) && hasCurrentApprovalRead());
  const approvalAmountSupported = computed(() => approvalAmountCondition.value?.supported === true);
  const approvalAmountMessage = computed(() => approvalAmountCondition.value?.message || '金额条件能力尚未读取。');
  const approvalScopeOptions = computed(() => approvalAudit.value?.scope_options || []);
  const approvalScopeFacts = computed(() => {
    const diagnostics = approvalDiagnostics.value;
    if (!diagnostics) return [];
    const scopes = new Set(
      approvalSteps.value
        .map((step) => String(step.approval_scope_key || '').trim())
        .filter(Boolean),
    );
    return (diagnostics.scope_facts || []).filter((fact) => scopes.has(fact.scope_key));
  });
  const approvalDiagnosticIssues = computed(() => approvalDiagnostics.value?.issues || []);
  const approvalDiagnosticSummaryText = computed(() => {
    const counts = approvalDiagnostics.value?.counts;
    if (!counts) return '保存前将按当前审批事实诊断。';
    if (counts.blocking) return `存在 ${counts.blocking} 个阻断项，必须处理后才能启用。`;
    if (counts.warnings) return `存在 ${counts.warnings} 个提醒项。`;
    if (counts.notices) return `配置检查完成，有 ${counts.notices} 个说明项。`;
    return '配置检查通过。';
  });
  const approvalPolicyLabel = computed(() => {
    const policy = approvalAudit.value?.policy;
    const target = policy?.target_model_label || options.selectedPageLabel.value || options.currentModel.value || '当前业务';
    return policy?.exists ? `${target}：${policy.name || '已配置规则'}` : `${target}：尚未建立审批规则，保存后自动创建。`;
  });
  const approvalRuntimeText = computed(() => {
    if (!approvalAudit.value) return '未读取';
    return approvalAudit.value.runtime_approval_required ? '当前需要审批' : '当前无需审批';
  });
  const approvalEffectGuideText = computed(() => {
    const target = approvalAudit.value?.policy?.target_model_label || options.selectedPageLabel.value || '当前业务';
    return `保存后立即影响${target}的办理审批判断；未保存调整可用“放弃调整”撤销。`;
  });
  const approvalImpactSummaryText = computed(() => {
    if (!approvalForm.value.approval_required) {
      return '保存后当前业务不再要求审批。';
    }
    const modeLabel = approvalModeOptions.value.find((option) => option.value === approvalForm.value.mode)?.label || '审批';
    const scopeLabel = approvalScopeOptions.value.find((option) => option.value === approvalForm.value.manager_scope_key)?.label || '未指定默认审批岗位';
    const activeSteps = approvalSteps.value.filter((step) => step.active);
    const stepPreview = activeSteps
      .slice(0, 3)
      .map((step) => String(step.name || '').trim())
      .filter(Boolean)
      .join('、');
    const suffix = activeSteps.length > 3 ? `等 ${activeSteps.length} 个步骤` : `${activeSteps.length} 个步骤`;
    return `${modeLabel}，默认岗位：${scopeLabel}，${suffix}${stepPreview ? `：${stepPreview}` : ''}。`;
  });
  const approvalStepsJson = computed(() => JSON.stringify(approvalSteps.value.map((step) => ({
    id: Number(step.id || 0),
    name: String(step.name || '').trim(),
    approval_scope_key: String(step.approval_scope_key || '').trim(),
    active: Boolean(step.active),
    amount_min: normalizeAmountText(step.amount_min),
    amount_max: normalizeAmountText(step.amount_max),
    condition_note: String(step.condition_note || '').trim(),
    note: String(step.note || '').trim(),
  }))));
  const hasApprovalDraftChanges = computed(() => (
    approvalForm.value.approval_required !== approvalBase.value.approval_required
    || String(approvalForm.value.mode || 'none') !== approvalBase.value.mode
    || String(approvalForm.value.manager_scope_key || '') !== approvalBase.value.manager_scope_key
    || approvalStepsJson.value !== approvalStepsBaseJson.value
  ));
  const activeApprovalStepCount = computed(() => approvalSteps.value.filter((step) => step.active).length);
  const approvalValidationMessage = computed(() => {
    if (!approvalAmountSupported.value && approvalSteps.value.some(step =>
      [step.amount_min, step.amount_max].some(value => Boolean(normalizeAmountText(value)) && Number(value) !== 0))) {
      return `${approvalAmountMessage.value} 已有金额条件保留，请先核对规则。`;
    }
    if (!approvalForm.value.approval_required) return '';
    if (!approvalSteps.value.length) return '启用审批后至少需要配置一个审批步骤。';
    const invalidNameIndex = approvalSteps.value.findIndex((step) => !String(step.name || '').trim());
    if (invalidNameIndex >= 0) return `第 ${invalidNameIndex + 1} 步需要填写步骤名称。`;
    const invalidScopeIndex = approvalSteps.value.findIndex((step) => !String(step.approval_scope_key || '').trim());
    if (invalidScopeIndex >= 0) return `第 ${invalidScopeIndex + 1} 步需要选择审批岗位。`;
    const invalidAmountIndex = approvalSteps.value.findIndex((step) => {
      const minText = normalizeAmountText(step.amount_min);
      const maxText = normalizeAmountText(step.amount_max);
      const min = Number(minText);
      const max = Number(maxText);
      return (Boolean(minText) && (!Number.isFinite(min) || min < 0))
        || (Boolean(maxText) && (!Number.isFinite(max) || max < 0))
        || (Boolean(minText) && Boolean(maxText) && min > max);
    });
    if (invalidAmountIndex >= 0) return `第 ${invalidAmountIndex + 1} 步金额条件必须为非负有限数值，且下限不能大于上限。`;
    return '';
  });
  const canSaveApprovalDraft = computed(() => !approvalLoading.value && approvalEditorReady.value
    && hasApprovalDraftChanges.value && !approvalValidationMessage.value);

  function applyApprovalAudit(result: ApprovalPolicyConfigPayload) {
    approvalAudit.value = result;
    approvalDiagnostics.value = result.diagnostics || null;
    approvalAuditParentModel.value = options.currentModel.value;
    const policy = result.policy;
    const form = {
      approval_required: Boolean(policy.approval_required),
      mode: String(policy.mode || 'none'),
      manager_scope_key: String(policy.manager_scope_key || ''),
    };
    approvalForm.value = { ...form };
    approvalBase.value = { ...form };
    approvalSteps.value = (policy.steps || [])
      .filter((step) => step.active !== false)
      .map((step) => approvalStepFromPayload(step));
    approvalStepsBaseJson.value = approvalStepsJson.value;
  }

  function resetApprovalDraft() {
    approvalForm.value = { ...approvalBase.value };
    const steps = approvalAudit.value?.policy.steps || [];
    approvalSteps.value = steps.filter((step) => step.active !== false).map((step) => approvalStepFromPayload(step));
    approvalStepsBaseJson.value = approvalStepsJson.value;
    approvalDiagnostics.value = approvalAudit.value?.diagnostics || null;
    options.setMessage('已放弃审批设置调整');
  }

  function updateApprovalFormField(field: keyof typeof approvalForm.value, value: string | boolean) {
    approvalDiagnostics.value = null;
    if (field === 'approval_required') {
      approvalForm.value.approval_required = Boolean(value);
      return;
    }
    approvalForm.value[field] = String(value || '');
  }

  function onApprovalRequiredChange() {
    approvalDiagnostics.value = null;
    if (!approvalForm.value.approval_required) {
      approvalForm.value.mode = 'none';
      return;
    }
    if (!approvalForm.value.mode || approvalForm.value.mode === 'none') {
      approvalForm.value.mode = 'single';
    }
    if (!approvalSteps.value.length) {
      addApprovalStep();
    }
  }

  function enableApprovalWithDefaultStep() {
    approvalForm.value.approval_required = true;
    onApprovalRequiredChange();
  }

  async function loadApprovalConfig(requestedModel?: string) {
    if (hasApprovalDraftChanges.value) return;
    const targets = options.targetOptions.value;
    const model = requestedModel || targets.find((target) => target.value === options.currentModel.value)?.value || targets[0]?.value;
    if (!model || !targets.some((target) => target.value === model)) {
      options.error.value = '当前页面没有此审批配置对象。';
      return;
    }
    const parentModel = options.currentModel.value;
    const request = requestOwner.begin('approval-load', { viewType: 'approval', targetModel: model });
    const editorIntent = options.editorIntentOwner.begin('editor-open', {
      viewType: 'approval',
      targetModel: model,
    });
    const releaseLoading = beginBooleanActivity(approvalLoading);
    loadedApprovalIdentity = '';
    loadedEditorIntent = null;
    approvalAudit.value = null;
    approvalTargetModel.value = '';
    options.error.value = '';
    options.clearMessage();
    try {
      const result = await loadApprovalPolicyConfig({ model });
      if (!requestOwner.isCurrent(request) || !options.editorIntentOwner.isCurrent(editorIntent)
        || parentModel !== options.currentModel.value) return;
      if (result.model !== model) throw new Error('审批配置对象不匹配，请重新读取。');
      approvalTargetModel.value = model;
      applyApprovalAudit(result);
      options.onOpenPanel();
      approvalPanelOpen.value = true;
      await options.focusActiveEditorPanel();
      if (!requestOwner.isCurrent(request) || !options.editorIntentOwner.isCurrent(editorIntent)) return;
      loadedApprovalIdentity = request.identityKey;
      loadedEditorIntent = editorIntent;
    } catch (err) {
      if (!requestOwner.isCurrent(request) || !options.editorIntentOwner.isCurrent(editorIntent)) return;
      options.error.value = err instanceof Error ? err.message : '审批设置读取失败';
    } finally {
      releaseLoading();
    }
  }

  function beginApprovalSaveIntent(): ApprovalSaveIntent | null {
    const model = approvalTargetModel.value;
    const parentModel = options.currentModel.value;
    if (approvalLoading.value || !hasApprovalDraftChanges.value) return null;
    if (!model || !options.targetOptions.value.some((target) => target.value === model)) {
      options.error.value = '审批配置对象已变化，请重新读取。';
      return null;
    }
    if (!hasCurrentApprovalRead(model)) {
      options.error.value = '审批配置对象尚未完成有效读取，请重新读取后再保存。';
      return null;
    }
    if (!approvalEditorReady.value) {
      options.error.value = '审批配置能力尚未读取，请重新读取。';
      return null;
    }
    if (approvalValidationMessage.value) {
      options.error.value = approvalValidationMessage.value;
      return null;
    }
    return {
      request: requestOwner.begin('approval-save', { viewType: 'approval', targetModel: model }),
      readIdentity: loadedApprovalIdentity,
      targetModel: model,
      parentModel,
    };
  }

  function approvalSaveIntentIsCurrent(intent: ApprovalSaveIntent) {
    return requestOwner.isCurrent(intent.request)
      && intent.parentModel === options.currentModel.value
      && intent.targetModel === approvalTargetModel.value
      && intent.readIdentity === loadedApprovalIdentity
      && hasCurrentApprovalReadContext(intent.targetModel);
  }

  async function saveApprovalConfig(intent?: ApprovalSaveIntent) {
    const operation = intent || beginApprovalSaveIntent();
    if (!operation) return false;
    if (!approvalSaveIntentIsCurrent(operation)) {
      options.error.value = '审批配置对象或读取上下文已变化，请重新读取后再保存。';
      return false;
    }
    const model = operation.targetModel;
    const parentModel = operation.parentModel;
    const request = operation.request;
    const releaseLoading = beginBooleanActivity(approvalLoading);
    options.error.value = '';
    options.clearMessage();
    try {
      const stepPayload: Parameters<typeof saveApprovalPolicySteps>[0]['steps'] = approvalSteps.value.map((step) => ({
        id: step.id > 0 ? step.id : undefined,
        name: String(step.name || '').trim(),
        approval_scope_key: String(step.approval_scope_key || '').trim(),
        active: true,
        amount_min: normalizeAmountText(step.amount_min) || false,
        amount_max: normalizeAmountText(step.amount_max) || false,
        condition_note: String(step.condition_note || '').trim(),
        note: String(step.note || '').trim(),
      }));
      const nextMode = approvalForm.value.approval_required
        ? String(approvalForm.value.mode || 'single')
        : 'none';
      const rulePayload = {
        approval_required: approvalForm.value.approval_required,
        mode: nextMode,
        manager_scope_key: approvalForm.value.manager_scope_key || '',
      };
      const preview = await diagnoseApprovalPolicyConfig({
        model,
        ...rulePayload,
        steps: stepPayload,
      });
      if (!requestOwner.isCurrent(request) || parentModel !== options.currentModel.value
        || !hasCurrentApprovalReadContext(model)) return false;
      const previewDiagnostics = preview.diagnostics || null;
      approvalDiagnostics.value = previewDiagnostics;
      if (previewDiagnostics?.counts?.blocking) {
        const blocking = (previewDiagnostics.issues || []).find((issue) => issue.blocking);
        options.error.value = blocking?.message || '审批配置存在阻断项，请先处理后再启用。';
        return false;
      }
      const result = await saveApprovalPolicySteps({
        model,
        ...rulePayload,
        steps: stepPayload,
      });
      if (!requestOwner.isCurrent(request) || parentModel !== options.currentModel.value
        || !hasCurrentApprovalReadContext(model)) return false;
      applyApprovalAudit(result);
      loadedApprovalIdentity = request.identityKey;
      await options.loadSurface();
      if (!requestOwner.isCurrent(request) || !hasCurrentApprovalReadContext(model)) return false;
      if (hasCurrentApprovalRead(model)) {
        options.setMessage('审批设置已保存', result.runtime_approval_required ? '当前业务提交后会进入审批。' : '当前业务提交后无需审批。');
      }
      return true;
    } catch (err) {
      if (!requestOwner.isCurrent(request) || !hasCurrentApprovalReadContext(model)) return false;
      if (hasCurrentApprovalRead(model)) {
        options.error.value = err instanceof Error ? err.message : '审批设置保存失败';
      }
      return false;
    } finally {
      releaseLoading();
    }
  }

  function normalizeAmountText(value: unknown): string {
    const text = String(value ?? '').trim();
    if (!text) return '';
    const parsed = Number(text);
    if (!Number.isFinite(parsed) || parsed < 0) return text;
    return String(parsed);
  }

  function approvalStepFromPayload(step: ApprovalPolicyConfigPayload['policy']['steps'][number]): ApprovalStepDraft {
    return {
      key: `step-${step.id || `tmp-${approvalStepTempId += 1}`}`,
      id: Number(step.id || 0),
      name: String(step.name || ''),
      approval_scope_key: String(step.approval_scope_key || ''),
      active: step.active !== false,
      amount_min: step.amount_min ? String(step.amount_min) : '',
      amount_max: step.amount_max ? String(step.amount_max) : '',
      condition_note: String(step.condition_note || ''),
      note: String(step.note || ''),
    };
  }

  function defaultApprovalScopeKey() {
    return approvalForm.value.manager_scope_key || approvalScopeOptions.value[0]?.value || '';
  }

  function addApprovalStep() {
    approvalDiagnostics.value = null;
    approvalSteps.value.push({
      key: `new-step-${approvalStepTempId += 1}`,
      id: 0,
      name: `审批步骤${approvalSteps.value.length + 1}`,
      approval_scope_key: defaultApprovalScopeKey(),
      active: true,
      amount_min: '',
      amount_max: '',
      condition_note: '',
      note: '',
    });
  }

  function removeApprovalStep(index: number) {
    approvalDiagnostics.value = null;
    approvalSteps.value.splice(index, 1);
  }

  function moveApprovalStep(index: number, delta: number) {
    const targetIndex = index + delta;
    if (targetIndex < 0 || targetIndex >= approvalSteps.value.length) return;
    const next = [...approvalSteps.value];
    const [item] = next.splice(index, 1);
    next.splice(targetIndex, 0, item);
    approvalSteps.value = next;
    approvalDiagnostics.value = null;
  }

  function startApprovalStepDrag(index: number, event: DragEvent) {
    approvalStepDragIndex.value = index;
    approvalStepDropIndex.value = index;
    event.dataTransfer?.setData('text/plain', String(index));
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
    }
  }

  function dropApprovalStep(index: number) {
    const from = approvalStepDragIndex.value;
    if (from === null || from === index) {
      clearApprovalStepDrag();
      return;
    }
    const next = [...approvalSteps.value];
    const [item] = next.splice(from, 1);
    next.splice(index, 0, item);
    approvalSteps.value = next;
    approvalDiagnostics.value = null;
    clearApprovalStepDrag();
  }

  function clearApprovalStepDrag() {
    approvalStepDragIndex.value = null;
    approvalStepDropIndex.value = null;
  }

  return {
    approvalTargetModel,
    approvalLoading,
    approvalAudit,
    approvalDiagnostics,
    approvalDiagnosticIssues,
    approvalDiagnosticSummaryText,
    approvalScopeFacts,
    approvalPanelOpen,
    approvalForm,
    approvalSteps,
    approvalStepDragIndex,
    approvalStepDropIndex,
    approvalModeOptions,
    approvalScopeOptions,
    approvalAmountSupported,
    approvalEditorReady,
    approvalAmountMessage,
    approvalPolicyLabel,
    approvalRuntimeText,
    approvalEffectGuideText,
    approvalImpactSummaryText,
    hasApprovalDraftChanges,
    activeApprovalStepCount,
    approvalValidationMessage,
    canSaveApprovalDraft,
    resetApprovalDraft,
    updateApprovalFormField,
    onApprovalRequiredChange,
    enableApprovalWithDefaultStep,
    loadApprovalConfig,
    beginApprovalSaveIntent,
    saveApprovalConfig,
    addApprovalStep,
    removeApprovalStep,
    moveApprovalStep,
    startApprovalStepDrag,
    dropApprovalStep,
    clearApprovalStepDrag,
  };
}
