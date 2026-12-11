export function resolveActionConfirmationMessage(input: {
  advisoryRequired: boolean;
  advisoryMessage: string;
  safetyRequired: boolean;
  safetyMessage: string;
  safetyFallback?: string;
}): string | null | undefined {
  const advisory = input.advisoryMessage.trim();
  if (input.advisoryRequired && !advisory) return undefined;
  if (!input.safetyRequired) return input.advisoryRequired ? advisory : null;

  const safety = input.safetyMessage.trim() || advisory || input.safetyFallback;
  if (!safety) return undefined;
  return [...new Set([safety, ...(input.advisoryRequired ? [advisory] : [])])].join('\n');
}
