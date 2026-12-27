/**
 * AceInterview AI — Session Lifecycle & Browser Storage Cleanup (Phase 9C-B1)
 *
 * Central reusable helper that clears ONLY this application's four exact
 * browser-local opportunity keys after server-confirmed session deletion or
 * fresh-opportunity upload. Never calls localStorage.clear() or
 * sessionStorage.clear() and handles unavailable/blocked storage safely.
 */
(function (global) {
    "use strict";

    const DEFAULT_LOCAL_STORAGE_KEYS = Object.freeze([
        "ace_practice_drafts_v1",
        "ace_practice_tests_v1",
        "ace_practice_history_v1",
    ]);

    const DEFAULT_SESSION_STORAGE_KEYS = Object.freeze([
        "ace_local_practice_last_run_v1",
    ]);

    const ALLOWED_LOCAL_SET = new Set(DEFAULT_LOCAL_STORAGE_KEYS);
    const ALLOWED_SESSION_SET = new Set(DEFAULT_SESSION_STORAGE_KEYS);

    function filterAllowedKeys(requested, allowedSet, fallbackList) {
        if (!Array.isArray(requested)) return fallbackList;
        return requested.filter((k) => typeof k === "string" && allowedSet.has(k));
    }

    function clearKeysFromStorage(getter, keys, bucketLabel, errors, cleared) {
        let store = null;
        try {
            store = getter();
        } catch (err) {
            errors.push(`${bucketLabel}_unavailable`);
            return;
        }
        if (!store || typeof store.removeItem !== "function") {
            return;
        }
        keys.forEach((key) => {
            try {
                store.removeItem(key);
                cleared.push(key);
            } catch (err) {
                errors.push(`${bucketLabel}_remove_failed:${key}`);
            }
        });
    }

    function clearOpportunityBrowserStorage(keyManifest) {
        const localKeys = filterAllowedKeys(
            keyManifest && keyManifest.localStorage,
            ALLOWED_LOCAL_SET,
            DEFAULT_LOCAL_STORAGE_KEYS
        );
        const sessionKeys = filterAllowedKeys(
            keyManifest && keyManifest.sessionStorage,
            ALLOWED_SESSION_SET,
            DEFAULT_SESSION_STORAGE_KEYS
        );
        const clearedLocal = [];
        const clearedSession = [];
        const errors = [];

        clearKeysFromStorage(
            () => (global ? global.localStorage : null),
            localKeys,
            "localStorage",
            errors,
            clearedLocal
        );
        clearKeysFromStorage(
            () => (global ? global.sessionStorage : null),
            sessionKeys,
            "sessionStorage",
            errors,
            clearedSession
        );

        return {
            ok: errors.length === 0,
            clearedLocal,
            clearedSession,
            errors,
        };
    }

    function getCsrfToken() {
        if (!global || !global.document) return "";
        const meta = global.document.querySelector('meta[name="csrf-token"]');
        return meta ? (meta.getAttribute("content") || "") : "";
    }

    function reportError(message) {
        if (global && typeof global.showToast === "function") {
            global.showToast(message, "danger");
        } else if (global && typeof global.alert === "function") {
            global.alert(message);
        }
    }

    async function startFreshOpportunity(options) {
        const opts = options && typeof options === "object" ? options : {};
        const skipConfirm = Boolean(opts.skipConfirm);
        const confirmMessage =
            opts.confirmMessage ||
            "Start a fresh opportunity? This will delete your current server session, uploaded resume, planner notes, interview/coding results, and local practice drafts, tests, and history for this opportunity.";

        if (!skipConfirm && global && typeof global.confirm === "function") {
            if (!global.confirm(confirmMessage)) {
                return { cancelled: true, ok: false };
            }
        }

        const csrfToken = opts.csrfToken || getCsrfToken();
        const fetchFn = opts.fetchFn || (global && global.fetch ? global.fetch.bind(global) : null);
        if (!fetchFn) {
            const msg = "Unable to contact the server to clear your session. Nothing was deleted.";
            reportError(msg);
            return { ok: false, error: msg };
        }

        let res;
        try {
            res = await fetchFn("/api/session/clear", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "X-CSRFToken": csrfToken,
                },
                body: JSON.stringify({}),
                credentials: "same-origin",
            });
        } catch (err) {
            const msg = "Network error while clearing your session. Your data has not been confirmed deleted.";
            reportError(msg);
            return { ok: false, error: msg };
        }

        let payload = null;
        try {
            if (global && typeof global.parseJsonSafe === "function") {
                payload = await global.parseJsonSafe(res);
            } else {
                payload = await res.json();
            }
        } catch (err) {
            payload = null;
        }

        if (!res.ok || !payload || payload.status !== "success") {
            const msg =
                (payload && payload.message) ||
                "Could not clear your server session. Please try again; local browser data was not cleared.";
            reportError(msg);
            return { ok: false, error: msg, status: res.status };
        }

        const storageResult = clearOpportunityBrowserStorage(payload.cleared_browser_storage_keys);
        const redirectUrl = typeof payload.redirect_url === "string" && payload.redirect_url.startsWith("/")
            ? payload.redirect_url
            : "/upload";

        if (!opts.skipNavigate && global && global.location) {
            global.location.assign(redirectUrl);
        }

        return {
            ok: true,
            redirectUrl,
            storageResult,
        };
    }

    const api = Object.freeze({
        LOCAL_STORAGE_KEYS: DEFAULT_LOCAL_STORAGE_KEYS,
        SESSION_STORAGE_KEYS: DEFAULT_SESSION_STORAGE_KEYS,
        clearOpportunityBrowserStorage,
        startFreshOpportunity,
    });

    if (global) {
        global.AceSessionLifecycle = api;
        if (global.document && typeof global.document.addEventListener === "function") {
            global.document.addEventListener("DOMContentLoaded", () => {
                global.document.querySelectorAll('[data-action="start-fresh-opportunity"]').forEach((btn) => {
                    if (btn.dataset.lifecycleBound === "1") return;
                    btn.dataset.lifecycleBound = "1";
                    btn.addEventListener("click", (e) => {
                        e.preventDefault();
                        if (btn.disabled) return;
                        btn.disabled = true;
                        startFreshOpportunity().finally(() => {
                            btn.disabled = false;
                        });
                    });
                });
            });
        }
    }
})(typeof window !== "undefined" ? window : globalThis);
