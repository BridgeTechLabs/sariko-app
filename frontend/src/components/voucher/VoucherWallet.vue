<script>
import { Ticket, Mail, ChevronRight } from 'lucide-vue-next';
import { useVoucherStore } from '@/stores/voucher/voucherStore';
import { orderCode } from '@/utils/orderCode';
import { formatVnd } from '@/utils/priceDisplay';

// My vouchers (/account/vouchers): each voucher's state comes from the server (the order that holds it + the dates).
// Same grouped rows as the Settings menu; a voucher held by an order opens that order.

export default {
    components: { Ticket, Mail, ChevronRight },

    computed: {
        store() {
            return useVoucherStore()
        },
        wallet() {
            return this.store.wallet
        },
        // dates as YYYY.MM.DD (Jack 07/12)
        untilText() {
            return (this.wallet.valid_until || '').replaceAll('-', '.')
        },
    },

    methods: {
        formatVnd,
        stateText(v) {
            const date = ((v.state === 'expired' ? this.wallet.valid_until : this.wallet.valid_from) || '').replaceAll('-', '.')
            return this.$t(`voucher_wallet.state_${v.state}`, { code: orderCode(v.order_id), date })
        },
    },

    mounted() {
        this.store.loadWallet()
    },
}
</script>

<template>
    <div>
        <div v-if="store.walletFailed" class="wallet-note">
            {{ $t('voucher_wallet.error_load') }}
            <q-btn flat no-caps dense color="amber" :label="$t('join_page.button_reload')" @click="store.loadWallet()" />
        </div>
        <q-skeleton v-else-if="!wallet" animation="pulse" height="260px" class="wallet-skeleton" />
        <template v-else>
            <div class="section-title">{{ $t('paskulitan_page.event_name') }}</div>
            <div class="menu-group">
                <div v-if="!wallet.vouchers.length" class="menu-item">
                    <div class="menu-icon"><Mail :size="18" aria-hidden="true" /></div>
                    <div class="menu-text">
                        <div class="menu-label">{{ wallet.registered ? $t('voucher_wallet.activate_heading') : $t('voucher_wallet.empty_heading') }}</div>
                        <div class="menu-sub">{{ wallet.registered ? $t('voucher_wallet.activate_hint') : $t('voucher_wallet.empty_hint') }}</div>
                    </div>
                </div>
                <component :is="v.order_id ? 'router-link' : 'div'" v-for="v in wallet.vouchers" :key="v.id"
                    :to="v.order_id ? `/orders/${v.order_id}` : undefined" class="menu-item" :class="{ 'is-ready': v.state === 'ready', 'is-muted': v.state === 'used' || v.state === 'expired' }">
                    <div class="menu-icon"><Ticket :size="18" aria-hidden="true" /></div>
                    <div class="menu-text">
                        <div class="menu-label">
                            {{ formatVnd(v.value_vnd) }}
                            <span v-if="v.state !== 'expired' && untilText" class="expiry">{{ $t('voucher_wallet.badge_expires', { date: untilText }) }}</span>
                        </div>
                        <div class="menu-sub">{{ stateText(v) }}</div>
                    </div>
                    <ChevronRight v-if="v.order_id" :size="16" class="menu-arrow" aria-hidden="true" />
                </component>
            </div>
        </template>
    </div>
</template>

<style lang="scss" scoped>
/* same look as the Settings menu (SettingsMenu.vue) */
.section-title {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-bottom: 8px;
    padding-left: 4px;
}

/* one card per voucher, a small gap between them (Jack 07/12) */
.menu-group {
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.menu-item {
    background: rgb(255, 255, 255, 0.08);
    border-radius: 12px;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 16px;
    text-decoration: none;
    color: var(--text-primary);
}

a.menu-item:hover {
    background: var(--bg-card-hover);
}

.menu-icon {
    width: 24px;
    height: 24px;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.05);
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--text-secondary);
    flex-shrink: 0;
}

.menu-text {
    flex: 1;
}

.menu-label {
    font-size: 14px;
    font-weight: 500;
}

.expiry {
    margin-left: 8px;
    padding: 2px 8px;
    border-radius: 6px;
    background: rgba(255, 255, 255, 0.06);
    color: var(--text-secondary);
    font-size: 12px;
    font-weight: 500;
    vertical-align: 1px;
}

.menu-sub {
    font-size: 13px;
    color: var(--text-secondary);
    margin-top: 2px;
}

.is-ready .menu-icon,
.is-ready .menu-sub {
    color: $accent;
}

/* used / expired stay in the wallet, dimmed (Jack 07/12) */
.is-muted {
    opacity: 0.5;
}

.menu-arrow {
    color: var(--text-muted);
}

.wallet-note {
    color: var(--text-secondary);
    font-size: 13px;
    margin: 10px 4px 0;
}

.wallet-skeleton {
    border-radius: 12px;
}
</style>
