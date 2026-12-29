export type SceneValidationPanelInput = {
  enabled: boolean;
  validationErrors: string[];
  errorCode: string;
  suggestedAction: string;
};

export type SceneValidationPanelVm = {
  code: string;
  message: string;
  hint: string;
  suggestedAction: string;
};

export type SceneValidationPrecheckInput = {
  requiredFields: string[];
  fieldLabels: Record<string, string>;
  isFieldVisible: (field: string) => boolean;
  fieldValue: (field: string) => unknown;
  isMissingValue: (value: unknown, fieldType?: unknown) => boolean;
  /**
   * Resolves the contract field type for one scene-required field. The scene
   * precheck must answer exactly like save-time required validation, which is
   * type aware: a boolean `false` is a real answer while an empty relation
   * (`false`) is still missing. Without the type the two paths drift apart.
   */
  fieldType?: (field: string) => unknown;
  errorCode: string;
};

export function sceneValidationErrorPrefix(errorCode: string) {
  return `${errorCode}:`;
}
export function buildSceneValidationPanel(input: SceneValidationPanelInput): SceneValidationPanelVm | null {
  if (!input.enabled) return null;
  const prefix = sceneValidationErrorPrefix(input.errorCode);
  const rows = input.validationErrors
    .map((item) => String(item || '').trim())
    .filter((item) => item.startsWith(prefix));
  if (!rows.length) return null;
  const normalized = rows
    .map((item) => item.slice(prefix.length).trim())
    .filter(Boolean);
  return {
    code: input.errorCode,
    message: normalized.join('；') || '场景约束校验未通过，请补齐必填字段。',
    hint: '请补齐必填字段后重试。',
    suggestedAction: input.suggestedAction,
  };
}

// Native defaults can be present in mainData without an editable occurrence.
// An explicit clear in the draft always wins over the original value.
export function sceneValidationValue(draft: Record<string, unknown>, mainData: Record<string, unknown>, name: string) {
  return Object.prototype.hasOwnProperty.call(draft, name) ? draft[name] : mainData[name];
}

export function collectSceneValidationPrecheckErrors(input: SceneValidationPrecheckInput): string[] {
  const out: string[] = [];
  for (const field of input.requiredFields) {
    if (!input.isFieldVisible(field)) continue;
    const value = input.fieldValue(field);
    const fieldType = input.fieldType ? input.fieldType(field) : undefined;
    if (input.isMissingValue(value, fieldType)) {
      out.push(`${input.errorCode}: ${input.fieldLabels[field] || field} 为必填项`);
    }
  }
  return Array.from(new Set(out)).slice(0, 5);
}
