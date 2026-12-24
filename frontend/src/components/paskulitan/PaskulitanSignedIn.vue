<script>
import PaskulitanConsent from '@/components/paskulitan/PaskulitanConsent.vue'
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'
import { useAuthStore } from '@/stores/auth/authStore'

// Screen C: signed in, no place yet. Consent only: the account already exists.
export default {
    components: { PaskulitanConsent },

    computed: {
        store() {
            return usePaskulitanStore()
        },
        email() {
            return useAuthStore().user?.email
        },
    },
}
</script>

<template>
    <div class="pk-card">
        <i18n-t keypath="paskulitan_page.signed_in_as" tag="div" class="who">
            <template #email><b>{{ email }}</b></template>
        </i18n-t>
        <PaskulitanConsent />
        <div v-if="store.error" class="pk-error" role="alert">{{ $t(`paskulitan_page.${store.error.key}`) }}</div>
        <q-btn flat no-caps class="pk-btn" :loading="store.submitting" :disable="!store.consent"
            :label="$t('paskulitan_page.button_get_credits')" @click="store.register()" />
    </div>
</template>

<style scoped>
.who {
    font-size: 14px;
    color: #d1d5db;
    word-break: break-all;
}

.who b {
    color: #fff;
}
</style>
