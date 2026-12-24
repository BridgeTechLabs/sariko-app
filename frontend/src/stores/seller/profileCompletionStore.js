import { defineStore } from 'pinia'
import apiProfileCompletion from '@/apis/sellers/apiProfileCompletion'
import { fileToBase64 } from '@/utils/fileToBase64'

// Fields of each complete group a change request can change (backend REQUEST_GROUPS).
export const REQUEST_FIELDS = {
    identity: ['full_name', 'date_of_birth', 'nationality', 'id_type', 'id_number', 'id_expiry_date', 'residential_address', 'email'],
    tax: ['tax_resident', 'tax_code'],
    bank: ['bank_name', 'bank_account_number', 'bank_account_holder'],
}

// What the seller still has to fill in (GET /sellers/me/profile-completion). The backend
// decides "missing"; the banner on Today, the dot on Me and the form all read it from here.
export const useProfileCompletionStore = defineStore('profileCompletion', {
    state: () => ({
        data: null,             // { complete, missing, agreement_version_current, limits, prefill, id_document_files }
        loading: false,
        bannerCollapsed: true,  // starts collapsed (title row only); comes back collapsed on every reload while something is missing
    }),

    getters: {
        missing: (state) => state.data?.missing || [],
        complete: (state) => state.data?.complete === true,
        // The pending request, or the last one if it was rejected (null otherwise).
        changeRequest: (state) => state.data?.change_request || null,
        // Groups the change request touches: their rows show "Pending" or the reason it was rejected.
        requestGroups() {
            const fields = this.changeRequest?.fields || []
            return Object.keys(REQUEST_FIELDS).filter(g => REQUEST_FIELDS[g].some(f => fields.includes(f)))
        },
    },

    actions: {
        async fetch() {
            this.loading = true
            try {
                this.data = await apiProfileCompletion.get()
            } catch (e) {
                console.error('profile completion:', e)
            } finally {
                this.loading = false
            }
        },

        // Throws the API error ({ code, ... } in response.data.detail) for the form to show.
        async save(payload) {
            this.data = await apiProfileCompletion.save(payload)
            return this.data
        },

        async uploadIdDocument(file) {
            this.data = await apiProfileCompletion.uploadIdDocument(await fileToBase64(file))
            return this.data
        },

        // payload: { identity?, tax?, bank? }; file: the new passport photo when the change needs one.
        async sendChangeRequest(payload, file) {
            this.data = await apiProfileCompletion.sendChangeRequest(file ? { ...payload, file_base64: await fileToBase64(file) } : payload)
            return this.data
        },

        async uploadChangeRequestPhoto(file) {
            this.data = await apiProfileCompletion.uploadChangeRequestPhoto(await fileToBase64(file))
            return this.data
        },

        async cancelChangeRequest() {
            this.data = await apiProfileCompletion.cancelChangeRequest(this.changeRequest.id)
            return this.data
        },
    },
})
