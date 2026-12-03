<script>
import { ChevronRight, Sparkles } from 'lucide-vue-next';
import { mapActions, mapState } from 'pinia';
import { useDashboardStore } from '@/stores/seller/dashboardStore';

// docs/dev/20261123-studio-integration QĐ-3 (Figma 385:1339). Studio's name is not final yet: one place to change it.
const STUDIO_NAME = 'AI Studio'
const STUDIO_URL = (import.meta.env.VITE_STUDIO_URL || '').replace(/\/$/, '')

export default {
    name: 'SellerStudioCard',

    components: { ChevronRight, Sparkles },

    data() {
        return { name: STUDIO_NAME, opening: false }
    },

    computed: {
        ...mapState(useDashboardStore, ['sellerInfo']),

        // Off without the Studio address (the quick off switch) and for a store buyers can't see yet
        visible() {
            return !!STUDIO_URL && this.sellerInfo?.is_listed === true
        },
    },

    methods: {
        ...mapActions(useDashboardStore, ['fetchStudioLoginCode']),

        // Same tab: an installed app on iPhone opens the Studio site in its Safari layer by itself
        async open() {
            if (this.opening) return
            this.opening = true
            try {
                const code = await this.fetchStudioLoginCode()
                window.location.assign(`${STUDIO_URL}/#code=${encodeURIComponent(code)}`)
            } catch (e) {
                console.error('SellerStudioCard - open -', e)
                this.$q.notify({ classes: 'quasar-notify-negative', message: this.$t('seller_home.studio_open_failed', { name: STUDIO_NAME }), position: 'bottom' })
                this.opening = false
            }
        },
    },
}
</script>

<template>
    <button v-if="visible" type="button" class="studio-card" :disabled="opening" @click="open">
        <span class="icon-tile"><Sparkles :size="24" fill="currentColor" /></span>
        <span class="text">
            <span class="title-row">
                <span class="title">{{ name }}</span>
                <span class="badge">{{ $t('seller_home.studio_new') }}</span>
            </span>
            <span class="sub">{{ $t('seller_home.studio_sub') }}</span>
        </span>
        <q-spinner v-if="opening" size="20px" class="end" />
        <ChevronRight v-else :size="24" class="end" />
    </button>
</template>

<style lang="scss" scoped>
.studio-card {
    display: flex;
    align-items: center;
    gap: 16px;
    width: 100%;
    min-height: 80px;
    margin-top: 16px;
    padding: 16px;
    border-radius: 16px;
    border: 1px solid rgba(255, 255, 255, 0.1);
    background: var(--bg-surface);
    color: var(--text-primary);
    font-family: $sariko-font-family-secondary;
    text-align: left;
    cursor: pointer;
}

.studio-card:disabled { cursor: default; }

.icon-tile {
    flex-shrink: 0;
    width: 48px;
    height: 48px;
    border-radius: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(245, 166, 35, 0.2);   // the greeting avatar's tint (Figma: warm tile)
    color: var(--color-accent);
}

.text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
}

.title-row {
    display: flex;
    align-items: center;
    gap: 8px;
}

.title {
    font-size: 16px;
    font-weight: 700;
    line-height: 24px;
}

.badge {
    padding: 0 8px;
    border-radius: 999px;
    border: 1px solid rgba(250, 204, 21, 0.4);
    background: var(--accent-dim);
    color: var(--color-accent);
    font-size: 11px;
    font-weight: 700;
    line-height: 16px;
    letter-spacing: 0.5px;
}

.sub {
    font-size: 13px;
    line-height: 16px;
    color: var(--text-secondary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.end {
    flex-shrink: 0;
    color: var(--text-secondary);
}
</style>
