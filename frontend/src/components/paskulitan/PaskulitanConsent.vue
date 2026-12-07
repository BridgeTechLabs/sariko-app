<script>
import { usePaskulitanStore } from '@/stores/paskulitan/paskulitanStore'

// The sentence comes from the backend (the one it stores as proof of consent), never ticked in advance.
export default {
    computed: {
        store() {
            return usePaskulitanStore()
        },
    },
}
</script>

<template>
    <div class="consent">
        <q-checkbox v-model="store.consent" dense color="amber" :label="store.status.consent_text" class="box" />
        <div class="links">
            <a href="https://buyerdox.sariko.store/" target="_blank" rel="noopener" class="pk-link">{{ $t('account_page.menu_label_terms') }}</a>
            ·
            <a href="/docs/privacy-policy.html" target="_blank" class="pk-link">{{ $t('account_page.menu_label_privacy') }}</a>
        </div>
    </div>
</template>

<style lang="scss" scoped>
.consent {
    margin: 14px 0 12px;
}

.box {
    font-size: 13px;
    line-height: 1.4;
    color: #d1d5db;
    align-items: flex-start;
    min-height: 44px;
}

.links {
    margin: 4px 0 0 30px;
    font-size: 12px;
    color: rgba(255, 255, 255, 0.4);
}
</style>
