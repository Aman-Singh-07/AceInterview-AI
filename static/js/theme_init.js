/**
 * AceInterview AI — Early Dual-Theme Initializer (Phase 9E)
 *
 * Loaded synchronously in <head> via external 'self' script (CSP-safe, zero
 * inline JS, zero external dependencies) to resolve and apply the active
 * appearance mode before first paint and prevent Light/Dark flashing.
 *
 * Stores ONLY the appearance choice ('light' | 'dark' | 'system') in
 * localStorage['ace_theme_preference_v1']. Never touches server session state
 * and is intentionally excluded from Start Fresh opportunity cleanup.
 */
(function (global) {
    "use strict";

    const STORAGE_KEY = "ace_theme_preference_v1";
    const VALID_PREFERENCES = Object.freeze(["light", "dark", "system"]);
    const LABELS = Object.freeze({
        light: "Light",
        dark: "Dark",
        system: "System",
    });
    const ICONS = Object.freeze({
        light: "bi-sun",
        dark: "bi-moon-stars",
        system: "bi-circle-half",
    });

    function isValidPreference(val) {
        return typeof val === "string" && VALID_PREFERENCES.indexOf(val) !== -1;
    }

    function readPreference(storage) {
        let store = storage;
        if (store === undefined) {
            try {
                store = global ? global.localStorage : null;
            } catch (_) {
                return "system";
            }
        }
        if (!store || typeof store.getItem !== "function") {
            return "system";
        }
        try {
            const raw = store.getItem(STORAGE_KEY);
            const normalized = typeof raw === "string" ? raw.trim().toLowerCase() : "";
            return isValidPreference(normalized) ? normalized : "system";
        } catch (_) {
            return "system";
        }
    }

    function writePreference(pref, storage) {
        const safePref = isValidPreference(pref) ? pref : "system";
        let store = storage;
        if (store === undefined) {
            try {
                store = global ? global.localStorage : null;
            } catch (_) {
                return false;
            }
        }
        if (!store || typeof store.setItem !== "function") {
            return false;
        }
        try {
            store.setItem(STORAGE_KEY, safePref);
            return true;
        } catch (_) {
            return false;
        }
    }

    function getSystemMediaQuery() {
        try {
            if (global && typeof global.matchMedia === "function") {
                return global.matchMedia("(prefers-color-scheme: dark)");
            }
        } catch (_) {
            return null;
        }
        return null;
    }

    function resolveTheme(preference, mediaQuery) {
        if (preference === "light") return "light";
        if (preference === "dark") return "dark";
        const mq = mediaQuery !== undefined ? mediaQuery : getSystemMediaQuery();
        if (mq && typeof mq.matches === "boolean") {
            return mq.matches ? "dark" : "light";
        }
        // Safe fallback when system preference cannot be determined
        return "light";
    }

    function syncControls(doc, preference, resolvedTheme) {
        if (!doc || typeof doc.querySelectorAll !== "function") return;
        const label = LABELS[preference] || LABELS.system;
        const iconClass = ICONS[preference] || ICONS.system;
        const activeLabelEl = doc.getElementById("theme-active-label");
        if (activeLabelEl) activeLabelEl.textContent = label;
        const activeIconEl = doc.getElementById("theme-active-icon");
        if (activeIconEl) activeIconEl.className = `bi ${iconClass}`;
        const menuBtn = doc.getElementById("theme-menu-btn");
        if (menuBtn) {
            menuBtn.setAttribute(
                "aria-label",
                preference === "system"
                    ? `Appearance: System (${LABELS[resolvedTheme] || resolvedTheme})`
                    : `Appearance: ${label}`
            );
        }
        doc.querySelectorAll("[data-theme-choice]").forEach((btn) => {
            const choice = btn.getAttribute("data-theme-choice");
            const active = choice === preference;
            btn.setAttribute("aria-pressed", active ? "true" : "false");
            btn.classList.toggle("is-selected", active);
        });
    }

    function applyTheme(preference, doc, mediaQuery) {
        const safePref = isValidPreference(preference) ? preference : "system";
        const resolved = resolveTheme(safePref, mediaQuery);
        const targetDoc = doc || (global ? global.document : null);
        if (targetDoc && targetDoc.documentElement) {
            const root = targetDoc.documentElement;
            root.setAttribute("data-bs-theme", resolved);
            root.setAttribute("data-theme-preference", safePref);
            root.style.colorScheme = resolved;
        }
        if (targetDoc) {
            syncControls(targetDoc, safePref, resolved);
        }
        return { preference: safePref, resolved };
    }

    function setPreference(preference) {
        const safePref = isValidPreference(preference) ? preference : "system";
        writePreference(safePref);
        const state = applyTheme(safePref);
        if (global && typeof global.dispatchEvent === "function" && typeof global.CustomEvent === "function") {
            global.dispatchEvent(new global.CustomEvent("ace:theme-change", { detail: state }));
        }
        return state;
    }

    function getState() {
        const preference = readPreference();
        return {
            preference,
            resolved: resolveTheme(preference),
        };
    }

    // Apply immediately before body paint (zero flash)
    const initialPref = readPreference();
    const mq = getSystemMediaQuery();
    applyTheme(initialPref, undefined, mq);

    // Follow OS/browser color-scheme changes dynamically when System is selected
    const handleSystemChange = function () {
        if (readPreference() === "system") {
            const state = applyTheme("system", undefined, mq);
            if (global && typeof global.dispatchEvent === "function" && typeof global.CustomEvent === "function") {
                global.dispatchEvent(new global.CustomEvent("ace:theme-change", { detail: state }));
            }
        }
    };
    if (mq) {
        if (typeof mq.addEventListener === "function") {
            mq.addEventListener("change", handleSystemChange);
        } else if (typeof mq.addListener === "function") {
            mq.addListener(handleSystemChange);
        }
    }

    if (global) {
        global.AceTheme = Object.freeze({
            STORAGE_KEY,
            VALID_PREFERENCES,
            readPreference,
            writePreference,
            resolveTheme,
            applyTheme,
            setPreference,
            getState,
            syncControls,
        });
    }
})(typeof window !== "undefined" ? window : globalThis);
