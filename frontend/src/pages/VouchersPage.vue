<script>
import LayoutBaseSettings from '@/layouts/account/LayoutBaseSettings.vue';
import VoucherWallet from '@/components/voucher/VoucherWallet.vue';

export default {
    name: 'VouchersPage',
    components: { LayoutBaseSettings, VoucherWallet },
}
</script>

<template>
    <LayoutBaseSettings :title="$t('breadcrumbs.vouchers_page')" back-to="/account">
        <template #Content>
            <VoucherWallet />
        </template>
    </LayoutBaseSettings>
</template>
