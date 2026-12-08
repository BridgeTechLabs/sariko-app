<script>
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'

// Screen D: the sign-up page is switched off (one sentence true before and after the event), or every place taken.
export default {
    computed: {
        store() {
            return usePaskulitanStore()
        },
        state() {
            return this.store.status.state
        },
    },
}
</script>

<template>
    <div class="pk-card pk-card-center">
        <h2 class="pk-card-heading">{{ $t(`paskulitan_page.${state}_heading`) }}</h2>
        <p class="pk-card-text">{{ $t(`paskulitan_page.${state}_desc`) }}</p>
    </div>
    <q-btn flat no-caps class="pk-btn" to="/home" :label="$t('paskulitan_page.button_browse')" />
</template>
