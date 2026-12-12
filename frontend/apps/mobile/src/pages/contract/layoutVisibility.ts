import { asDict } from './primaryRecordSource';

export function hiddenLayoutContainerIds(roots: unknown): ReadonlySet<string> {
  const ids = new Set<string>();
  function visit(nodes: unknown, inheritedHidden: boolean) {
    if (!Array.isArray(nodes)) return;
    for (const node of nodes) {
      const row = asDict(node);
      const hidden = inheritedHidden || row.visible === false;
      if (hidden && typeof row.containerId === 'string' && row.containerId) ids.add(row.containerId);
      visit(row.children, hidden);
    }
  }
  visit(roots, false);
  return ids;
}
