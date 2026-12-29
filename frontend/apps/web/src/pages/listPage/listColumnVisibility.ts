export type ListColumnVisibilityOption = {
  name: string;
  defaultVisible?: boolean;
};

export function listColumnVisibilityBlockReason(
  policy: { allow_visibility?: boolean; locked_columns?: string[] } | undefined,
  field: string,
  lastVisibleColumn?: string,
): string {
  if (policy?.allow_visibility === false) return '当前页面的显示列已固定';
  if (policy?.locked_columns?.includes(field)) return '此列由页面配置固定';
  if (lastVisibleColumn === field) return '至少保留一列';
  return '';
}

export type ListColumnSelectionReason =
  | 'critical_contract'
  | 'explicit_visible'
  | 'responsive_budget'
  | 'explicit_hidden'
  | 'default_hidden'
  | 'responsive_capacity';

export type ListColumnSelectionTrace = {
  field: string;
  visible: boolean;
  reasonCode: ListColumnSelectionReason;
};

export function resolveDesktopListCandidates(options: {
  fields: Array<{ field: string; width: number; nativeFixed?: boolean }>;
  availableWidth: number;
  capacity?: number;
}) {
  const capacity = Math.max(1, Number(options.capacity || 12));
  const fields = options.fields.filter((item) => Boolean(item.field));
  // Native desktop lists may overflow horizontally, but they still respect
  // the explicit product column budget to avoid uncontrolled field sprawl.
  if (fields.length <= capacity) return fields.map((item) => item.field);
  // When only optional fields take us over budget, keep native core columns
  // together. A wider table already supports horizontal scrolling.
  const core = fields.filter(item => item.nativeFixed);
  const retained = core.length <= capacity ? core : [];
  const selected = retained.map(item => item.field);
  let usedWidth = retained.reduce((sum, item) => sum + item.width, 0);
  for (const item of fields) {
    if (selected.includes(item.field)) continue;
    if (selected.length >= capacity) break;
    if (selected.length >= 3 && usedWidth + item.width > options.availableWidth) continue;
    selected.push(item.field);
    usedWidth += item.width;
  }
  return selected.length ? selected : fields.slice(0, 1).map((item) => item.field);
}

export function resolveResponsiveListColumns(options: {
  enabledColumns: string[];
  orderedColumns: string[];
  criticalColumns?: string[];
  defaultVisibility?: Record<string, boolean>;
  visibility?: Record<string, boolean>;
  responsiveCandidates?: string[];
  capacity?: number;
}) {
  const enabled = new Set(options.enabledColumns);
  const ordered = options.orderedColumns.filter((field, index, rows) => enabled.has(field) && rows.indexOf(field) === index);
  const visibility = options.visibility || {};
  const critical = new Set((options.criticalColumns || []).filter((field) => enabled.has(field)));
  const explicitVisible = new Set(ordered.filter((field) => visibility[field] === true));
  const candidates = new Set((options.responsiveCandidates || ordered).filter((field) => enabled.has(field)));
  // A user restoring a collapsed column should not lose another visible field.
  const required = explicitVisible;
  const extra = [...required].filter((field) => !candidates.has(field)).length;
  const capacity = Math.max(1, Number(options.capacity || ordered.length || 1));
  const selected = new Set<string>();

  for (const field of ordered) {
    if (required.has(field)) selected.add(field);
  }
  for (const field of ordered) {
    if (selected.size >= capacity + extra) break;
    if (critical.has(field) && candidates.has(field)) selected.add(field);
  }
  for (const field of ordered) {
    if (selected.size >= capacity + extra && !required.has(field)) continue;
    if (candidates.has(field)) selected.add(field);
  }

  const trace: ListColumnSelectionTrace[] = options.orderedColumns.map((field) => {
    if (visibility[field] === false) return { field, visible: false, reasonCode: 'explicit_hidden' };
    if (!enabled.has(field)) return { field, visible: false, reasonCode: 'default_hidden' };
    if (critical.has(field) && selected.has(field)) return { field, visible: true, reasonCode: 'critical_contract' };
    if (explicitVisible.has(field)) return { field, visible: true, reasonCode: 'explicit_visible' };
    if (selected.has(field)) return { field, visible: true, reasonCode: 'responsive_budget' };
    return { field, visible: false, reasonCode: 'responsive_capacity' };
  });
  return {
    visibleColumns: ordered.filter((field) => selected.has(field)),
    trace,
    requiresOverflow: selected.size > capacity,
  };
}

/** An explicitly empty authorized collection must never revive fallback fields. */
export function resolveListColumnChoices<T>(declared: T[] | undefined, fallback: () => T[]): T[] {
  return Array.isArray(declared) ? declared : fallback();
}

export function resolveEnabledListColumns(
  columns: ListColumnVisibilityOption[] | undefined,
  fallbackColumns: string[],
  visibility: Record<string, boolean> = {},
) {
  const source = Array.isArray(columns) ? columns.map((column) => column.name) : fallbackColumns;
  const defaults = new Map((columns || []).map((column) => [column.name, column.defaultVisible !== false]));
  const enabled = source.filter((name) => {
    if (Object.prototype.hasOwnProperty.call(visibility, name)) return visibility[name] === true;
    return defaults.get(name) !== false;
  });
  return enabled.length ? enabled : source.slice(0, 1);
}

export function prioritizeExplicitlyEnabledListColumns(
  fields: string[],
  defaultVisibility: Record<string, boolean>,
  visibility: Record<string, boolean> = {},
) {
  return fields
    .map((field, index) => ({
      field,
      index,
      explicitlyEnabled: visibility[field] === true && defaultVisibility[field] === false,
    }))
    .sort((left, right) => Number(right.explicitlyEnabled) - Number(left.explicitlyEnabled) || left.index - right.index)
    .map((item) => item.field);
}
