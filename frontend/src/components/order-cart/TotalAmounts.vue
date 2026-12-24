<script>
import { ScanBarcode, AlertCircle, Calendar, Clock, Ticket, ChevronRight } from 'lucide-vue-next';
import VoucherPicker from '@/components/voucher/VoucherPicker.vue';
import { mapGetters, mapState } from 'pinia';
import { useCartStore } from '@/stores/cart/cartStore.js';
import { useOrderStore } from '@/stores/order/orderStore.js';
import { useAuthStore, BUYER_MISSING_ROUTES } from '@/stores/auth/authStore.js';
import { useDeliveryStore } from '@/stores/delivery/deliveryStore.js';
import { useVoucherStore } from '@/stores/voucher/voucherStore';
import { formatVnd } from '@/utils/priceDisplay';

export default {
    components: {
        ScanBarcode, AlertCircle, Calendar, Clock, Ticket, ChevronRight, VoucherPicker
    },

    data() {
        return {
            submitting: false,
            // Per order (Luật TMĐT Điều 12): resets every time the cart page opens
            agreed: false,
            deliveryDate: null,
            deliveryTime: null,
        }
    },

    computed: {
        ...mapGetters(useCartStore, ['subtotalText', 'subtotal', 'maxPreorderDay', 'unavailableNames', 'hasOptionProblem', 'minShortByFood']),
        ...mapState(useCartStore, ['cartItems', 'note', 'cart']),

        deliveryStore() {
            return useDeliveryStore()
        },
        deliveryFeeText() {
            return this.deliveryStore.deliveryFeeText
        },
        deliveryFee() {
            return this.deliveryStore.deliveryFee
        },
        quotationLoading() {
            return this.deliveryStore.quotationLoading
        },
        quotationError() {
            return this.deliveryStore.quotationError
        },
        voucherStore() {
            return useVoucherStore()
        },
        // the "Voucher" row: hidden when no voucher fits this cart (all are worth the same, so the first one tells)
        voucherOffer() {
            const v = this.voucherStore.usable[0]
            return v && this.voucherStore.discountFor(v, this.subtotal, this.deliveryFee) > 0 ? v : null
        },
        discount() {
            return this.voucherStore.discountFor(this.voucherStore.selected, this.subtotal, this.deliveryFee)
        },
        // part of the voucher is not used: it covers dishes only, and VNPay keeps its minimum (QĐ-V4)
        voucherNote() {
            const v = this.voucherStore.selected
            if (!this.discount || this.discount >= v.value_vnd) return ''
            const unused = formatVnd(v.value_vnd - this.discount)
            return this.$t(this.discount === this.subtotal ? 'cart_page.voucher.note_dishes_only' : 'cart_page.voucher.note_unused', { amount: unused })
        },
        totalAmount() {
            return this.subtotal + this.deliveryFee - this.discount
        },
        totalAmountText() {
            return new Intl.NumberFormat('vi-VN').format(this.totalAmount) + ' ₫'
        },
        isPreorder() {
            return this.maxPreorderDay > 0
        },
        deliveryAppointment() {
            if (!this.deliveryDate || !this.deliveryTime) return null
            return `${this.deliveryDate} ${this.deliveryTime}`
        },
        minAppointmentDatetime() {
            const d = new Date()
            d.setDate(d.getDate() + this.maxPreorderDay)
            return d
        },
        // local (Vietnam) date like the hour / minute limits below; toISOString gave the UTC date, so from
        // 00:00 to 07:00 any time on the next day passed and the server refused it (T127)
        minAppointmentDate() {
            const d = this.minAppointmentDatetime
            return `${d.getFullYear()}/${String(d.getMonth() + 1).padStart(2, '0')}/${String(d.getDate()).padStart(2, '0')}`
        },
        validationIssues() {
            const auth = useAuthStore()
            // same list as the home banner (authStore.buyerMissing)
            const issues = auth.buyerMissing.map((k) => ({ msg: this.$t(`cart_page.validation.missing_${k}`), route: BUYER_MISSING_ROUTES[k] }))
            if (this.unavailableNames.length) issues.push({ msg: this.$t('cart_page.validation.remove_unavailable', { names: this.unavailableNames.join(', ') }), route: null })
            if (this.hasOptionProblem) issues.push({ msg: this.$t('cart_page.validation.fix_options'), route: null })
            if (Object.keys(this.minShortByFood).length) issues.push({ msg: this.$t('cart_page.validation.min_quantity'), route: null })
            if (this.isPreorder && !this.deliveryAppointment) issues.push({ msg: this.$t('cart_page.validation.missing_appointment'), route: null })
            return issues
        },
        canPlaceOrder() {
            return this.cartItems.length > 0 && !this.submitting && !this.quotationLoading && this.validationIssues.length === 0 && this.agreed
        },
        appointmentDateOptions() {
            return (dateStr) => dateStr >= this.minAppointmentDate
        },
        appointmentTimeOptions() {
            return (hr, min) => {
                if (!this.deliveryDate) return false
                if (this.deliveryDate.replace(/\//g, '-') > this.minAppointmentDate.replace(/\//g, '-')) return true
                const minHr = this.minAppointmentDatetime.getHours()
                const minMin = this.minAppointmentDatetime.getMinutes()
                if (min === null) return hr >= minHr
                if (hr > minHr) return true
                if (hr === minHr) return min >= minMin
                return false
            }
        },
    },

    watch: {
        validationIssues() {
            this.$nextTick(this._updateHeight)
        },
        deliveryDate() {
            this.deliveryTime = null
        },
    },

    methods: {
        formatVnd,
        _updateHeight() {
            const h = this.$refs?.totalAmountsRef?.offsetHeight || 0
            document.documentElement.style.setProperty('--total-amount-height', `${h}px`)
        },
        async onPlaceOrder() {
            if (this.submitting || this.validationIssues.length > 0 || !this.agreed) return
            this.submitting = true
            try {
                const authStore = useAuthStore()
                const address = authStore.inputAddress || authStore.user?.address || ''
                const lat = authStore.inputLat || null
                const lon = authStore.inputLon || null

                const deliveryOpts = {}
                if (lat != null) deliveryOpts.delivery_lat = lat
                if (lon != null) deliveryOpts.delivery_lon = lon
                if (this.deliveryFee) deliveryOpts.delivery_fee = this.deliveryFee
                if (this.deliveryStore.quotation?.quotation_id) {
                    deliveryOpts.quotation_id = this.deliveryStore.quotation.quotation_id
                }
                // The chosen address's receiver: the driver calls them, not the buyer's profile
                if (authStore.inputReceiverName) deliveryOpts.receiver_name = authStore.inputReceiverName
                if (authStore.inputReceiverPhone) deliveryOpts.receiver_phone = authStore.inputReceiverPhone
                if (authStore.inputDeliveryNote) deliveryOpts.delivery_note = authStore.inputDeliveryNote
                if (this.discount) deliveryOpts.voucher_id = this.voucherStore.selected.id

                const orderStore = useOrderStore()
                const appt = this.isPreorder && this.deliveryDate && this.deliveryTime
                    ? new Date(`${this.deliveryDate.replace(/\//g, '-')}T${this.deliveryTime}:00`).toISOString()
                    : null
                const order = await orderStore.placeOrder('delivery', address, this.note || null, deliveryOpts, appt)
                if (order) {
                    const cartStore = useCartStore()
                    cartStore.$reset()
                    this.deliveryStore.reset()
                    this.voucherStore.select(null)

                    // Open VNPay payment in new tab
                    try {
                        const payUrl = await orderStore.createPaymentLink(order.id)
                        if (payUrl) {
                            window.location.href = payUrl
                        }
                    } catch (payErr) {
                        console.error('VNPay payment URL failed:', payErr)
                    }

                    this.$router.push({ name: 'order-confirmation', params: { orderId: order.id } })
                }
            } catch (e) {
                console.error(e)
                // The error toast (translated) comes from axiosPolicy
                if (e.detail?.delivery_fee != null) {
                    // Server re-quoted a different fee: show it, buyer places the order again
                    this.deliveryStore.quotation = {
                        ...this.deliveryStore.quotation,
                        total_fee: e.detail.delivery_fee,
                        quotation_id: e.detail.quotation_id,
                    }
                    return
                }
                if (e.detail?.code?.startsWith('voucher_')) {
                    this.voucherStore.onOrderError(e.detail.code)   // the cart stays as it is
                    return
                }
                const cartStore = useCartStore()
                await cartStore.refreshCart()
            } finally {
                this.submitting = false
            }
        }
    },

    mounted() {
        this._updateHeight()
        this.voucherStore.orderError = null
        this.voucherStore.loadWallet()

        // Fetch delivery quotation if cart has items
        if (this.cart && this.cartItems.length > 0) {
            const authStore = useAuthStore()
            const lat = authStore.inputLat
            const lon = authStore.inputLon
            const sellerId = this.cart?.seller_id
            const address = authStore.inputAddress
            if (sellerId && lat && lon && address) {
                this.deliveryStore.getQuotation(sellerId, lat, lon, address)
            }
        }
    }
}
</script>

<template>
    <div ref='totalAmountsRef' class="container">
        <div class="subtotal-section">
            <div class="title sub-color">
                {{ $t('cart_page.section_total_amount.title_subtotal')  }}
            </div>
            <div class="price-text">
                {{ subtotalText }}
            </div>
        </div>

        <div class="subtotal-section">
            <div class="title sub-color">
                {{ $t('cart_page.section_total_amount.title_estimated_delivery_fee')  }}
            </div>
            <div class="price-text sub-color">
                <q-spinner-dots v-if="quotationLoading" color="amber" size="16px" />
                <span v-else>{{ deliveryFeeText }}</span>
            </div>
        </div>

        <template v-if="voucherOffer">
            <button type="button" class="voucher-line" @click="$refs.picker.open()">
                <Ticket :size="18" class="voucher-icon" aria-hidden="true" />
                <span class="voucher-label">{{ $t('cart_page.voucher.label') }}</span>
                <span v-if="discount" class="voucher-amount">-{{ formatVnd(discount) }}</span>
                <span v-else class="voucher-hint">{{ $t('cart_page.voucher.hint_choose') }}</span>
                <ChevronRight :size="16" class="voucher-arrow" aria-hidden="true" />
            </button>
            <div v-if="voucherNote" class="voucher-note">{{ voucherNote }}</div>
            <VoucherPicker ref="picker" />
        </template>

        <div class="dashed-line" />

        <div class="subtotal-section">
            <div class="title-total">
                {{ $t('cart_page.section_total_amount.title_total_amount')  }}
            </div>
            <div class="price-text">
                {{ totalAmountText }}
            </div>
        </div>

        <div v-if="isPreorder" class="appointment-section">
            <div class="appointment-label">
                <Calendar :size="14" />
                <span>{{ $t('cart_page.preorder.label_delivery_date') }} <span class="required">*</span></span>
            </div>
            <div class="appointment-inputs">
                <q-input
                    v-model="deliveryDate"
                    dense readonly
                    :placeholder="$t('cart_page.preorder.placeholder_date')"
                    class="appointment-input"
                >
                    <template #append>
                        <span class="picker-icon cursor-pointer">
                            <Calendar :size="18" />
                            <q-popup-proxy transition-show="scale" transition-hide="scale">
                                <q-date
                                    v-model="deliveryDate"
                                    :options="appointmentDateOptions"
                                    minimal dark color="amber"
                                >
                                    <div class="row items-center justify-end">
                                        <q-btn v-close-popup flat no-caps :label="$t('cart_page.preorder.close')" color="amber" />
                                    </div>
                                </q-date>
                            </q-popup-proxy>
                        </span>
                    </template>
                </q-input>
                <q-input
                    v-model="deliveryTime"
                    dense readonly
                    :placeholder="$t('cart_page.preorder.placeholder_time')"
                    :disable="!deliveryDate"
                    class="appointment-input"
                >
                    <template #append>
                        <span class="picker-icon cursor-pointer">
                            <Clock :size="18" />
                            <q-popup-proxy transition-show="scale" transition-hide="scale">
                                <q-time
                                    v-model="deliveryTime"
                                    :options="appointmentTimeOptions"
                                    format24h dark color="amber"
                                >
                                    <div class="row items-center justify-end">
                                        <q-btn v-close-popup flat no-caps :label="$t('cart_page.preorder.close')" color="amber" />
                                    </div>
                                </q-time>
                            </q-popup-proxy>
                        </span>
                    </template>
                </q-input>
            </div>
        </div>

        <div v-if="quotationError" class="validation-card">
            <AlertCircle class="validation-icon" :size="16" />
            <div class="validation-messages">{{ quotationError }}</div>
        </div>

        <div v-if="validationIssues.length > 0" class="validation-card">
            <AlertCircle class="validation-icon" :size="16" />
            <div class="validation-messages">
                <div v-for="issue in validationIssues" :key="issue.msg" class="validation-item">
                    {{ issue.msg }}
                    <router-link v-if="issue.route" :to="issue.route" class="validation-link">{{ $t('cart_page.validation.fix') }}</router-link>
                </div>
            </div>
        </div>

        <q-checkbox v-model="agreed" dense color="amber" class="agree">
            <i18n-t keypath="cart_page.section_total_amount.agree_order" tag="span">
                <template #policy>
                    <a href="/docs/sariko_shipping_policy.html" target="_blank" @click.stop>{{ $t('cart_page.section_total_amount.agree_order_policy') }}</a>
                </template>
            </i18n-t>
        </q-checkbox>

        <div v-if="voucherStore.orderError" class="validation-card" role="alert">
            <AlertCircle class="validation-icon" :size="16" />
            <div class="validation-messages">{{ $t(`api_errors.${voucherStore.orderError}`) }}</div>
        </div>

        <div class="button-checkout">
            <q-btn class="button" dense no-caps :loading="submitting" :disable="!canPlaceOrder" @click="onPlaceOrder">
                <ScanBarcode class="icon" /> {{ $t('cart_page.section_total_amount.button_label_checkout') }} · {{ totalAmountText }}
            </q-btn>
        </div>
        <p class="partners-note">{{ $t('cart_page.section_total_amount.partners_note') }}</p>
    </div>
</template>

<style lang="scss" scoped>

.container {
    width: 100%;
    padding: 20px 15px;
    font-family: $sariko-font-family-secondary;
    background-color: var(--bg-surface);
    border-top-left-radius: 1.5rem;
    border-top-right-radius: 1.5rem;
}
.subtotal-section {
    display: flex;
    justify-content: space-between;
    margin-bottom: 15px;
    font-weight: 600;
}

.title {
    font-size: 14px;
    font-weight: 400;
}

.sub-color {
    color: rgb(255, 255, 255, 0.5)
}
/* one tappable row, like Shopee's voucher row: opens the voucher sheet */
.voucher-line {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    min-height: 44px;
    padding: 0;
    margin-bottom: 8px;
    border: none;
    background: none;
    color: var(--text-primary);
    font: inherit;
    font-size: 14px;
    text-align: left;
    cursor: pointer;
}

.voucher-icon {
    color: $accent;
}

.voucher-label {
    flex: 1;
}

.voucher-amount {
    color: $accent;
    font-weight: 600;
}

.voucher-hint {
    color: var(--text-secondary);
}

.voucher-arrow {
    color: var(--text-muted);
}

.voucher-note {
    margin: -4px 0 12px;
    font-size: 12px;
    color: var(--text-secondary);
}

.agree {
    margin-bottom: 12px;
    font-size: 13px;
    color: var(--text-secondary);

    a {
        color: $accent;
    }
}
.partners-note {
    margin: 10px 0 0;
    text-align: center;
    font-size: 12px;
    color: var(--text-muted);
}

.dashed-line {
    height: 1px;
    background: repeating-linear-gradient(
        to right,
        #454545 0px,
        #454545 10px,
        transparent 2px,
        transparent 15px
    );
    margin-top: 30px;
    margin-bottom: 15px;
}

.validation-card {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    background: rgba(248, 113, 113, 0.1);
    border: 1px solid rgba(248, 113, 113, 0.3);
    border-radius: 12px;
    padding: 12px 14px;
    margin-bottom: 12px;
}

.validation-icon {
    color: #f87171;
    flex-shrink: 0;
    margin-top: 2px;
}

.validation-messages {
    display: flex;
    flex-direction: column;
    gap: 6px;
    flex: 1;
}

.validation-item {
    font-size: 13px;
    color: #f87171;
    display: flex;
    justify-content: space-between;
    align-items: center;
}

.validation-link {
    font-size: 12px;
    font-weight: 600;
    color: $accent;
    text-decoration: none;
    flex-shrink: 0;
    margin-left: 8px;
}

.appointment-section {
    background: rgba(245, 166, 35, 0.08);
    border: 1px solid rgba(245, 166, 35, 0.25);
    border-radius: 12px;
    padding: 12px 14px;
    margin-bottom: 12px;
}

.appointment-inputs {
    display: flex;
    gap: 8px;

    .appointment-input {
        flex: 1;
    }
}

.appointment-label {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 500;
    color: var(--text-secondary);
    margin-bottom: 8px;
}

.required {
    color: #f87171;
}

.appointment-input {
    color: var(--text-primary);

    :deep(.q-field__native),
    :deep(.q-field__input),
    :deep(input::placeholder) {
        color: rgba(255, 255, 255, 0.6) !important;
    }

    :deep(.q-field__control) {
        color: white;
    }

    :deep(.q-icon) {
        color: rgba(255, 255, 255, 0.6);
    }
}

.button {
    width: 100%;
    background-color: $accent;
    color: var(--bg-main);
    padding: 12px 0px;
    border-radius: 2rem;
    font-weight: 600;
    font-size: 18px;
    box-shadow: var(--cta-shadow);
}
.icon {
    margin-right: 12px;
}

.picker-icon {
    display: flex;
    color: var(--color-accent, #f5A623);
}
</style>
