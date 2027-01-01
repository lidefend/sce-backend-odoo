import type { FormSectionFieldSchema } from './formSection.types';

export type RelationFieldOption = {
  id: number;
  label: string;
  color?: number | null;
};

export type RelationFieldRow = {
  key: string;
  id?: number | null;
  isNew?: boolean;
  values: Record<string, unknown>;
};

export type RelationFieldColumn = {
  widget?: string;
  widgetSemantics?: Record<string, unknown>;
  name: string;
  label: string;
  ttype: string;
  required: boolean;
  readonly?: boolean;
  invisible?: boolean;
  columnInvisible?: boolean;
  selection?: Array<[string, string]>;
  relation?: string;
  digits?: [number, number];
  currencyField?: string;
  currencyLabel?: string;
  relationReadable?: boolean;
  relationDomainSupported?: boolean;
  relationDependencies?: string[];
  disabledReason?: string;
};

export type RelationFieldInputType = 'text' | 'search' | 'number' | 'url' | 'tel' | 'password' | 'email' | 'date' | 'datetime-local' | 'time';

export type RelationRemovalLabels = {
  remove: string;
  cancelCreate: string;
  restore: string;
  removedSummary: string;
  pendingRemoval: string;
};

export type RelationCandidateStatus = 'loading' | 'empty' | 'ready' | 'failed' | 'denied' | 'unavailable';

export type RelationFieldAdapter = {
  relationCandidateStatus?: (name: string, occurrenceKey?: string) => RelationCandidateStatus | undefined;
  readContext?: Record<string, unknown>;
  busy: boolean;
  showOne2manyErrors: boolean;
  relationKeyword: (name: string, occurrenceKey?: string) => string;
  setRelationKeyword: (name: string, value: string, occurrenceKey?: string) => void;
  closeRelationCandidatePanel: (name: string, occurrenceKey: string) => void;
  relationIds: (name: string) => number[];
  selectedRelationOptions: (name: string) => RelationFieldOption[];
  relationOptionsForField: (name: string, occurrenceKey?: string) => RelationFieldOption[];
  setRelationMultiField: (name: string, target: HTMLSelectElement) => void;
  setRelationIds: (name: string, ids: number[], occurrenceKey?: string) => void;
  /** Current record context (model + res_id) for attachment-field uploads. */
  currentModel?: string;
  currentRecordId?: number;
  /** Resolve the target model of a relation field (e.g. 'ir.attachment'). */
  relationModelOf?: (name: string) => string;
  relationCreateMode: (name: string, occurrenceKey?: string) => 'none' | 'quick' | 'page' | 'dialog';
  relationInlineCreate: (name: string, occurrenceKey?: string) => FormSectionFieldSchema['relationInlineCreate'];
  relationCreateLabel: (name: string) => string;
  relationInlineCreateLabel: (name: string, occurrenceKey?: string) => string;
  canOpenRelationRecord: (name: string) => boolean;
  relationOpenLabel: (name: string) => string;
  relationSearchLabel: (name: string) => string;
  canInlineCreateRelation: (name: string, occurrenceKey?: string) => boolean;
  openRelationCreate: (name: string, occurrenceKey?: string) => void;
  /** 级联维护：按当前关键词创建目标字典记录并勾选关联（many2many）。 */
  quickCreateRelationMany: (name: string, keyword: string, occurrenceKey?: string) => Promise<void>;
  one2manyCanCreate: (name: string) => boolean;
  one2manyCanInlineEdit: (name: string) => boolean;
  one2manyCanUnlink: (name: string) => boolean;
  one2manyCanOpenRow: (name: string, row: RelationFieldRow) => boolean;
  openOne2manyRow: (name: string, row: RelationFieldRow) => void;
  one2manyCreateLabel: (name: string, fieldLabel?: string) => string;
  one2manyRemovalLabels: (name: string, removedCount?: number) => RelationRemovalLabels;
  addOne2manyRow: (name: string, createControlKey?: string) => void;
  one2manySummary: (name: string) => string;
  isOne2manyHydrating: (name: string) => boolean;
  visibleOne2manyRows: (name: string) => RelationFieldRow[];
  one2manyRowStateLabel: (row: RelationFieldRow) => string;
  prepareOne2manyColumns: (name: string) => Promise<void> | void;
  one2manyColumns: (name: string) => RelationFieldColumn[];
  one2manyVisibleColumns?: (name: string) => RelationFieldColumn[];
  one2manyEffectiveColumn: (name: string, row: RelationFieldRow, column: RelationFieldColumn) => RelationFieldColumn;
  one2manyColumnQueryScope: (name: string, rowKey: string, column: RelationFieldColumn) => string;
  queryOne2manyColumnOptions: (name: string, rowKey: string, column: RelationFieldColumn, keyword?: string) => Promise<RelationFieldOption[]>;
  relationRuntimeGeneration?: () => number;
  setOne2manyRowField: (name: string, rowKey: string, column: RelationFieldColumn, value: unknown) => void;
  removeOne2manyRow: (name: string, rowKey: string) => void;
  one2manyRowErrors: (name: string, rowKey: string) => string[];
  one2manyCellError: (name: string, rowKey: string, columnName: string) => string;
  one2manyRowHints: (name: string, row: RelationFieldRow) => string[];
  removedOne2manyRows: (name: string) => RelationFieldRow[];
  restoreOne2manyRow: (name: string, rowKey: string) => void;
  one2manyRowLabel: (name: string, row: RelationFieldRow) => string;
  selectPlaceholder: (label: string) => string;
  one2manyColumnInputType: (column: RelationFieldColumn) => RelationFieldInputType;
  one2manyColumnInputValue: (column: RelationFieldColumn, value: unknown) => string | number;
  one2manyColumnDisplayValue: (column: RelationFieldColumn, value: unknown) => string;
  inputFieldValue: (name: string) => string;
  fieldInputType: (type: string) => RelationFieldInputType;
  inputPlaceholder: (label: string) => string;
  setTextField: (name: string, value: string) => void;
};

export type X2ManyRelationRendererProps = {
  field: FormSectionFieldSchema;
  adapter: RelationFieldAdapter;
};
