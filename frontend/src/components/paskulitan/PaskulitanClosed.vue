<script>
import { Heart, Store } from 'lucide-vue-next'
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'
import { formatVnTime } from '@/utils/vnTime'

// Screen D: not open yet, closed, or every place taken.
export default {
    components: { Heart, Store },

    computed: {
        store() {
            return usePaskulitanStore()
        },
        state() {
            return this.store.status.state
        },
        opensOn() {
            return formatVnTime(`${this.store.status.opens_on}T00:00+07:00`, { day: 'numeric', month: 'long' })
        },
    },
}
</script>

<template>
    <div class="pk-card pk-card-center">
        <h2 class="pk-card-heading">{{ $t(`paskulitan_page.${state}_heading`, { date: opensOn }) }}</h2>
        <ul v-if="state === 'closed'" class="pk-card-text pk-list">
            <li><Heart :size="18" aria-hidden="true" />{{ $t('paskulitan_page.closed_thanks') }}</li>
            <li><Store :size="18" aria-hidden="true" />{{ $t('paskulitan_page.closed_order') }}</li>
        </ul>
        <p v-else class="pk-card-text">{{ $t(`paskulitan_page.${state}_desc`) }}</p>
    </div>
    <q-btn flat no-caps class="pk-btn" to="/home" :label="$t('paskulitan_page.button_browse')" />
</template>
