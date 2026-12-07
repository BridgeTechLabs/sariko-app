<script>
import { Ticket, Circle, CircleCheck } from 'lucide-vue-next'
import { useVoucherStore } from '@/stores/voucher/voucherStore'
import { useCartStore } from '@/stores/cart/cartStore'
import { useDeliveryStore } from '@/stores/delivery/deliveryStore'
import { formatVnd } from '@/utils/priceDisplay'

// The cart's voucher sheet (like the delivery address sheet): the vouchers ready to use, tap one, OK.
// Tapping the chosen one again clears it.
export default {
    components: { Ticket, Circle, CircleCheck },

    data() {
        return { shown: false, pick: null }
    },

    computed: {
        store() {
            return useVoucherStore()
        },
        discount() {
            const v = this.store.usable[0]
            return this.store.discountFor(v, useCartStore().subtotal, useDeliveryStore().deliveryFee)
        },
    },

    methods: {
        formatVnd,
        open() {
            this.pick = this.store.selectedId
            this.shown = true
        },
        toggle(id) {
            this.pick = this.pick === id ? null : id
        },
        confirm() {
            this.store.select(this.pick)
            this.shown = false
        },
    },
}
</script>

<template>
    <q-dialog v-model="shown" position="bottom">
        <div class="sheet">
            <div class="sheet-title">{{ $t('cart_page.voucher.picker_title') }}</div>
            <div role="radiogroup" class="sheet-list">
                <button v-for="v in store.usable" :key="v.id" type="button" role="radio" :aria-checked="pick === v.id"
                    class="sheet-item" :class="{ picked: pick === v.id }" @click="toggle(v.id)">
                    <span class="item-icon"><Ticket :size="18" aria-hidden="true" /></span>
                    <span class="item-text">
                        <span class="item-label">
                            {{ formatVnd(v.value_vnd) }}
                            <span class="expiry">{{ $t('voucher_wallet.badge_expires', { date: store.wallet.valid_until.replaceAll('-', '.') }) }}</span>
                        </span>
                        <span class="item-sub">{{ $t('cart_page.voucher.discount_line', { amount: formatVnd(discount) }) }}</span>
                    </span>
                    <CircleCheck v-if="pick === v.id" :size="22" class="item-radio picked-radio" aria-hidden="true" />
                    <Circle v-else :size="22" class="item-radio" aria-hidden="true" />
                </button>
            </div>
            <q-btn class="sheet-btn" no-caps :label="$t('cart_page.voucher.button_confirm')" @click="confirm" />
        </div>
    </q-dialog>
</template>

<style lang="scss" scoped>
.sheet {
    width: 100%;
    max-height: 80vh;
    overflow-y: auto;
    padding: 16px 16px calc(16px + env(safe-area-inset-bottom, 0));
    background: var(--bg-main);
    border-radius: 16px 16px 0 0;
}

.sheet-title {
    font-weight: 700;
    font-size: 16px;
    margin-bottom: 12px;
}

.sheet-list {
    display: flex;
    flex-direction: column;
    gap: 8px;
    margin-bottom: 16px;
}

.sheet-item {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    padding: 12px 16px;
    border: 1px solid transparent;
    border-radius: 12px;
    background: rgb(255, 255, 255, 0.08);
    color: var(--text-primary);
    font: inherit;
    text-align: left;
    cursor: pointer;
}

.sheet-item.picked {
    border-color: $accent;
}

.item-icon {
    width: 24px;
    height: 24px;
    border-radius: 10px;
    background: rgba(255, 255, 255, 0.05);
    display: flex;
    align-items: center;
    justify-content: center;
    color: $accent;
    flex-shrink: 0;
}

.item-text {
    flex: 1;
    display: flex;
    flex-direction: column;
}

.item-label {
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
}

.item-sub {
    font-size: 13px;
    color: $accent;
    margin-top: 2px;
}

.item-radio {
    color: var(--text-muted);
    flex-shrink: 0;
}

.picked-radio {
    color: $accent;
}

.sheet-btn {
    width: 100%;
    background-color: $accent;
    color: var(--bg-main);
    padding: 10px 0;
    border-radius: 2rem;
    font-weight: 600;
    font-size: 16px;
}
</style>
