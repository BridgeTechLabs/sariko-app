import { defineStore } from 'pinia'
import apiVouchers from '@/apis/vouchers/apiVouchers'
import { voucherDiscount } from '@/utils/voucherDiscount'

// Paskulitan vouchers: the wallet, the one picked for the cart, the activation link. The server decides the discount;
// discountFor only shows it before paying (utils/voucherDiscount.js, QĐ-V4).
export const useVoucherStore = defineStore('voucherStore', {
    state() {
        return {
            wallet: null,          // GET /vouchers
            walletFailed: false,
            selectedId: null,      // the voucher picked in the cart
            orderError: null,      // voucher_in_use | voucher_phone_used | voucher_phone_required | voucher_not_applicable, from POST /orders
            activation: null,      // { state: 'ok' | 'invalid' | 'error', email }
        }
    },

    getters: {
        vouchers: (state) => state.wallet?.vouchers || [],
        usable() {
            return this.wallet?.enabled ? this.vouchers.filter(v => v.state === 'ready') : []
        },
        selected() {
            return this.usable.find(v => v.id === this.selectedId) || null
        },
        // the wallet row in Settings: a voucher, or a sign-up still waiting for its email
        showInMenu() {
            return this.vouchers.length > 0 || !!this.wallet?.registered
        },
    },

    actions: {
        async loadWallet() {
            this.walletFailed = false
            try {
                this.wallet = await apiVouchers.getWallet()
                if (!this.selected) this.selectedId = null
            } catch (e) {
                console.error(`voucherStore - loadWallet - ${e}`)
                this.walletFailed = true
            }
        },

        // whole VND; 0 = this voucher can't be used on this cart
        discountFor(voucher, subtotal, deliveryFee) {
            if (!voucher || !this.wallet) return 0
            return voucherDiscount(voucher.value_vnd, subtotal, deliveryFee, this.wallet.vnpay_min_amount_vnd)
        },

        select(id) {
            this.selectedId = id
            this.orderError = null
        },

        // POST /orders refused the voucher: say why above the pay button and let the buyer pick again
        onOrderError(code) {
            this.orderError = code
            this.selectedId = null
            this.loadWallet()
        },

        async activate(token) {
            this.activation = null
            try {
                const res = await apiVouchers.activate(token)
                this.activation = { state: 'ok', email: res.email }
            } catch (e) {
                this.activation = { state: e.response?.status === 404 ? 'invalid' : 'error' }
            }
        },
    },
})
