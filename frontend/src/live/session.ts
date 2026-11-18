import { computed, ref, shallowRef } from "vue";
import { defineStore } from "pinia";
import { liveRequest, LiveApiError, StaleSessionError, liveErrorMessage, type RequestOptions } from "./http";
import type { AuthState } from "./types";

const invalidSessionCodes = new Set(["SESSION_REQUIRED", "SESSION_EXPIRED", "SESSION_REVOKED", "ACCOUNT_DISABLED", "CSRF_INVALID", "ALREADY_AUTHENTICATED"]);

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
    if (next !== principalKey.value) workspaceEpoch.value++;
    principalKey.value = next;
    state.value = result;
  }
  function clear() {
    invalidateCheck();
    if (principalKey.value !== null) workspaceEpoch.value++;
    principalKey.value = null;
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

  function handleFailure(failure: unknown) {
    if (failure instanceof LiveApiError && invalidSessionCodes.has(failure.code)) {
      clear();
      error.value = liveErrorMessage(failure);
    }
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
      clear();
      notifyOtherTabs("logout");
    });
  }
  async function changePassword(currentPassword: string, newPassword: string) {
    await mutate<{ authenticated: false; requiresLogin: true }>("/me/password", "PUT", { currentPassword, newPassword }, () => {
      clear();
      notifyOtherTabs();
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
      const result = await liveRequest<T>(path, { ...options, ...(writing ? { csrfToken } : {}) });
      if (ticket !== revision) throw new StaleSessionError();
      return result;
    } catch (failure) {
      if (ticket === revision) handleFailure(failure);
      throw failure;
    } finally {
      if (writing) {
        busy.value = false;
        if (refreshAfterMutation) { refreshAfterMutation = false; void refresh(); }
      }
    }
  }

  function beginBrowserSync(onExplicitLogout: () => void = () => {}) {
    const onFocus = () => { void refresh(); };
    const onVisible = () => { if (document.visibilityState === "visible") onFocus(); };
    const onSessionChanged = (event: MessageEvent) => {
      if (event.data?.type !== "session-changed") return;
      if (event.data.reason === "logout") {
        onExplicitLogout();
        // A deliberate logout ends the old workspace, even if /me next sees
        // a fresh login for the same person. Focus checks still preserve drafts.
        clear();
      } else invalidateCheck();
      if (busy.value) refreshAfterMutation = true;
      else void refresh();
    };
    if (typeof BroadcastChannel !== "undefined") {
      channel = new BroadcastChannel("qingjuan-live-session");
      channel.addEventListener("message", onSessionChanged);
    }
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisible);
      channel?.close();
      channel = null;
    };
  }

  return { state, user, checking, busy, error, scopeEpoch, workspaceEpoch, principalKey, clear, refresh, ensureSession, login, logout, changePassword, authorizedRequest, beginBrowserSync };
});
