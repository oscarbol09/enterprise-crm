/**
 * Build-time feature flags. NEXT_PUBLIC_* values are inlined by Next.js when the bundle is built,
 * so changing them requires a rebuild. Read inside functions so tests can stub the environment.
 */
export function isAiCopilotEnabled(): boolean {
  return process.env.NEXT_PUBLIC_FEATURE_AI_COPILOT === "true";
}
