export type OnchangeWidgetStatus = {
  widgetId: string;
  auth: 'none' | 'read' | 'edit' | 'admin';
  readonly: boolean;
  visible: boolean;
  disabled: boolean;
  required: boolean;
  reasonCode: string;
};

export function readOnchangeWidgetStatus(value: unknown, ownedWidgets?: ReadonlySet<string>): OnchangeWidgetStatus[] {
  if (!Array.isArray(value)) return [];
  const counts = new Map<string, number>();
  const statuses: OnchangeWidgetStatus[] = [];
  for (const item of value) {
    if (!item || typeof item !== 'object' || Array.isArray(item)) continue;
    const { widgetId, auth, readonly, visible, disabled, required, reasonCode } = item as Record<string, unknown>;
    if (typeof widgetId !== 'string' || !widgetId || (ownedWidgets && !ownedWidgets.has(widgetId))) continue;
    counts.set(widgetId, (counts.get(widgetId) ?? 0) + 1);
    if ((auth !== 'none' && auth !== 'read' && auth !== 'edit' && auth !== 'admin')
      || typeof readonly !== 'boolean' || typeof visible !== 'boolean'
      || typeof disabled !== 'boolean' || typeof required !== 'boolean') continue;
    statuses.push({ widgetId, auth, readonly, visible, disabled, required, reasonCode: typeof reasonCode === 'string' ? reasonCode : '' });
  }
  return statuses.filter(({ widgetId }) => counts.get(widgetId) === 1);
}
