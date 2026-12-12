<script>
import { Check, Ticket, UserCheck } from 'lucide-vue-next'
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'
import { formatVnd } from '@/utils/priceDisplay'
import PromoPushInvite from '@/components/shared/PromoPushInvite.vue'

// Screen B: registered. "Register another person" is for the tablet at the party (signs this guest out).
export default {
    components: { Check, Ticket, UserCheck, PromoPushInvite },

    computed: {
        store() {
            return usePaskulitanStore()
        },
    },

    methods: { formatVnd },
}
</script>

<template>
    <div class="pk-card pk-card-center">
        <div class="tick"><Check :size="28" aria-hidden="true" /></div>
        <h2 class="pk-card-heading">{{ $t('paskulitan_page.done_heading') }}</h2>
        <ul class="pk-card-text pk-list">
            <li><Ticket :size="18" aria-hidden="true" />{{ $t('paskulitan_page.done_vouchers', { count: store.status.voucher_count, voucher: formatVnd(store.status.voucher_vnd) }) }}</li>
            <li><UserCheck :size="18" aria-hidden="true" />{{ $t('paskulitan_page.done_account') }}</li>
        </ul>
    </div>
    <PromoPushInvite source="invite_paskulitan" />
    <q-btn flat no-caps class="pk-btn" to="/home" :label="$t('paskulitan_page.button_browse')" />
    <q-btn flat no-caps class="pk-btn-secondary" :label="$t('paskulitan_page.button_register_another')"
        @click="store.registerAnother()" />
    <div v-if="store.error" class="pk-error" role="alert">{{ $t(`paskulitan_page.${store.error.key}`) }}</div>
</template>

<style scoped>
.tick {
    width: 56px;
    height: 56px;
    border-radius: 50%;
    background: rgba(16, 185, 129, 0.15);
    color: #10b981;
    display: grid;
    place-items: center;
    margin: 0 auto 12px;
}
</style>
