<script>
import LayoutPaskulitan from '@/layouts/paskulitan/LayoutPaskulitan.vue'
import PaskulitanHeader from '@/components/paskulitan/PaskulitanHeader.vue'
import PaskulitanSignup from '@/components/paskulitan/PaskulitanSignup.vue'
import PaskulitanSignedIn from '@/components/paskulitan/PaskulitanSignedIn.vue'
import PaskulitanDone from '@/components/paskulitan/PaskulitanDone.vue'
import PaskulitanClosed from '@/components/paskulitan/PaskulitanClosed.vue'
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'
import { useAuthStore } from '@/stores/auth/authStore'

// Paskulitan 2026 credit sign-up, reached by the QR printed for the party (no login needed, no bottom bar).
export default {
    name: 'PaskulitanPage',
    components: { LayoutPaskulitan, PaskulitanHeader, PaskulitanSignup, PaskulitanSignedIn, PaskulitanDone, PaskulitanClosed },

    computed: {
        store() {
            return usePaskulitanStore()
        },
        signedIn() {
            return !!useAuthStore().user
        },
    },
}
</script>

<template>
    <LayoutPaskulitan>
        <template #header>
            <PaskulitanHeader />
        </template>
        <template #content>
            <div v-if="store.statusFailed" class="pk-state">
                <div>{{ $t('paskulitan_page.error_load') }}</div>
                <q-btn flat no-caps color="amber" :label="$t('join_page.button_reload')" @click="store.load()" />
            </div>
            <q-skeleton v-else-if="!store.status" animation="pulse" height="320px" class="pk-skeleton" />
            <PaskulitanDone v-else-if="store.registered" />
            <PaskulitanClosed v-else-if="store.status.state !== 'open'" />
            <PaskulitanSignedIn v-else-if="signedIn" />
            <PaskulitanSignup v-else />
        </template>
    </LayoutPaskulitan>
</template>

