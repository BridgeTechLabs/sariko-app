import { apiClient } from "@/lib/axiosPolicy.js"

export const apiUsers = {

    getProfile: async () => {
        const response = await apiClient.get('/v1/users/info/me')
        return response.data
    },

    updateProfile: async (data) => {
        const response = await apiClient.patch('/v1/users/me/profile', data)
        return response.data
    },

    uploadAvatar: async (imageBase64, contentType) => {
        const response = await apiClient.post('/v1/users/me/avatar', { image_base64: imageBase64, content_type: contentType })
        return response.data
    },

    createPushSubscription: async (subscription) => {
        const response = await apiClient.post('/v1/users/me/push-subscriptions', subscription)
        return response.data
    },

    getPromoPush: async () => {
        const response = await apiClient.get('/v1/users/me/promo-push')
        return response.data
    },

    // { on, locale: 'en-PH' | 'vi', source }: the server keeps the consent sentence
    setPromoPush: async (body) => {
        const response = await apiClient.put('/v1/users/me/promo-push', body)
        return response.data
    },

}

export default apiUsers
