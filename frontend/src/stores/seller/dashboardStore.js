import { defineStore } from "pinia";
import apiSellerDashboard from "@/apis/sellers/apiSellerDashboard";
import apiDeliveries from "@/apis/deliveries/apiDeliveries";
import { createPoller } from "@/composables/createPoller";
import { useAuthStore } from "@/stores/auth/authStore";
import { useProfileCompletionStore } from "@/stores/seller/profileCompletionStore";

const ORDER_LIST_POLL_MS = 10_000
const ORDER_LIST_CLOCK_MS = 60_000   // pending deadlines follow the clock and store hours, not the signature
const ORDER_DETAIL_POLL_MS = 10_000
const ORDER_TERMINAL = ['done', 'cancelled']

const signature = (head) => head && `${head.latest}|${head.count}`

export const useDashboardStore = defineStore("dashboardStore", {
    state() {
        return {
            sellerId: null,
            sellerInfo: null,
            earnings: null,
            orders: [],
            historyDays: null,   // done / cancelled orders older than this are only found by search
            orderDetails: null,
            orderDelivery: null,
            deliveryStatuses: {},
            isLoading: false,
            hasLoadedOrders: false,
            orderDetailLoading: false,
            selectedFilter: 'new',

            _ordersPoller: null,
            _ordersWatchers: 0,
            _ordersHead: null,       // signature the list was loaded at
            _ordersLoadedAt: 0,
            _orderDetailPoller: null,
            _orderDetailWatchedId: null,
            _detailOrderId: null,   // the order the detail page shows: answers for any other are dropped (A24a)
        }
    },

    getters: {
        totalOrders(state) {
            return state.orders.length
        },
        revenue(state) {
            const value = state.orders
                .filter(o => o.status !== 'cancelled')
                .reduce((sum, o) => sum + o.subtotal + (o.delivery_fee || 0), 0)   // full value: a buyer's voucher is paid by SariKo, not the seller
            if (!value) return '—'
            return new Intl.NumberFormat('vi-VN').format(value) + ' ₫'
        },
        pendingOrders(state) {
            return state.orders.filter(o => o.status === 'pending').length
        },
        recentOrders(state) {
            return state.orders.slice(0, 20)
        },
        actionDisplayCount(state) {
            return state.orders.filter(order =>
                ['pending', 'confirmed', 'delivery_failed'].includes(order.status)
            ).length
        },

        filteredOrders(state) {
            const filter = state.selectedFilter
            if (filter === 'all') return state.orders
            if (filter === 'new') return state.orders.filter(o => o.status === 'pending')
            if (filter === 'preparing') return state.orders.filter(o => o.status === 'confirmed')
            if (filter === 'ready') return state.orders.filter(o => o.status === 'ready')
            if (filter === 'completed') return state.orders.filter(o => o.status === 'done')
            if (filter === 'cancelled') return state.orders.filter(o => o.status === 'cancelled')
            return state.orders
        },
    },

    actions: {

        async fetchSellerInfo() {
            try {
                const res = await apiSellerDashboard.getSellerInfo()
                this.sellerId = res.seller_id
                this.sellerInfo = {
                    slug: res.slug,
                    store_name: res.store_name,
                    description: res.description,
                    address: res.address,
                    lat: res.lat,
                    lon: res.lon,
                    phone: res.phone,
                    has_address: res.has_address,
                    has_phone: res.has_phone,
                    is_open: res.is_open,          // the switch
                    weekly_hours: res.weekly_hours,  // null = all day
                    open_now: res.open_now,        // switch + hours: what buyers see
                    rating_avg: res.rating_avg,
                    rating_count: res.rating_count,
                    is_listed: res.is_listed,      // shown to buyers: the AI Studio card needs it
                }
            } catch (e) {
                console.error('dashboardStore - fetchSellerInfo -', e)
            }
        },

        // studio-integration QĐ-4: a code the AI Studio site trades for this store. Throws.
        async fetchStudioLoginCode() {
            return (await apiSellerDashboard.getStudioLoginCode()).code
        },

        // GET /sellers/me/earnings: kept here so the Me preview and the Earnings page show it at once. Throws.
        async fetchEarnings() {
            this.earnings = await apiSellerDashboard.getEarnings()
        },

        async fetchReviews(limit, offset) {
            return apiSellerDashboard.getReviews(limit, offset)
        },

        // One Store profile field (store_name, description, phone, name, avatar_url) through PATCH
        // /users/me/profile. Throws. Then the header, the store page and the missing rows follow at once.
        async saveStoreProfile(fields) {
            await useAuthStore().updateProfile(fields)
            await Promise.all([this.fetchSellerInfo(), useProfileCompletionStore().fetch()])
        },

        async setStoreOpen(isOpen) {
            const res = await apiSellerDashboard.setStoreOpen(isOpen)
            if (this.sellerInfo) Object.assign(this.sellerInfo, { is_open: res.is_open, open_now: res.open_now })
        },

        async setStoreHours(weeklyHours) {
            const res = await apiSellerDashboard.setStoreHours(weeklyHours)
            if (this.sellerInfo) Object.assign(this.sellerInfo, { weekly_hours: res.weekly_hours, open_now: res.open_now })
        },

        async fetchOrders({ silent = false, head = null } = {}) {
            if (this.isLoading) return
            if (!silent) this.isLoading = true
            try {
                // Signature BEFORE the list: a write landing in between costs one more load, never a missed one
                head = head || await apiSellerDashboard.getOrdersHead().catch(() => null)
                const res = await apiSellerDashboard.getOrders()
                this.orders = res.orders || []
                this.historyDays = res.history_days ?? null
                this._ordersHead = signature(head)
                this._ordersLoadedAt = Date.now()
            } catch (e) {
                console.error('dashboardStore - fetchOrders -', e)
            } finally {
                if (!silent) this.isLoading = false
                this.hasLoadedOrders = true
            }
        },

        async loadOrderDetail(orderId) {
            this._detailOrderId = orderId
            this.orderDetailLoading = true
            try {
                const res = await apiSellerDashboard.getOrderDetail(orderId)
                if (orderId !== this._detailOrderId) return
                this.orderDetails = res.order || null
                if (this.orderDetails?.delivery_method === 'delivery'
                    && ['ready', 'delivery_failed', 'done'].includes(this.orderDetails?.status)) {
                    await this._fetchDelivery(orderId)
                }
            } catch (e) {
                console.error('dashboardStore - loadOrderDetail -', e)
            } finally {
                if (orderId === this._detailOrderId) this.orderDetailLoading = false
            }
        },

        async _fetchDelivery(orderId) {
            try {
                const res = await apiDeliveries.getSellerDeliveryStatus(orderId)
                if (orderId === this._detailOrderId) this.orderDelivery = res?.delivery || null
            } catch (e) {
                console.error('dashboardStore - _fetchDelivery -', e)
            }
        },

        async refreshOrderDetailSilent(orderId) {
            try {
                const res = await apiSellerDashboard.getOrderDetail(orderId)
                if (orderId === this._detailOrderId) this.orderDetails = res.order || null
            } catch (e) {
                console.error('dashboardStore - refreshOrderDetailSilent -', e)
            }
        },

        async refreshDeliverySilent(orderId) {
            try {
                const res = await apiDeliveries.getSellerDeliveryStatus(orderId)
                if (orderId === this._detailOrderId) this.orderDelivery = res?.delivery || null
            } catch (e) {
                console.error('dashboardStore - refreshDeliverySilent -', e)
            }
        },

        // ─── Polling: seller orders list (refcount) ────────────────────────
        startWatchingOrders() {
            this._ordersWatchers += 1
            if (this._ordersPoller) return
            this._ordersPoller = createPoller({
                name: 'seller-orders',
                intervalMs: ORDER_LIST_POLL_MS,
                fetch: () => this.pollOrders(),
            })
            this._ordersPoller.start()
        },

        // A tick asks only for the signature; the full list loads when it moved, or once a minute while a
        // pending order shows its confirm deadline. An error keeps the list as it is until the next tick.
        async pollOrders() {
            const head = await apiSellerDashboard.getOrdersHead()
            const clockDue = this.orders.some(o => o.status === 'pending') && Date.now() - this._ordersLoadedAt >= ORDER_LIST_CLOCK_MS
            if (signature(head) !== this._ordersHead || clockDue) await this.fetchOrders({ silent: true, head })
        },

        stopWatchingOrders() {
            this._ordersWatchers = Math.max(0, this._ordersWatchers - 1)
            if (this._ordersWatchers === 0 && this._ordersPoller) {
                this._ordersPoller.stop()
                this._ordersPoller = null
            }
        },

        // ─── Polling: seller order detail + delivery (single page only) ────
        startWatchingOrderDetail(orderId) {
            // Switching to a different order: tear down previous poller
            if (this._orderDetailPoller && this._orderDetailWatchedId !== orderId) {
                this._orderDetailPoller.stop()
                this._orderDetailPoller = null
            }
            if (this._orderDetailPoller) return

            // Order already finished before the page opened — nothing left to watch
            if (this.orderDetails?.id === orderId && ORDER_TERMINAL.includes(this.orderDetails.status)) return

            this._orderDetailWatchedId = orderId
            this._orderDetailPoller = createPoller({
                name: `seller-order-detail-${orderId}`,
                intervalMs: ORDER_DETAIL_POLL_MS,
                fetch: async () => {
                    const prevStatus = this.orderDetails?.status
                    await this.refreshOrderDetailSilent(orderId)
                    const status = this.orderDetails?.status
                    const isDelivery = this.orderDetails?.delivery_method === 'delivery'
                    // The COMPLETED webhook sets deliveries.status and orders.status='done' together,
                    // so we must still fetch the delivery on the tick the order turns terminal —
                    // otherwise the final delivery step never leaves PICKED_UP.
                    const justBecameTerminal = ORDER_TERMINAL.includes(status) && !ORDER_TERMINAL.includes(prevStatus)
                    if (isDelivery && status && (!ORDER_TERMINAL.includes(status) || justBecameTerminal)) {
                        await this.refreshDeliverySilent(orderId)
                    }
                    // Terminal order can't change again — stop polling
                    if (ORDER_TERMINAL.includes(status)) this.stopWatchingOrderDetail()
                },
            })
            this._orderDetailPoller.start()
        },

        stopWatchingOrderDetail() {
            if (this._orderDetailPoller) {
                this._orderDetailPoller.stop()
                this._orderDetailPoller = null
                this._orderDetailWatchedId = null
            }
        },

        // Sign-out: stop both pollers first ($reset would drop the handles while the intervals keep running)
        reset() {
            this._ordersPoller?.stop()
            this.stopWatchingOrderDetail()
            this.$reset()
        },

        clearOrderDetail() {
            this._detailOrderId = null
            this.orderDetails = null
            this.orderDelivery = null
        },

        async setOrderStatus(orderId, newStatus, reason = null, note = null) {
            await apiSellerDashboard.updateOrderStatus(orderId, newStatus, reason, note)
            if (this.orderDetails?.id === orderId) {
                this.orderDetails.status = newStatus
                if (reason) Object.assign(this.orderDetails, { cancellation_reason: reason, cancellation_note: note })
            }
            this.updateOrderLocally(orderId, newStatus)
        },

        async doRebookDelivery(orderId) {
            await apiDeliveries.rebookDelivery(orderId)
            await this._fetchDelivery(orderId)
            await this.fetchDeliveryStatus(orderId)   // T180 A37: the home list's rebooks left, not only the detail's
            this.updateOrderLocally(orderId, 'ready')
            if (this.orderDetails?.id === orderId) this.orderDetails.status = 'ready'
        },

        async fetchDeliveryStatus(orderId) {
            this.deliveryStatuses = { ...this.deliveryStatuses, [orderId]: 'loading' }
            try {
                const res = await apiDeliveries.getSellerDeliveryStatus(orderId)
                this.deliveryStatuses = { ...this.deliveryStatuses, [orderId]: res.delivery }
            } catch (e) {
                this.deliveryStatuses = { ...this.deliveryStatuses, [orderId]: 'error' }
            }
        },

        updateOrderLocally(orderId, newStatus) {
            const order = this.orders.find(o => o.id === orderId)
            if (order) order.status = newStatus
        },
    }
})
