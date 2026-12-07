import { defineStore } from 'pinia'
import apiPaskulitan from '@/apis/paskulitan/apiPaskulitan'
import { useAuthStore } from '@/stores/auth/authStore'
import { i18n } from '@/plugins/i18n'
import { resetTurnstile } from '@/composables/turnstile'
import { formatVnTime } from '@/utils/vnTime'

// Backend error code -> where the page shows it and which text (paskulitan_page.<key>).
const ERRORS = {
    already_registered: { field: 'email', key: 'error_already_registered' },
    email_taken: { field: 'email', key: 'error_email_taken', signIn: true },
    invalid_email: { field: 'email', key: 'error_email_invalid' },
    captcha_failed: { field: 'captcha', key: 'error_captcha' },
}

// Paskulitan 2026 credit sign-up. The name / email / password fields are the app's sign-up fields (authStore).
export const usePaskulitanStore = defineStore('paskulitanStore', {
    state() {
        return {
            status: null,           // GET /paskulitan/status
            statusFailed: false,
            registered: false,
            registeredEmail: '',
            consent: false,
            turnstileToken: null,
            turnstileWidgetId: null,
            submitting: false,
            error: null,            // { field: 'email' | 'captcha' | 'form', key, signIn }
        }
    },

    getters: {
        apiLocale: () => (i18n.global.locale === 'vi' ? 'vi' : 'en-PH'),
        // { from, until } in the page language, or null while the dates are not announced
        voucherDates(state) {
            const s = state.status
            if (!s?.voucher_valid_from || !s.voucher_valid_until) return null
            // "14 Dec 2026" / "14/12/2026": one line on a phone; Vietnamese month names read badly ("14 thg 12, 2026")
            const format = i18n.global.locale === 'vi' ? { day: '2-digit', month: '2-digit', year: 'numeric' }
                : { day: 'numeric', month: 'short', year: 'numeric' }
            const day = (d) => formatVnTime(`${d}T00:00+07:00`, format)
            return { from: day(s.voucher_valid_from), until: day(s.voucher_valid_until) }
        },
    },

    actions: {
        async load() {
            // shared tablet: never show the last guest's card, email, consent tick or error
            this.$patch({ status: null, statusFailed: false, registered: false, registeredEmail: '', consent: false, error: null })
            try {
                this.status = await apiPaskulitan.getStatus(this.apiLocale)
                const authStore = useAuthStore()
                if (authStore.user) {
                    this.registered = (await apiPaskulitan.getMe()).registered
                    if (this.registered) this.registeredEmail = authStore.user.email
                }
            } catch (e) {
                console.error(`paskulitanStore - load - ${e}`)
                this.statusFailed = true
            }
        },

        // The consent sentence shown is the one the backend stores, so it follows the page language.
        async reloadStatus() {
            try {
                this.status = await apiPaskulitan.getStatus(this.apiLocale)
            } catch (e) {
                console.error(`paskulitanStore - reloadStatus - ${e}`)
            }
        },

        async _send(request) {
            this.submitting = true
            this.error = null
            try {
                await request()
                return true
            } catch (e) {
                const code = e?.response?.data?.detail?.code
                if (code === 'full' || code === 'not_open') {
                    await this.reloadStatus()     // the page turns into the closed / full card
                } else if (!e?.response) {
                    this.error = { field: 'form', key: 'error_network' }
                } else {
                    this.error = ERRORS[code] || { field: 'form', key: 'error_generic' }
                }
                return false
            } finally {
                this.submitting = false
            }
        },

        async signup() {
            const authStore = useAuthStore()
            if (this.submitting || !authStore.validateAllFields('signup') || !this.consent || !this.turnstileToken) return
            const email = authStore.inputSignUpEmail.trim()
            const password = authStore.inputSignUpPassword
            const ok = await this._send(() => apiPaskulitan.signup({
                fullname: authStore.inputSignUpFullName,
                email,
                password,
                consent: true,
                locale: this.apiLocale,
                turnstile_token: this.turnstileToken,
            }))
            if (!ok) {
                resetTurnstile(this)
                return
            }
            this.registered = true
            this.registeredEmail = email
            try {
                await authStore.signIn(email, password)
            } catch (e) {
                // The account and the place exist; the guest can still sign in later.
                console.error(`paskulitanStore - signup - sign-in failed: ${e}`)
            }
            authStore.inputSignUpPassword = ''
        },

        async register() {
            if (this.submitting || !this.consent) return
            if (await this._send(() => apiPaskulitan.register({ consent: true, locale: this.apiLocale }))) {
                this.registered = true
                this.registeredEmail = useAuthStore().user?.email || ''
            }
        },

        // Tablet at the party: sign the last guest out and give the next one an empty form.
        async registerAnother() {
            try {
                await useAuthStore().signOut()
            } catch (e) {
                console.error(`paskulitanStore - registerAnother - ${e}`)
                this.error = { field: 'form', key: 'error_network' }   // still signed in: don't hand over the form
                return
            }
            this.$patch({ registered: false, registeredEmail: '', consent: false, error: null })
            await this.reloadStatus()
        },
    },
})
