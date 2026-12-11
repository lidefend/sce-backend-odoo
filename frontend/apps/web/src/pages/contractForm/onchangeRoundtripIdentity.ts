/** Compare the entire draft because onchange can derive any output from any input field. */
export function buildOnchangeDraftSnapshot(
  fieldNames: string[],
  comparableValue: (name: string) => string,
): Record<string, string> {
  const snapshot: Record<string, string> = {};
  for (const name of fieldNames) snapshot[name] = comparableValue(name);
  return snapshot;
}

export function matchesOnchangeDraft(
  snapshot: Record<string, string>,
  fieldNames: string[],
  comparableValue: (name: string) => string,
): boolean {
  return Object.keys(snapshot).length === fieldNames.length
    && fieldNames.every((name) => snapshot[name] === comparableValue(name));
}
