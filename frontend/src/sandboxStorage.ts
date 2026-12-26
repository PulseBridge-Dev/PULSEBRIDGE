export const SANDBOX_SESSION_KEY = 'pulsebridge.sandbox.session'
export const SANDBOX_RUN_ID_KEY = 'pulsebridge.sandbox.run_id'

export function browserStorage(): Storage | null {
  try {
    // Remove credentials left by earlier releases from persistent storage.
    window.localStorage.removeItem(SANDBOX_SESSION_KEY)
    window.localStorage.removeItem(SANDBOX_RUN_ID_KEY)
  } catch { /* Storage may be disabled. */ }
  try { return window.sessionStorage } catch { return null }
}

export interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface SandboxSessionState {
  sessionToken: string | null
  runId: string | null
}

export function loadSandboxState(storage: StorageLike | null | undefined): SandboxSessionState {
  if (!storage) return { sessionToken: null, runId: null }
  try {
    return {
      sessionToken: storage.getItem(SANDBOX_SESSION_KEY),
      runId: storage.getItem(SANDBOX_RUN_ID_KEY),
    }
  } catch {
    return { sessionToken: null, runId: null }
  }
}

export function saveSandboxState(
  storage: StorageLike | null | undefined,
  state: SandboxSessionState,
): void {
  if (!storage) return
  try {
    if (state.sessionToken) storage.setItem(SANDBOX_SESSION_KEY, state.sessionToken)
    else storage.removeItem(SANDBOX_SESSION_KEY)
    if (state.runId) storage.setItem(SANDBOX_RUN_ID_KEY, state.runId)
    else storage.removeItem(SANDBOX_RUN_ID_KEY)
  } catch {
    // Ignore storage quota or private-mode errors.
  }
}

export function clearSandboxRunId(storage: StorageLike | null | undefined): void {
  if (!storage) return
  try {
    storage.removeItem(SANDBOX_RUN_ID_KEY)
  } catch {
    // Ignore storage errors.
  }
}
