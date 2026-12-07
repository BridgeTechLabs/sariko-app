<script>
import { useJoinStore } from '@/stores/join/joinStore'
import { mountTurnstile, removeTurnstile } from '@/composables/turnstile'

// Cloudflare Turnstile, loaded only on the last step. The token lands in the store.
export default {
    data() {
        return { failed: false }
    },

    computed: {
        store() {
            return useJoinStore()
        },
    },

    async mounted() {
        this.failed = !(await mountTurnstile(this.$refs.box, this.store, () => this.unmounted))
    },

    beforeUnmount() {
        this.unmounted = true
        removeTurnstile(this.store)
    },
}
</script>

<template>
    <div>
        <div ref="box" />
        <div v-if="failed" class="join-error">{{ $t('join_page.error_captcha_load') }}</div>
    </div>
</template>
