<script>
import SignupInputFields from '@/components/auth/form-signup/SignupInputFields.vue'
import PaskulitanConsent from '@/components/paskulitan/PaskulitanConsent.vue'
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'
import { useAuthStore } from '@/stores/auth/authStore'
import { mountTurnstile, removeTurnstile } from '@/composables/turnstile'

// Screen A: not signed in. The app's sign-up fields + consent + Turnstile, sent to POST /paskulitan/signup.
export default {
    components: { SignupInputFields, PaskulitanConsent },

    data() {
        return { captchaFailed: false }
    },

    computed: {
        store() {
            return usePaskulitanStore()
        },
        auth() {
            return useAuthStore()
        },
        canSend() {
            return this.store.consent && this.store.turnstileToken && this.auth.inputSignUpFullName
                && this.auth.inputSignUpEmail && this.auth.inputSignUpPassword
        },
        signInRoute() {
            return { name: 'signin', query: { redirect: '/paskulitan' } }
        },
    },

    watch: {
        'auth.inputSignUpEmail'() {
            if (this.store.error?.field === 'email') this.store.error = null
        },
    },

    async mounted() {
        this.captchaFailed = !(await mountTurnstile(this.$refs.captcha, this.store, () => this.unmounted))
    },

    beforeUnmount() {
        this.unmounted = true
        removeTurnstile(this.store)
        // shared tablet: the next guest must not find the last one's name / email / password typed in
        this.auth.$patch({ inputSignUpFullName: '', inputSignUpEmail: '', inputSignUpPassword: '' })
    },
}
</script>

<template>
    <q-form class="pk-card" @submit.prevent="store.signup()">
        <SignupInputFields>
            <template #after-email>
                <div v-if="store.error?.field === 'email'" class="pk-error email-error" role="alert">
                    {{ $t(`paskulitan_page.${store.error.key}`) }}
                    <router-link v-if="store.error.signIn" :to="signInRoute" class="pk-link">{{ $t('paskulitan_page.link_sign_in') }}</router-link>
                </div>
            </template>
        </SignupInputFields>

        <PaskulitanConsent />

        <div ref="captcha" />
        <div v-if="captchaFailed" class="pk-error" role="alert">{{ $t('join_page.error_captcha_load') }}</div>
        <div v-if="store.error && store.error.field !== 'email'" class="pk-error" role="alert">
            {{ $t(`paskulitan_page.${store.error.key}`) }}
        </div>

        <q-btn flat no-caps type="submit" class="pk-btn" :loading="store.submitting" :disable="!canSend"
            :label="$t('paskulitan_page.button_get_credits')" />
    </q-form>

    <div class="alt">
        {{ $t('paskulitan_page.sign_in_prompt') }}
        <router-link :to="signInRoute" class="pk-link">{{ $t('paskulitan_page.link_sign_in') }}</router-link>
    </div>
</template>

<style lang="scss" scoped>
.email-error {
    margin: -4px 0 10px;
}

.alt {
    text-align: center;
    font-size: 13px;
    color: rgba(255, 255, 255, 0.55);
    margin-top: 16px;
}
</style>
