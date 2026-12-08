import { apiClient } from "@/lib/axiosPolicy.js"

// Paskulitan 2026 credit sign-up (/paskulitan). _silent: the page shows errors under the fields, not as toasts.
export const apiPaskulitan = {

    // state (open / off / full), voucher numbers and dates and the consent sentence of the locale
    getStatus: async (locale) => {
        const res = await apiClient.get('/v1/paskulitan/status', { params: { locale }, _silent: true })
        return res.data
    },

    signup: async (payload) => {
        const res = await apiClient.post('/v1/paskulitan/signup', payload, { _silent: true })
        return res.data
    },

    register: async (payload) => {
        const res = await apiClient.post('/v1/paskulitan/register', payload, { _silent: true })
        return res.data
    },

    getMe: async () => {
        const res = await apiClient.get('/v1/paskulitan/me', { _silent: true })
        return res.data
    },
}

export default apiPaskulitan
