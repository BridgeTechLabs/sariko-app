<script>
import LayoutPaskulitan from '@/layouts/paskulitan/LayoutPaskulitan.vue'
import VoucherActivate from '@/components/voucher/VoucherActivate.vue'

// /vouchers/activate?token=... from the Paskulitan email (no bottom bar, no sign-in).
export default {
    name: 'VoucherActivatePage',
    components: { LayoutPaskulitan, VoucherActivate },
}
</script>

<template>
    <LayoutPaskulitan>
        <template #content>
            <VoucherActivate />
        </template>
    </LayoutPaskulitan>
</template>
