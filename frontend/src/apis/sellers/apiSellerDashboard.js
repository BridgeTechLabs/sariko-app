import { apiClient } from "@/lib/axiosPolicy.js"

export const apiSellerDashboard = {

    getSellerInfo: async () => {
        const response = await apiClient.get('/v1/sellers/me')
        return response.data
    },

    // One-time code (60 seconds) that opens AI Studio as this store. _silent: the Home card shows its own toast.
    getStudioLoginCode: async () => {
        const response = await apiClient.post('/v1/studio/login-code', null, { _silent: true })
        return response.data
    },

    setStoreOpen: async (isOpen) => {
        const response = await apiClient.patch('/v1/sellers/me/open', { is_open: isOpen })
        return response.data
    },

    // { "1".."7": { open: "HH:MM", close: "HH:MM" } | null (day off) }, or null for open all day
    setStoreHours: async (weeklyHours) => {
        const response = await apiClient.patch('/v1/sellers/me/hours', { weekly_hours: weeklyHours })
        return response.data
    },

    getOrders: async () => {
        const response = await apiClient.get('/v1/sellers/me/orders')
        return response.data
    },

    // { latest, count }: changes whenever the list would (cached on the server, cheap to poll)
    getOrdersHead: async () => {
        const response = await apiClient.get('/v1/sellers/me/orders/head')
        return response.data
    },

    searchOrders: async (q) => {
        const response = await apiClient.get('/v1/sellers/me/orders/search', { params: { q } })
        return response.data
    },

    getOrderDetail: async (orderId) => {
        const response = await apiClient.get(`/v1/sellers/me/orders/${orderId}`)
        return response.data
    },

    updateOrderStatus: async (orderId, newStatus, cancellationReason = null, cancellationNote = null) => {
        const payload = { status: newStatus }
        if (cancellationReason) payload.cancellation_reason = cancellationReason
        if (cancellationNote) payload.cancellation_note = cancellationNote
        const response = await apiClient.patch(`/v1/sellers/me/orders/${orderId}/status`, payload)
        return response.data
    },

    getEarnings: async () => {
        const response = await apiClient.get('/v1/sellers/me/earnings')
        return response.data
    },

    getReviews: async (limit, offset) => {
        const response = await apiClient.get('/v1/sellers/me/reviews', { params: { limit, offset } })
        return response.data
    },

}

export default apiSellerDashboard
