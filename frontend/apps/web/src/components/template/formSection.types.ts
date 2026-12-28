import type { FieldDescriptor } from '@sc/schema';
import type { CanonicalFormPresentationMode, CanonicalFormRenderMode } from '../../app/presentation/canonicalFormRenderModel';

export type TemplateFieldType =
  | 'char'
  | 'text'
  | 'selection'
  | 'many2one'
  | 'boolean'
  | 'date'
  | 'datetime'
  | 'many2many'
  | 'one2many'
  | string;

export type TemplateSelectOption = {
  id?: string | number;
  value: string | number;
  label: string;
};

export type FormSectionFieldSchema = {
  key: string;
  name: string;
  label: string;
  hideLabel?: boolean;
  password?: boolean;
  type: TemplateFieldType;
  widget?: string;
  nativeLocator?: string;
  occurrenceIndex?: number;
  sourcePosition?: number;
  widgetSemantics?: Record<string, unknown>;
  readonlyEmptyText?: string;
  componentConfig?: Record<string, unknown>;
  componentKey?: string;
  componentReadiness?: 'ready' | 'readable_fallback' | 'fail_closed';
  componentRenderer?: string;
  componentRendererVersion?: string;
  componentSupportedContractVersion?: string;
  contractVersion?: string;
  pageContractVersion?: string;
  componentFallback?: string | null;
  presentationMode?: CanonicalFormPresentationMode;
  renderProfile?: CanonicalFormRenderMode;
  semanticRole?: string;
  sectionNavigationTarget?: string;
  sectionContentKind?: string;
  sectionSourceIdentity?: string;
  required: boolean;
  readonly: boolean;
  auth?: string;
  invalid?: boolean;
  helpText?: string;
  errorText?: string;

  // Declared layout span (1..24 grid units) resolved by the contract
  // projection.  The renderer places the field by this unit only; it never
  // derives a width from a class name, a column enum or a field type.
  span?: number;

  // P0 契约声明：主从关系明细集合每页记录数（relation_entry.page_size）。
  // 由契约投影原样透出；渲染层严格消费，缺失或非法即停机，不再硬编码。
  one2manyPageSize?: unknown;

  favoriteToggle?: {
    occurrenceKey: string;
    name: string;
    label: string;
    active: boolean;
    readonly: boolean;
    descriptor?: FieldDescriptor;
  };

  // Raw value for readonly display or unsupported-field input usage.
  value?: unknown;
  readonlyDisplayText?: string;

  // Original relation identity retained separately from the display text
  // projected into ``value`` for many2one drivers.
  relationValue?: unknown;

  // Value normalized by page layer for direct control binding.
  // For date/datetime, this must already match native input format.
  inputValue?: string | number | boolean | null;
  dateRangeEndField?: string;
  dateRangeEndInputValue?: string | number | boolean | null;

  inputPlaceholder?: string;
  maxLength?: number;
  selectionOptions?: TemplateSelectOption[];
  relationOptions?: TemplateSelectOption[];

  // many2one-only relation entry extension
  relationCreateMode?: 'none' | 'quick' | 'page' | 'dialog';
  relationInlineCreate?: {
    enabled: boolean;
    createOnNoMatch: boolean;
    nameField: string;
    match?: string;
  };
  many2oneCreateToken?: string;
  many2oneSearchToken?: string;
  many2oneOpenToken?: string;
  many2oneTextValue?: string;
  // Transient relation search keyword; never a field value nor a display name.
  relationQueryKeyword?: string;
  many2oneOpenLabel?: string;
  many2oneSearchLabel?: string;
  many2oneCreateLabel?: string;
  many2oneInlineCreateLabel?: string;
  descriptor?: FieldDescriptor;
  fileName?: string;
  digits?: [number, number];
  unit?: {
    kind: 'percent' | 'duration' | 'count' | 'quantity';
    code: string;
    label: string;
  };
  temporal?: {
    kind: 'date' | 'datetime';
    timezoneAuthority: 'user' | 'record' | 'not_applicable';
  };
  currencyField?: string;
  currencyLabel?: string;
};

export type FormSectionFieldChange = {
  occurrenceKey?: string;
  name: string;
  type: TemplateFieldType;
  widget?: string;
  value: string | number | boolean | null;
  action?: 'change' | 'query' | 'commit';
  descriptor?: FieldDescriptor;
  fileName?: string;
  technicalCompanion?: boolean;
  nativeTaxTotals?: Record<string, unknown>;
};

export type FormSectionFieldAction = {
  key: string;
  label: string;
  value: string;
  checked?: boolean;
  disabled?: boolean;
  title?: string;
  raw?: Record<string, unknown>;
};

export type FormSectionFieldActionPayload = {
  field: FormSectionFieldSchema;
  action: FormSectionFieldAction;
};
