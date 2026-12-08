<template>
    <div class="food-detail-page">

        <div class="hero-section">
            <slot name="HeroImage" />
        </div>

        <q-scroll-area class="scroll-area">
            <div class="food-info">
                <slot name="FoodInfo"/>
            </div>

            <div class="food-reviews">
                <slot name="FoodReviews"/>
            </div>
        </q-scroll-area>

        <div class="action-zone">
            <slot name="BottomActionBar" />
        </div>

    </div>
</template>

<style lang="scss" scoped>
.food-detail-page {
    width: 100vw;
    height: 100vh;
    height: 100dvh;
    font-family: $sariko-font-family-secondary;
    max-width: 430px;
    margin: 0 auto;
    position: relative;
    display: flex;
    flex-direction: column;
}

.hero-section {
    position: relative;
    height: 320px;
    margin-bottom: -28px;
}

.scroll-area {
    border-top-left-radius: 2rem;
    border-top-right-radius: 2rem;
    box-shadow: 0 -8px 24px rgba(0, 0, 0, 0.25);
    flex: 1;
    background-color: var(--bg-surface-2);
}


/* Was height:100% to fill the scroll area; the reviews block now follows it, so the
   two share the scroll instead of the first one claiming all of it. */
.food-info {
    padding: 28px 20px 8px;
}

.food-reviews {
    padding: 8px 20px 28px;
}

.action-zone {
    padding: 20px 15px;
    border-top: 1px solid rgba(255, 255, 255, 0.06);
    box-shadow: 0 -12px 24px rgba(0, 0, 0, 0.35);
    background-color: rgba(59, 59, 59, 0.5);
    background-color: var(--bg-surface);
}

/* Quasar sizes the scroll content to what it holds: hold it to the screen so long words cannot widen it (BUGS #47 scan) */
.scroll-area :deep(.q-scrollarea__content) {
    width: 100%;
}
</style>
