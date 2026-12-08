import { apiClient } from "@/lib/axiosPolicy.js"

// Paskulitan vouchers (flow 20261207-voucher). _silent: the screens show their own messages.
export const apiVouchers = {

    // { enabled, registered, activated, valid_from, valid_until, vnpay_min_amount_vnd, vouchers: [{ id, value_vnd, state, order_id }] }
    getWallet: async () => {
        const res = await apiClient.get('/v1/vouchers', { _silent: true })
        return res.data
    },

    // POST, never GET: mail scanners open links before the guest does. 404 = not a valid link.
    activate: async (token) => {
        const res = await apiClient.post('/v1/vouchers/activate', { token }, { _silent: true })
        return res.data
    },
}

export default apiVouchers
