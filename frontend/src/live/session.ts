import { computed, ref, shallowRef } from "vue";
import { defineStore } from "pinia";
import { liveRequest, LiveApiError, StaleSessionError, liveErrorMessage, type RequestOptions } from "./http";
import type { AuthState, LiveUser } from "./types";

const expiredSessionCodes = new Set(["SESSION_REQUIRED", "SESSION_EXPIRED"]);
const revokedSessionCodes = new Set(["SESSION_REVOKED", "ACCOUNT_DISABLED"]);

export const useLiveSession = defineStore("live-session", () => {
  // Authentication and CSRF are deliberately never persisted in browser storage.
  const state = shallowRef<AuthState | null>(null);
  const checking = ref(false);
  const busy = ref(false);
  const error = ref("");
  const scopeEpoch = ref(0);
  const workspaceEpoch = ref(0);
  const principalKey = ref<string | null>(null);
  const user = computed(() => state.value?.user ?? null);
  let revision = 0;
  let currentCheck: Promise<AuthState | null> | null = null;
  let checkController: AbortController | null = null;
  let channel: BroadcastChannel | null = null;
  let refreshAfterMutation = false;
  let checkingTokenMismatch = false;
  let recoveryTarget: ((role: LiveUser["role"]) => string | undefined) | undefined;
  let clearPrivateMemory: (() => void) | undefined;
  let loginRecovery: { owner: string; path: string } | null = null;

  function invalidateCheck() {
    revision++;
    scopeEpoch.value++;
    state.value = null;
    checkController?.abort();
    checkController = null;
    currentCheck = null;
    checking.value = false;
  }

  function apply(result: AuthState) {
    const next = result.authenticated ? `${result.user.id}:${result.user.role}` : null;
    if (next && ((principalKey.value && next !== principalKey.value) || (loginRecovery && next !== loginRecovery.owner))) {
      discardRecovery();
    }
    if (checkingTokenMismatch && next !== null) loginRecovery = null;
    checkingTokenMismatch = false;
    if (next !== principalKey.value) workspaceEpoch.value++;
    principalKey.value = next;
    state.value = result;
  }
  function clear() {
    invalidateCheck();
    checkingTokenMismatch = false;
    if (principalKey.value !== null) workspaceEpoch.value++;
    principalKey.value = null;
  }

  function rememberRecovery() {
    const current = state.value?.user;
    const path = current && recoveryTarget?.(current.role);
    loginRecovery = path && current ? { owner: `${current.id}:${current.role}`, path } : null;
  }
  function discardRecovery() {
    loginRecovery = null;
    clearPrivateMemory?.();
  }
  function finishLoginRecovery() { loginRecovery = null; }
  function loginRecoveryPath() {
    return loginRecovery?.owner === principalKey.value ? loginRecovery.path : undefined;
  }

  function notifyOtherTabs(reason?: "logout") { channel?.postMessage({ type: "session-changed", ...(reason ? { reason } : {}) }); }

  async function refresh(): Promise<AuthState | null> {
    if (busy.value) { refreshAfterMutation = true; return state.value; }
    if (currentCheck) return currentCheck;
    invalidateCheck();
    const ticket = revision;
    const controller = new AbortController();
    checkController = controller;
    checking.value = true;
    error.value = "";
    const run = (async () => {
      try {
        const result = await liveRequest<AuthState>("/me", { signal: controller.signal });
        if (ticket !== revision) return null;
        apply(result);
        return result;
      } catch (failure) {
        if (ticket === revision && !controller.signal.aborted) error.value = liveErrorMessage(failure);
        return null;
      } finally {
        if (ticket === revision) {
          checking.value = false;
          checkController = null;
          currentCheck = null;
        }
      }
    })();
    currentCheck = run;
    return run;
  }

  async function ensureSession() {
    if (currentCheck) return currentCheck;
    return state.value ?? refresh();
  }

  function handleFailure(failure: unknown, businessRequest = false) {
    if (!(failure instanceof LiveApiError)) return;
    const code = failure.code;
    if (businessRequest && code === "CSRF_INVALID") {
      rememberRecovery();
      checkingTokenMismatch = true;
      if (busy.value) {
        invalidateCheck();
        error.value = liveErrorMessage(failure);
        refreshAfterMutation = true;
      } else void refresh();
      return;
    }
    if (expiredSessionCodes.has(code)) {
      if (businessRequest) rememberRecovery();
      else if (principalKey.value) discardRecovery();
    } else if (revokedSessionCodes.has(code)) discardRecovery();
    else if (code !== "CSRF_INVALID" && code !== "ALREADY_AUTHENTICATED") return;
    clear();
    error.value = liveErrorMessage(failure);
  }

  async function mutate<T>(path: string, method: "POST" | "PUT", body: unknown, onSuccess: (result: T) => void): Promise<T> {
    if (busy.value) throw new LiveApiError(0, "OPERATION_PENDING", "请等待当前操作完成。");
    await ensureSession();
    if (busy.value) throw new LiveApiError(0, "OPERATION_PENDING", "请等待当前操作完成。");
    if (!state.value) throw new LiveApiError(0, "SESSION_UNAVAILABLE", error.value || "请先重新确认登录状态。");
    const csrfToken = state.value.csrfToken;
    const ticket = ++revision;
    busy.value = true;
    error.value = "";
    try {
      const result = await liveRequest<T>(path, { method, body, csrfToken });
      if (ticket !== revision) throw new StaleSessionError();
      onSuccess(result);
      return result;
    } catch (failure) {
      if (ticket === revision) handleFailure(failure);
      throw failure;
    } finally {
      busy.value = false;
      if (refreshAfterMutation) {
        // Cross-tab messages invalidate in-flight results. Re-read; never repeat the write.
        refreshAfterMutation = false;
        void refresh();
      }
    }
  }

  async function login(loginName: string, password: string) {
    return mutate<AuthState>("/auth/login", "POST", { loginName, password }, (result) => {
      scopeEpoch.value++;
      apply(result);
      notifyOtherTabs();
    });
  }
  async function logout() {
    await mutate<{ authenticated: false }>("/auth/logout", "POST", undefined, () => {
      discardRecovery();
      clear();
      notifyOtherTabs("logout");
    });
  }
  async function changePassword(currentPassword: string, newPassword: string) {
    await mutate<{ authenticated: false; requiresLogin: true }>("/me/password", "PUT", { currentPassword, newPassword }, () => {
      discardRecovery();
      clear();
      notifyOtherTabs("logout");
    });
  }

  async function authorizedRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
    if (checking.value || error.value || !state.value?.authenticated) throw new StaleSessionError();
    const writing = options.method !== undefined && options.method !== "GET";
    if (writing && busy.value) throw new LiveApiError(0, "OPERATION_PENDING", "请等待当前保存完成。");
    const ticket = revision;
    const csrfToken = state.value.csrfToken;
    if (writing) busy.value = true;
    try {
      const result = await liveRequest<T>(path, { ...options, csrfToken });
      if (ticket !== revision) throw new StaleSessionError();
      return result;
    } catch (failure) {
      if (ticket === revision) handleFailure(failure, true);
      throw failure;
    } finally {
      if (writing) {
        busy.value = false;
        if (refreshAfterMutation) { refreshAfterMutation = false; void refresh(); }
      }
    }
  }

  function beginBrowserSync(onDiscard: () => void = () => {}, currentRecoveryTarget?: (role: LiveUser["role"]) => string | undefined) {
    clearPrivateMemory = onDiscard;
    recoveryTarget = currentRecoveryTarget;
    const onSessionChanged = (event: MessageEvent) => {
      if (event.data?.type !== "session-changed") return;
      if (event.data.reason === "logout") {
        discardRecovery();
        // A deliberate logout ends the old workspace, even if /me next sees
        // a fresh login for the same person.
        clear();
      } else invalidateCheck();
      if (busy.value) {
        checking.value = true;
        refreshAfterMutation = true;
      } else void refresh();
    };
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("qingjuan-live-session");
      channel.addEventListener("message", onSessionChanged);
    }
    return () => {
      channel?.close();
      channel = null;
      clearPrivateMemory = undefined;
      recoveryTarget = undefined;
    };
  }

  return { state, user, checking, busy, error, scopeEpoch, workspaceEpoch, principalKey, clear, refresh, ensureSession, login, logout, changePassword, authorizedRequest, beginBrowserSync, loginRecoveryPath, finishLoginRecovery };
});
