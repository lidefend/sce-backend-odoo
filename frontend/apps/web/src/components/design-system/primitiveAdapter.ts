export const SC_PRIMITIVE_KEYS = [
  'ScActionBar',
  'ScIconButton',
  'ScLayout',
  'ScAside',
  'ScHeader',
  'ScContent',
  'ScButton',
  'ScCheckbox',
  'ScRadioGroup',
  'ScRadio',
  'ScInput',
  'ScInputGroup',
  'ScInlineState',
  'ScTextarea',
  'ScSelect',
  'ScDialog',
  'ScDrawer',
  'ScTabs',
  'ScTable',
  'ScBadge',
  'ScTooltip',
  'ScDropdown',
  'ScFormField',
  'ScLoading',
  'ScEmptyState',
  'ScErrorState',
  'ScAutoComplete',
  'ScNumberInput',
  'ScSwitch',
  'ScDatePicker',
  'ScTimePicker',
  'ScUpload',
  'ScForm',
  'ScFormItem',
  'ScCard',
  'ScCollapse',
  'ScDisclosure',
  'ScProgress',
  'ScSkeleton',
  'ScDescriptions',
  'ScList',
  'ScTimeline',
  'ScSteps',
  'ScPagination',
  'ScPopconfirm',
  'ScPopover',
] as const;

export type ScPrimitiveKey = (typeof SC_PRIMITIVE_KEYS)[number];
export type ScPrimitiveSize = 'small' | 'medium' | 'large';
export type ScPrimitiveStatus = 'default' | 'success' | 'warning' | 'error';
export type ScButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';

export interface TDesignButtonPresentation {
  theme: 'default' | 'primary' | 'danger' | 'warning' | 'success';
  variant: 'base' | 'outline' | 'text';
}

export interface ScPrimitiveStateProps {
  size?: ScPrimitiveSize;
  status?: ScPrimitiveStatus;
  disabled?: boolean;
  loading?: boolean;
}

/**
 * Semantic identity contract between the design system and product surfaces.
 *
 * `data-semantic-component` names the semantic component that OWNS the node. It
 * defaults to the primitive name and follows the same precedence as every other
 * Vue attribute: a consumer declaration on a primitive root wins, because the
 * primitives spread `semanticPrimitiveIdentity(...)` before `$attrs`.
 *
 * `data-semantic-primitive` always names the design-system primitive that
 * rendered the node. Without it a consumer that legitimately declares its own
 * owning component on a primitive root would make the primitive itself
 * unaddressable, which is why every primitive publishes both markers.
 *
 * `data-semantic-layer` marks the primitive layer.
 */
export function semanticPrimitiveIdentity(component: ScPrimitiveKey): Record<string, string> {
  return {
    'data-semantic-component': component,
    'data-semantic-primitive': component,
    'data-semantic-layer': 'primitive',
  };
}

export function normalizePrimitiveSize(size?: ScPrimitiveSize): ScPrimitiveSize {
  return size ?? 'medium';
}

export function normalizePrimitiveStatus(status?: ScPrimitiveStatus): ScPrimitiveStatus {
  return status ?? 'default';
}

export function tdesignButtonPresentation(
  variant: ScButtonVariant,
  status: ScPrimitiveStatus = 'default',
): TDesignButtonPresentation {
  if (status === 'success') return { theme: 'success', variant: variant === 'ghost' ? 'text' : 'base' };
  if (status === 'warning') return { theme: 'warning', variant: variant === 'ghost' ? 'text' : 'base' };
  if (status === 'error') return { theme: 'danger', variant: variant === 'ghost' ? 'text' : 'base' };
  if (variant === 'primary') return { theme: 'primary', variant: 'base' };
  if (variant === 'danger') return { theme: 'danger', variant: 'base' };
  if (variant === 'ghost') return { theme: 'default', variant: 'text' };
  return { theme: 'default', variant: 'outline' };
}

export function resolvePrimitiveControlUpdate(input: {
  value: unknown;
  disabled?: boolean;
  readonly?: boolean;
  loading?: boolean;
}): string | null {
  if (input.disabled || input.readonly || input.loading) return null;
  return String(input.value ?? '');
}

export function selectPopupVisibilityEvent(visible: unknown, trigger?: string) {
  return {
    visible: Boolean(visible),
    trigger: String(trigger || 'component-sync'),
  };
}

/** Component drivers may wrap native focus/keyboard events in a context. */
export function resolvePrimitiveNativeEvent(context: unknown): Event | undefined {
  if (context instanceof Event) return context;
  const event = (context as { e?: unknown } | null)?.e;
  return event instanceof Event ? event : undefined;
}

// Drivers can deliver a DOM event directly, in { e }, or as (value, { e }).
// Keep event identity for Vue modifiers and coalesce overlapping driver callbacks.
export function createPrimitiveKeyboardHandler(emit: {
  (type: 'keydown', event: KeyboardEvent): void;
  (type: 'keyup', event: KeyboardEvent): void;
}) {
  const delivered = new WeakSet<KeyboardEvent>();
  let composingEnter = false;
  let consumedEnter = false;
  return (value: unknown, context?: unknown) => {
    const event = resolvePrimitiveNativeEvent(context) ?? resolvePrimitiveNativeEvent(value);
    if (!(event instanceof KeyboardEvent) || delivered.has(event)) return;
    delivered.add(event);
    if (event.key === 'Enter') {
      if (event.type === 'keydown' && !event.repeat) {
        composingEnter = event.isComposing || event.keyCode === 229;
        consumedEnter = false;
      }
      // The IME may have closed by keyup. Never turn its confirmation into a command.
      if (composingEnter || event.isComposing || event.keyCode === 229) {
        if (event.type === 'keyup') composingEnter = false;
        return;
      }
      if (event.repeat) {
        // Preserve native textarea newlines unless the shortcut consumed the first press.
        if (consumedEnter) event.preventDefault();
        return;
      }
    }
    if (event.type === 'keydown') {
      emit('keydown', event);
      if (event.key === 'Enter') consumedEnter = event.defaultPrevented;
    } else if (event.type === 'keyup') {
      emit('keyup', event);
    }
  };
}

export function tdesignTabsSize(size?: ScPrimitiveSize): 'medium' | 'large' {
  return normalizePrimitiveSize(size) === 'large' ? 'large' : 'medium';
}

export interface ScDropdownOptionInput {
  reasonMessage?: string;
  value: string | number;
  label: string;
  disabled?: boolean;
  loading?: boolean;
}

export function tdesignDropdownOptions(items: readonly ScDropdownOptionInput[]) {
  return items.map((item) => ({
    value: item.value,
    content: item.label,
    ...(item.reasonMessage ? { reasonMessage: item.reasonMessage } : {}),
    disabled: Boolean(item.disabled || item.loading),
    ...(item.loading ? { loading: true } : {}),
  }));
}
