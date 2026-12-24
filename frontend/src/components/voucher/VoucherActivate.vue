<script>
import { Check, Ticket, Link2Off } from 'lucide-vue-next'
import { useVoucherStore } from '@/stores/voucher/voucherStore'
import { SUPPORT_EMAIL } from '@/utils/support'
import LanguageSwitcher from '@/components/shared/LanguageSwitcher.vue'

// The link in the Paskulitan email (/vouchers/activate#<token>). The token sits after "#", which the browser never sends,
// so no server log keeps it (BM3). Nothing happens until the guest taps the button: mail scanners open links (and may
// run the page) before the guest does (QA spec #5). No sign-in needed.
export default {
    components: { Check, Ticket, Link2Off, LanguageSwitcher },

    data() {
        return { busy: false }
    },

    computed: {
        store() {
            return useVoucherStore()
        },
        token() {
            return this.$route.hash.slice(1)
        },
        result() {
            return this.store.activation
        },
        supportMailto() {
            return `mailto:${SUPPORT_EMAIL}`
        },
    },

    methods: {
        async activate() {
            this.busy = true
            await this.store.activate(this.token)
            this.busy = false
        },
    },
}
</script>

<template>
  <div>
    <div class="brand">
        <img src="/logo/sariko/sariko_logo_dark_bg_removebg.png" alt="SariKo" class="logo" />
        <LanguageSwitcher class="lang" />
    </div>
    <div v-if="result?.state === 'ok'">
        <div class="pk-card pk-card-center">
            <div class="badge badge-ok"><Check :size="28" aria-hidden="true" /></div>
            <h2 class="pk-card-heading">{{ $t('voucher_activate.done_heading') }}</h2>
            <p class="pk-card-text">{{ $t('voucher_activate.done_text', { email: result.email }) }}</p>
        </div>
        <q-btn flat no-caps class="pk-btn" to="/home" :label="$t('voucher_activate.button_browse')" />
    </div>
    <div v-else-if="!token || result?.state === 'invalid'">
        <div class="pk-card pk-card-center">
            <div class="badge badge-off"><Link2Off :size="28" aria-hidden="true" /></div>
            <h2 class="pk-card-heading">{{ $t('voucher_activate.invalid_heading') }}</h2>
            <p class="pk-card-text">{{ $t('voucher_activate.invalid_text') }}</p>
        </div>
        <q-btn flat no-caps class="pk-btn" :href="supportMailto" :label="$t('voucher_activate.button_support')" />
    </div>
    <div v-else>
        <div class="pk-card pk-card-center">
            <div class="badge badge-ok"><Ticket :size="28" aria-hidden="true" /></div>
            <h2 class="pk-card-heading">{{ $t('voucher_activate.start_heading') }}</h2>
            <p class="pk-card-text">{{ $t('voucher_activate.start_text') }}</p>
        </div>
        <q-btn flat no-caps class="pk-btn" :loading="busy" :label="$t('voucher_activate.button_activate')" @click="activate" />
        <div v-if="result?.state === 'error'" class="pk-error" role="alert">{{ $t('voucher_activate.error_network') }}</div>
    </div>
  </div>
</template>

<style scoped>
.brand {
    display: flex;
    align-items: center;
    margin-bottom: 24px;
}

.logo {
    height: 28px;
}

.lang {
    margin-left: auto;
    --text-primary: #fff;
}

.badge {
    width: 56px;
    height: 56px;
    border-radius: 50%;
    display: grid;
    place-items: center;
    margin: 0 auto 12px;
}

.badge-ok {
    background: rgba(250, 204, 21, 0.15);
    color: #facc15;
}

.badge-off {
    background: rgba(255, 255, 255, 0.08);
    color: rgba(255, 255, 255, 0.7);
}
</style>
