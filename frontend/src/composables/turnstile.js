// Cloudflare Turnstile for public forms (/join, /paskulitan). The widget writes its token into the given store's
// turnstileToken and keeps its id in turnstileWidgetId.
const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
let scriptPromise = null

function loadScript() {
    if (window.turnstile) return Promise.resolve()
    if (!scriptPromise) {
        scriptPromise = new Promise((resolve, reject) => {
            const s = document.createElement('script')
            s.src = SCRIPT_SRC
            s.async = true
            s.onload = resolve
            s.onerror = () => { scriptPromise = null; reject(new Error('turnstile script')) }
            document.head.appendChild(s)
        })
    }
    return scriptPromise
}

// Resolves false when the widget can't be shown (no site key, script blocked). isGone() true = the component
// unmounted while the script loaded.
export async function mountTurnstile(el, store, isGone = () => false) {
    const sitekey = import.meta.env.VITE_TURNSTILE_SITE_KEY
    if (!sitekey) return false
    try {
        await loadScript()
    } catch {
        return false
    }
    if (isGone()) return true
    store.turnstileWidgetId = window.turnstile.render(el, {
        sitekey,
        theme: 'dark',
        callback: (token) => { store.turnstileToken = token },
        'expired-callback': () => { store.turnstileToken = null },
        'error-callback': () => { store.turnstileToken = null },
    })
    return true
}

// A token passes Cloudflare once: after any send that did not succeed, get a fresh one.
export function resetTurnstile(store) {
    store.turnstileToken = null
    try {
        if (window.turnstile && store.turnstileWidgetId !== null) window.turnstile.reset(store.turnstileWidgetId)
    } catch { /* widget gone */ }
}

export function removeTurnstile(store) {
    try {
        if (window.turnstile && store.turnstileWidgetId !== null) window.turnstile.remove(store.turnstileWidgetId)
    } catch { /* already gone */ }
    store.turnstileWidgetId = null
    store.turnstileToken = null
}
