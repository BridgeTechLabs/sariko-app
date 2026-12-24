<script>
import { CalendarDays, ShoppingBag, Store, Ticket, Wallet } from 'lucide-vue-next'
import LanguageSwitcher from '@/components/shared/LanguageSwitcher.vue'
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'
import { formatVnd } from '@/utils/priceDisplay'

export default {
    components: { CalendarDays, LanguageSwitcher, ShoppingBag, Store, Ticket, Wallet },

    computed: {
        store() {
            return usePaskulitanStore()
        },
        s() {
            return this.store.status
        },
        total() {
            return formatVnd(this.s.voucher_vnd * this.s.voucher_count)
        },
    },

    watch: {
        // the consent sentence follows the page language (it is the one the backend stores)
        '$i18n.locale'() {
            this.store.reloadStatus()
        },
    },

    mounted() {
        this.store.load()
    },

    methods: { formatVnd },
}
</script>

<template>
    <div class="pk-header">
        <div class="brand">
            <img src="/logo/sariko/sariko_logo_dark_bg_removebg.png" alt="SariKo" class="logo" />
            <span class="tag">{{ $t('paskulitan_page.event_name') }}</span>
            <!-- Only switches the i18n locale: what was typed stays -->
            <LanguageSwitcher class="lang" />
        </div>
        <template v-if="s">
            <h1 class="heading">
                <i18n-t keypath="paskulitan_page.credits_heading" tag="span">
                    <template #amount><b class="amount">{{ total }}</b></template>
                </i18n-t>
            </h1>
            <div class="offer">
                <ul class="offer-list">
                    <li><Ticket :size="18" aria-hidden="true" />{{ $t('paskulitan_page.offer_vouchers', { count: s.voucher_count, voucher: formatVnd(s.voucher_vnd) }) }}</li>
                    <li><ShoppingBag :size="18" aria-hidden="true" />{{ $t('paskulitan_page.offer_per_order') }}</li>
                    <li><Store :size="18" aria-hidden="true" />{{ $t('paskulitan_page.offer_any_seller') }}</li>
                    <li v-if="store.voucherDates"><CalendarDays :size="18" aria-hidden="true" />{{ $t('paskulitan_page.voucher_dates', store.voucherDates) }}</li>
                </ul>
                <div v-if="s.state === 'open' && !store.registered" class="offer-note">
                    <Wallet :size="16" aria-hidden="true" />{{ $t('paskulitan_page.wallet_desc') }}
                </div>
            </div>
        </template>
    </div>
</template>

<style lang="scss" scoped>
.brand {
    display: flex;
    align-items: center;
    gap: 10px;
}

.logo {
    height: 28px;
}

.tag {
    font-size: 12px;
    font-weight: 600;
    color: $accent;
    border: 1px solid $accent;
    border-radius: 999px;
    padding: 2px 10px;
}

.lang {
    margin-left: auto;
    --text-primary: #fff;
}

.heading {
    font-family: $sariko-font-family-primary;
    font-size: 24px;
    font-weight: 700;
    line-height: 1.25;
    margin: 22px 0 6px;
}

.amount {
    color: $accent;
    white-space: nowrap;
}

.offer {
    background: rgba(250, 204, 21, 0.08);
    border: 1px solid rgba(250, 204, 21, 0.35);
    border-radius: 14px;
    padding: 12px 14px;
    margin: 4px 0 18px;
}

.offer-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
}

.offer-list li,
.offer-note {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    font-size: 14px;
    line-height: 1.4;
    color: rgba(255, 255, 255, 0.9);
}

.offer-list svg {
    flex: none;
    color: $accent;
}

.offer-note {
    margin-top: 10px;
    padding-top: 10px;
    border-top: 1px solid rgba(255, 255, 255, 0.1);
    font-size: 13px;
    color: rgba(255, 255, 255, 0.7);
}

.offer-note svg {
    flex: none;
    margin-top: 1px;
}
</style>
