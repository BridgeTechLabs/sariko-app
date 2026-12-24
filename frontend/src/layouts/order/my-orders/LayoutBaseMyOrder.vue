<script>
export default {}
</script>

<template>
    <div class="background">

        <div class="breadcrumbs-section">
            <slot name="Breadcrumbs" />
        </div>

        <div class="filter-tabs-section">
            <slot name="FilterTabs" />
        </div>

        <q-scroll-area class="orders-list-section">
            <div class="orders-list-content">
                <slot name="OrdersList" />
                <slot name="EmptyState" />
            </div>
        </q-scroll-area>

    </div>
</template>

<style lang="scss" scoped>
.background {
    height: 100vh;
    height: 100dvh;
    font-family: $sariko-font-family-secondary;
    background: var(--bg-main);
    display: flex;
    flex-direction: column;
    overflow: hidden;
}

.breadcrumbs-section {
    position: sticky;
    top: 0;
    z-index: 50;
    flex-shrink: 0;
    padding: 15px;
}

.filter-tabs-section {
    flex-shrink: 0;
    overflow-x: auto;
    scrollbar-width: none;
    -ms-overflow-style: none;
    padding: 0px 20px;

    &::-webkit-scrollbar {
        display: none;
    }
}

.orders-list-section {
    flex: 1;
}

/* Quasar sizes the scroll content to what it holds: hold it to the screen so the cards shrink (store name ellipsis) (BUGS #47) */
.orders-list-section :deep(.q-scrollarea__content) {
    width: 100%;
}

.orders-list-content {
    padding: 0px 20px;
    padding-bottom: var(--bottom-nav-height, 80px);
}
</style>
