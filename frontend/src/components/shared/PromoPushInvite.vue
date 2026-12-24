<script>
import { useAuthStore } from '@/stores/auth/authStore'
import { isPushSupported } from '@/composables/pushNotifications'

const DISMISSED_KEY = 'sk_promo_invite_dismissed'   // the day "Not now" was pressed: never asked again on this device

// Invite to event / promotion push (flow 20261212-admin-announcements QĐ-A7): after a Paskulitan sign-up and on a paid order.
export default {
    name: 'PromoPushInvite',

    props: {
        source: { type: String, required: true },   // 'invite_paskulitan' | 'invite_order'
    },

    data() {
        return { dismissed: !!localStorage.getItem(DISMISSED_KEY), busy: false }
    },

    computed: {
        auth() {
            return useAuthStore()
        },
        shown() {
            return !!this.auth.user && this.auth.promoPush === false && !this.dismissed && isPushSupported()
        },
    },

    watch: {
        // Paskulitan shows this screen before its sign-in has finished
        'auth.user.id': {
            immediate: true,
            handler(id) {
                if (id) this.auth.loadPromoPush()
            },
        },
    },

    methods: {
        async turnOn() {
            this.busy = true
            await this.auth.setPromoPush(true, this.source)
            this.busy = false
        },
        notNow() {
            localStorage.setItem(DISMISSED_KEY, new Date().toISOString().slice(0, 10))
            this.dismissed = true
        },
    },
}
</script>

<template>
    <div v-if="shown" class="promo-invite">
        <div class="promo-invite-heading">{{ $t('promo_push.invite_heading') }}</div>
        <div class="promo-invite-text">{{ $t('promo_push.consent_text') }}</div>
        <div class="promo-invite-buttons">
            <q-btn flat no-caps class="promo-invite-later" :label="$t('promo_push.button_not_now')" @click="notNow" />
            <q-btn unelevated no-caps class="promo-invite-on" :loading="busy" :label="$t('promo_push.button_turn_on')"
                @click="turnOn" />
        </div>
    </div>
</template>

<style scoped>
.promo-invite {
    background: var(--bg-surface);
    border-radius: 12px;
    padding: 14px 16px;
    margin: 12px 0;
    text-align: left;
}

.promo-invite-heading {
    font-size: 15px;
    font-weight: 700;
    color: #fff;
}

.promo-invite-text {
    font-size: 13px;
    line-height: 1.4;
    color: rgba(255, 255, 255, 0.7);
    margin-top: 4px;
}

.promo-invite-buttons {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 12px;
}

.promo-invite-later {
    color: #d1d5db;
    border-radius: 10px;
}

.promo-invite-on {
    background: var(--color-accent);
    color: #121b2f;
    font-weight: 700;
    border-radius: 10px;
}
</style>
