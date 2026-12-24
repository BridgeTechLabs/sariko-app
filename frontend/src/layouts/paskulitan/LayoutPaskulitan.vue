<template>
    <div class="pk-background">
        <div class="pk-container">
            <slot name="header" />
            <slot name="content" />
        </div>
    </div>
</template>

<style lang="scss" scoped>
.pk-background {
    min-height: 100vh;
    min-height: 100dvh;
    background-color: #040a14;
    color: #fff;
    font-family: $sariko-font-family-secondary;
    padding: 20px 0 48px;
}

.pk-container {
    width: 100%;
    max-width: 480px;
    margin: 0 auto;
    padding: 0 18px;
}
</style>

<!-- Shared by the /paskulitan components (layout owns the CSS). -->
<style lang="scss">
.pk-card {
    background: #1f2940;
    border-radius: 16px;
    padding: 16px;
}

.pk-card-center {
    text-align: center;
    padding: 26px 16px;
}

.pk-card-heading {
    font-family: $sariko-font-family-primary;
    font-size: 20px;
    font-weight: 700;
    line-height: 1.3;
    margin: 0 0 8px;
}

.pk-card-text {
    font-size: 14px;
    line-height: 1.45;
    color: rgba(255, 255, 255, 0.6);
    margin: 0;
}

.pk-list {
    list-style: none;
    margin: 0;
    padding: 0;
    text-align: left;
    display: flex;
    flex-direction: column;
    gap: 8px;
    word-break: break-word;
}

.pk-list li {
    display: flex;
    align-items: flex-start;
    gap: 10px;
}

.pk-list svg {
    flex: none;
    margin-top: 3px;
}

.pk-btn {
    width: 100%;
    min-height: 48px;
    margin-top: 16px;
    background-color: $accent;
    color: #121b2f;
    font-weight: 700;
    font-size: 15px;
    border-radius: 12px;
}

.pk-btn-secondary {
    width: 100%;
    min-height: 48px;
    margin-top: 10px;
    border: 1px solid #374151;
    color: #fff;
    font-size: 14px;
    border-radius: 12px;
}

.pk-error {
    font-size: 12px;
    line-height: 1.4;
    color: #f87171;   /* 5.2:1 on the card (#ef4444 was 3.9:1, under 4.5:1) */
    margin-top: 6px;
}

.pk-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
    padding: 48px 0;
    font-size: 14px;
    text-align: center;
}

.pk-skeleton {
    border-radius: 16px;
}

.pk-link {
    color: $accent;
    font-weight: 600;
    text-decoration: none;
}
</style>
