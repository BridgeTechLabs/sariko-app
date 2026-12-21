<script>
import { AlertTriangle, ChevronRight } from 'lucide-vue-next';
import { mapState, mapActions } from 'pinia';
import SectionTitle from '@/components/shared/SectionTitle.vue';
import { useAuthStore } from '@/stores/auth/authStore';
import { useDashboardStore } from '@/stores/seller/dashboardStore';
import { useProfileCompletionStore, REQUEST_FIELDS } from '@/stores/seller/profileCompletionStore';
import { formatVnTime, vnDay } from '@/utils/vnTime';

// Fields edited here, one sheet each, all saved through PATCH /users/me/profile (spec T170 QĐ B).
// ID, tax, bank and the agreement: a missing row opens the existing form; a complete ID / tax / bank row opens it
// in edit mode, and the change waits for the admin (T235). A pending request opens its sheet instead.
const SHEETS = {
    store_name:  { label: 'edit_profile_page.label_store_name', hint: 'edit_profile_page.helper_store_name', max: 50 },
    description: { label: 'seller_profile.row_description', hint: 'seller_profile.hint_description', max: 1000 },
    phone:       { label: 'edit_profile_page.label_phone', hint: '', max: 30 },
    name:        { label: 'seller_profile.row_contact_name', hint: 'seller_profile.hint_contact_name', max: 300 },
}

export default {
    name: 'SellerStoreProfile',

    components: { AlertTriangle, ChevronRight, SectionTitle },

    data() {
        return {
            editing: null,      // SHEETS key of the open sheet
            value: '',
            fieldError: '',
            formError: '',
            saving: false,
            uploading: false,
            loading: true,
            requestFor: null,       // row tapped while a request is pending: its sheet is open
            confirmCancel: false,   // "Cancel request" asks once
            requestBusy: false,
            requestError: '',
        }
    },

    computed: {
        ...mapState(useAuthStore, ['user']),
        ...mapState(useDashboardStore, ['sellerInfo']),
        ...mapState(useProfileCompletionStore, { completion: 'data', missing: 'missing', request: 'changeRequest', requestGroups: 'requestGroups' }),
        pending() {
            return this.request?.status === 'pending'
        },

        sheet() {
            return SHEETS[this.editing] || {}
        },

        initials() {   // same letter as the Me header avatar
            return (this.user?.fullName || '?').trim().charAt(0).toUpperCase()
        },

        // One row per missing_groups entry (= the Edit Profile badge count when missing).
        legalSections() {
            const p = this.completion?.prefill || {}
            const mine = (group) => this.requestGroups.includes(group)
            // Row names start with a capital; the same keys read mid-sentence in the banner ("Still missing: ...")
            const row = (group, label, value) => ({
                group, label: this.$t(label).replace(/^./, c => c.toUpperCase()), value, missing: this.missing.includes(group),
                editable: !!REQUEST_FIELDS[group] && !this.missing.includes('identity'),   // a request needs the ID complete
                pending: this.pending && mine(group),
                newNumber: this.pending && group === 'bank' ? this.request.new.bank_account_number || '' : '',   // masked by the API
                reason: this.request?.status === 'rejected' && mine(group) ? this.request.reason : '',
            })
            const owner = [row('identity', 'seller_profile.group_identity', p.full_name)]
            if (this.missing.includes('id_document')) owner.push(row('id_document', 'seller_profile.label_passport_photo', ''))
            const resident = p.tax_resident == null ? '' : this.$t(`join_page.resident_${p.tax_resident ? 'yes' : 'no'}`)
            return [
                { title: 'seller_profile.section_owner', rows: owner },
                { title: 'seller_profile.section_tax_bank', rows: [
                    row('tax', 'seller_profile.group_tax', p.tax_code || resident),
                    row('bank', 'seller_profile.group_bank', [p.bank_name, p.bank_account_number_masked].filter(Boolean).join(' ')),
                ] },
                { title: 'seller_profile.section_signature', rows: [
                    row('agreement', 'seller_profile.group_agreement', this.$t('seller_profile.signed')),
                ] },
            ]
        },
    },

    // Also on coming back from the pickup address or the legal form: the rows follow.
    mounted() {
        this.reload()
    },

    methods: {
        ...mapActions(useDashboardStore, ['fetchSellerInfo', 'saveStoreProfile']),
        ...mapActions(useAuthStore, ['uploadAvatar']),
        ...mapActions(useProfileCompletionStore, { fetchCompletion: 'fetch' }),
        ...mapActions(useProfileCompletionStore, ['cancelChangeRequest', 'uploadChangeRequestPhoto']),

        async reload() {
            this.loading = true
            await Promise.all([this.fetchSellerInfo(), this.fetchCompletion()])
            this.loading = false
        },

        // Description: the sheet needs the saved text first, or Save would overwrite it with "" (QĐ I, Q).
        open(key) {
            if (this.sellerInfo?.description === undefined) return   // also an older backend without the field
            this.editing = key
            this.value = (key === 'name' ? this.user?.fullName : this.sellerInfo[key]) || ''
            this.fieldError = ''
            this.formError = ''
        },

        close() {
            if (!this.saving) this.editing = null
        },

        validate() {
            const v = this.value.trim()
            if (this.editing === 'store_name' && !v) this.fieldError = this.$t('edit_profile_page.validation_store_name_required')
            else if (this.editing === 'name' && !v) this.fieldError = this.$t('edit_profile_page.validation_name_required')
            // Same check as the buyer form; the backend turns the number into +84...
            else if (this.editing === 'phone' && !/^(0|\+84)\d{9,10}$/.test(v.replace(/\s|-/g, ''))) this.fieldError = this.$t('edit_profile_page.validation_phone_invalid')
            else this.fieldError = ''
            return !this.fieldError
        },

        async save() {
            if (!this.validate()) return
            this.saving = true
            this.formError = ''
            try {
                await this.saveStoreProfile({ [this.editing]: this.value.trim() })
                this.editing = null
                this.notifySaved()
            } catch (e) {
                console.error('SellerStoreProfile - save -', e)
                if (e?.response?.status === 422 && this.editing === 'phone') this.fieldError = this.$t('edit_profile_page.validation_phone_invalid')
                else this.formError = this.$t('seller_profile.error_save')
            } finally {
                this.saving = false
            }
        },

        pickPhoto() {
            if (!this.uploading) this.$refs.photo.click()
        },

        async onPhoto(event) {
            const file = event.target.files[0]
            event.target.value = ''
            if (!file) return
            const error = !file.type.startsWith('image/') ? 'edit_profile_page.error_avatar_type'
                : file.size > 2 * 1024 * 1024 ? 'edit_profile_page.error_avatar_size' : null
            if (error) {
                this.$q.notify({ classes: 'quasar-notify-negative', message: this.$t(error), position: 'bottom', timeout: 2000 })
                return
            }
            this.uploading = true
            try {
                await this.saveStoreProfile({ avatar_url: await this.uploadAvatar(file) })
                this.notifySaved()
            } catch (e) {
                console.error('SellerStoreProfile - photo -', e)
                this.$q.notify({ classes: 'quasar-notify-negative', message: this.$t('edit_profile_page.error_avatar_upload'), position: 'bottom', timeout: 2000 })
            } finally {
                this.uploading = false
            }
        },

        openGroup(group) {
            if (!this.pending) return this.$router.push({ path: '/seller/me/profile/legal', query: { section: group } })
            this.requestFor = group
            this.confirmCancel = false
            this.requestError = ''
        },

        closeRequest() {
            if (!this.requestBusy) this.requestFor = null
        },

        fieldName(field) {
            const passport = (this.request.new.id_type || this.completion.prefill?.id_type) === 'passport'
            return this.$t(field === 'id_number' ? `seller_profile.field_id_number_${passport ? 'passport' : 'cccd'}` : `seller_profile.field_${field}`)
        },

        // New value as the seller typed it (numbers come masked).
        requestValue(field) {
            const v = this.request.new[field]
            if (field === 'id_type') return this.$t(`join_page.id_type_${v}`)
            if (field === 'tax_resident') return this.$t(`join_page.resident_${v ? 'yes' : 'no'}`)
            if (['date_of_birth', 'id_expiry_date'].includes(field) && v) return v.split('-').reverse().join('/')
            return v || ''
        },

        sentAt() {
            const day = vnDay(this.request.created_at)   // HH:mm dd/MM in Vietnam time
            return `${formatVnTime(this.request.created_at, { hour: '2-digit', minute: '2-digit' })} ${day.slice(8, 10)}/${day.slice(5, 7)}`
        },

        async requestAction(action, arg) {
            this.requestBusy = true
            this.requestError = ''
            try {
                await action(arg)
                return true
            } catch (e) {
                const d = e?.response?.data?.detail
                const limits = this.completion?.limits || {}
                const key = ['not_pending', 'no_pending_request'].includes(d?.code) ? 'seller_profile.error_not_pending'
                    : d?.code === 'file_too_large' ? 'join_page.error_file_size'
                    : d?.code === 'invalid_file_type' ? 'join_page.error_file_type'
                    : d?.code === 'too_many_files' ? 'join_page.error_too_many_files' : 'seller_profile.error_save'
                this.requestError = this.$t(key, { mb: limits.max_file_mb, maxFiles: limits.max_files_per_kind, ...d })
                return false
            } finally {
                this.requestBusy = false
            }
        },

        async cancelRequest() {
            if (!await this.requestAction(this.cancelChangeRequest)) return
            this.confirmCancel = false
            this.requestFor = null
            this.$q.notify({ classes: 'quasar-notify-positive', message: `✔️ ${this.$t('seller_profile.request_cancelled')}`, position: 'bottom', timeout: 1500 })
        },

        async onRequestPhoto(event) {
            const file = event.target.files[0]
            event.target.value = ''
            if (file && await this.requestAction(this.uploadChangeRequestPhoto, file)) this.notifySaved()
        },

        notifySaved() {
            this.$q.notify({ classes: 'quasar-notify-positive', message: `✔️ ${this.$t('common.toast_update_success')}`, position: 'bottom', timeout: 1500 })
        },
    },
}
</script>

<template>
    <div class="store-profile">
        <div v-if="loading && !(sellerInfo && completion)" class="card card--pad">
            <q-skeleton v-for="n in 4" :key="n" type="text" animation="pulse" />
        </div>

        <template v-else>
            <div v-if="!loading && !(sellerInfo && completion)" class="load-error">
                {{ $t('seller_profile.load_error') }}
                <q-btn flat no-caps dense class="link-btn" :label="$t('seller_me.earnings_retry')" @click="reload" />
            </div>

            <!-- STORE: edited here, one sheet per row -->
            <SectionTitle>{{ $t('seller_profile.section_store') }}</SectionTitle>
            <div class="card">
                <div class="row row--tap" @click="pickPhoto">
                    <q-avatar size="40px" class="thumb">
                        <img v-if="user?.avatarUrl" :src="user.avatarUrl" alt="">
                        <span v-else>{{ initials }}</span>
                    </q-avatar>
                    <span class="main label">{{ $t('seller_profile.row_photo') }}</span>
                    <q-spinner v-if="uploading" size="16px" color="amber" />
                    <ChevronRight v-else :size="16" class="chev" />
                    <input ref="photo" type="file" accept="image/*" hidden @change="onPhoto">
                </div>

                <div class="row row--tap" @click="open('store_name')">
                    <span class="main label">{{ $t('edit_profile_page.label_store_name') }}</span>
                    <span class="value">{{ sellerInfo?.store_name }}</span>
                    <ChevronRight :size="16" class="chev" />
                </div>

                <div class="row row--tap" @click="open('description')">
                    <div class="main">
                        <div class="label">{{ $t('seller_profile.row_description') }}</div>
                        <div class="desc" :class="{ 'desc--empty': !sellerInfo?.description }">
                            {{ sellerInfo?.description || $t('seller_profile.description_empty') }}
                        </div>
                    </div>
                    <ChevronRight :size="16" class="chev" />
                </div>

                <div class="row row--tap" @click="open('phone')">
                    <span class="main label">{{ $t('edit_profile_page.label_phone') }}</span>
                    <span v-if="missing.includes('phone')" class="missing"><i />{{ $t('seller_profile.missing') }}</span>
                    <span v-else class="value">{{ sellerInfo?.phone }}</span>
                    <ChevronRight :size="16" class="chev" />
                </div>

                <div class="row row--tap" @click="open('name')">
                    <div class="main">
                        <div class="label">{{ $t('seller_profile.row_contact_name') }}</div>
                        <div class="sub">{{ $t('seller_profile.hint_contact_name') }}</div>
                    </div>
                    <span class="value">{{ user?.fullName }}</span>
                    <ChevronRight :size="16" class="chev" />
                </div>

                <router-link to="/account/address" class="row row--tap">
                    <span class="main label">{{ $t('join_page.label_pickup_address') }}</span>
                    <span v-if="missing.includes('pickup_address')" class="missing"><i />{{ $t('seller_profile.missing') }}</span>
                    <span v-else class="value">{{ sellerInfo?.address }}</span>
                    <ChevronRight :size="16" class="chev" />
                </router-link>
            </div>

            <!-- OWNER / TAX & BANK / SIGNATURE: read only; a missing row opens the existing form -->
            <template v-if="completion">
                <template v-for="s in legalSections" :key="s.title">
                    <SectionTitle class="gap">{{ $t(s.title) }}</SectionTitle>
                    <div class="card">
                        <template v-for="r in s.rows" :key="r.group">
                            <router-link v-if="r.missing" :to="{ path: '/seller/me/profile/legal', query: { section: r.group } }" class="row row--tap">
                                <span class="main label">{{ r.label }}</span>
                                <span class="missing"><i />{{ $t('seller_profile.missing') }}</span>
                                <ChevronRight :size="16" class="chev" />
                            </router-link>
                            <div v-else-if="r.editable" class="row row--tap" role="button" tabindex="0" @click="openGroup(r.group)" @keydown.enter="openGroup(r.group)">
                                <div class="main">
                                    <div class="label">{{ r.label }}</div>
                                    <div v-if="r.newNumber" class="sub">{{ $t('seller_profile.request_new_number', { masked: r.newNumber }) }}</div>
                                    <!-- the admin's reason is plain text: {{ }} never renders HTML -->
                                    <div v-if="r.reason" class="sub sub--error"><AlertTriangle :size="14" aria-hidden="true" class="sub-icon" />{{ $t('seller_profile.request_rejected', { reason: r.reason }) }}</div>
                                </div>
                                <div class="end">
                                    <span v-if="r.pending" class="chip">{{ $t('seller_profile.request_pending') }}</span>
                                    <span class="value">{{ r.value }}</span>
                                </div>
                                <ChevronRight :size="16" class="chev" />
                            </div>
                            <div v-else class="row">
                                <span class="main label">{{ r.label }}</span>
                                <span class="value">{{ r.value }}</span>
                            </div>
                        </template>
                    </div>
                </template>
            </template>
        </template>

        <q-dialog :model-value="!!requestFor && pending" position="bottom" @update:model-value="v => !v && closeRequest()">
            <div class="sheet">
                <div v-touch-swipe.down="closeRequest" class="sheet-grip">
                    <div class="sheet-handle" />
                    <div v-if="!requestGroups.includes(requestFor)" class="notice">{{ $t('seller_profile.request_other_pending') }}</div>
                    <div class="sheet-title">{{ $t('seller_profile.request_title') }}</div>
                </div>
                <div>
                    <div v-for="f in request.fields" :key="f" class="kv">
                        <span>{{ fieldName(f) }}</span>
                        <span class="kv-value">{{ requestValue(f) }}</span>
                    </div>
                    <div v-if="request.photo_required" class="kv">
                        <span>{{ $t('seller_profile.field_passport_photo') }}</span>
                        <span v-if="request.photo_count" class="kv-value">{{ $t('seller_profile.request_photo_count', { n: request.photo_count }) }}</span>
                        <span v-else class="kv-value photo-missing"><AlertTriangle :size="14" aria-hidden="true" class="sub-icon" />{{ $t('seller_profile.request_photo_missing') }}</span>
                    </div>
                </div>
                <!-- Missing photo: upload is the main action. A second photo (max per kind) can follow. -->
                <q-btn v-if="request.photo_required && request.photo_count < (completion.limits?.max_files_per_kind || 0)"
                    :unelevated="!request.photo_count" :outline="!!request.photo_count" no-caps class="btn-save"
                    :color="request.photo_count ? undefined : 'amber'" :text-color="request.photo_count ? undefined : 'black'"
                    :label="$t('seller_profile.request_add_photo')" :loading="requestBusy" @click="$refs.requestPhoto.click()" />
                <input ref="requestPhoto" type="file" accept="image/jpeg,image/png,application/pdf" hidden @change="onRequestPhoto">
                <div class="sheet-hint">{{ $t('seller_profile.request_sent_at', { time: sentAt() }) }}</div>
                <div v-if="requestError" class="form-error" role="alert"><AlertTriangle :size="14" aria-hidden="true" class="sub-icon" />{{ requestError }}</div>
                <div class="btn-row">
                    <q-btn outline no-caps class="btn-save" :label="$t('seller_profile.request_close')" @click="closeRequest" />
                    <q-btn outline no-caps class="btn-save btn-danger-outline" :label="$t('seller_profile.request_cancel')" @click="confirmCancel = true" />
                </div>
            </div>
        </q-dialog>

        <q-dialog v-model="confirmCancel">
            <div class="confirm">
                <div class="sheet-title">{{ $t('seller_profile.request_cancel_title') }}</div>
                <div class="sheet-hint">{{ $t('seller_profile.request_cancel_text') }}</div>
                <div v-if="requestError" class="form-error" role="alert"><AlertTriangle :size="14" aria-hidden="true" class="sub-icon" />{{ requestError }}</div>
                <div class="btn-row">
                    <q-btn v-close-popup outline no-caps class="btn-save" :label="$t('seller_profile.request_keep')" :disable="requestBusy" />
                    <q-btn unelevated no-caps class="btn-save btn-danger" :label="$t('seller_profile.request_cancel')" :loading="requestBusy" @click="cancelRequest" />
                </div>
            </div>
        </q-dialog>

        <q-dialog :model-value="!!editing" position="bottom" @update:model-value="v => !v && close()">
            <div class="sheet">
                <!-- Swipe only here: inside the description box a swipe scrolls the text -->
                <div v-touch-swipe.down="close" class="sheet-grip">
                    <div class="sheet-handle" />
                    <div class="sheet-title">{{ $t(sheet.label) }}</div>
                </div>
                <!-- Not a q-input hint: Quasar positions hints absolutely, a 2-line one runs into Save -->
                <div v-if="sheet.hint" class="sheet-hint">{{ $t(sheet.hint) }}</div>
                <q-input v-model="value" dark outlined color="amber" autofocus
                    :type="editing === 'description' ? 'textarea' : editing === 'phone' ? 'tel' : 'text'"
                    :autogrow="editing === 'description'" :counter="editing === 'description'" :maxlength="sheet.max"
                    :error="!!fieldError" :error-message="fieldError"
                    @update:model-value="fieldError = ''" />
                <div v-if="formError" class="form-error">{{ formError }}</div>
                <q-btn unelevated no-caps class="btn-save" color="amber" text-color="black"
                    :label="$t('common.button_label_save')" :loading="saving" @click="save" />
            </div>
        </q-dialog>
    </div>
</template>

<style scoped>
/* "Grouped list" like Settings: one surface per section, hairline dividers, 8px rhythm */
.store-profile {
    padding-bottom: 96px;   /* clear of the fixed seller nav */
}

.card {
    background: rgb(255, 255, 255, 0.08);
    border-radius: 12px;
    overflow: hidden;
}

.card--pad {
    padding: 16px;
}

.gap {
    margin-top: 24px;
}

.row {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 16px;
    min-height: 52px;
    color: var(--text-primary);
    text-decoration: none;
}

.row + .row {
    border-top: 1px solid rgba(255, 255, 255, 0.06);
}

.row--tap {
    cursor: pointer;
}

.main {
    flex: 1;
    min-width: 0;
}

.label {
    font-size: 14px;
    font-weight: 500;
}

.sub {
    margin-top: 2px;
    font-size: 12px;
    color: var(--text-secondary);
}

.value {
    max-width: 55%;
    font-size: 14px;
    color: var(--text-secondary);
    text-align: right;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.desc {
    margin-top: 2px;
    font-size: 13px;
    line-height: 1.45;
    color: var(--text-secondary);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}

.desc--empty {
    color: var(--text-muted);
}

.missing {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 600;
    color: #f87171;   /* same as .sub--error: #ef4444 is 4.45:1 on the dark card (BUGS #52) */
}

.missing i {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;   /* same red as the "Missing" text */
}

.thumb {
    flex-shrink: 0;
    background: rgba(245, 166, 35, 0.15);
    color: var(--color-accent);
    font-weight: 700;
}

.thumb img {
    object-fit: cover;
}

.chev {
    flex-shrink: 0;
    color: var(--text-muted);
}

.load-error {
    margin-bottom: 16px;
    font-size: 13px;
    color: var(--color-error);
}

.link-btn {
    color: var(--color-accent);
    font-weight: 600;
}

.sheet {
    width: 100%;
    max-width: 600px;
    padding: 8px 16px calc(16px + env(safe-area-inset-bottom, 0));
    background: var(--bg-surface);
    border-radius: 16px 16px 0 0;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.sheet-grip {
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.sheet-handle {
    align-self: center;
    width: 36px;
    height: 4px;
    border-radius: 2px;
    background: rgba(255, 255, 255, 0.2);
}

.sheet-title {
    font-size: 16px;
    font-weight: 700;
    color: var(--text-primary);
}

.sheet-hint {
    margin-top: -4px;
    font-size: 12px;
    color: var(--text-secondary);
}

.form-error {
    font-size: 12px;
    color: var(--color-error);
}

.btn-save {
    min-height: 44px;
    font-weight: 700;
}

.sub--error {
    color: #f87171;   /* --color-error (#ef4444) is 4.45:1 on the dark card, under 4.5 (BUGS #52) */
}

.sub-icon {
    flex-shrink: 0;
    margin: 0 4px -2px 0;
}

.confirm {
    width: 100%;
    max-width: 400px;
    padding: 20px 16px 16px;
    background: var(--bg-surface);
    border-radius: 14px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.end {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 4px;
    max-width: 55%;
    min-width: 0;
}

.end .value {
    max-width: 100%;
}

.chip {
    flex-shrink: 0;
    white-space: nowrap;
    padding: 2px 8px;
    border-radius: 10px;
    font-size: 12px;
    font-weight: 600;
    background: #fef3c7;
    color: #854d0e;   /* 6.9:1 on the pale yellow */
}

.notice {
    padding: 10px 12px;
    border-radius: 8px;
    font-size: 13px;
    background: rgba(245, 166, 35, 0.12);
    color: var(--text-primary);
}

.kv {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    min-height: 40px;
    font-size: 14px;
    color: var(--text-secondary);
}

.kv + .kv {
    border-top: 1px solid rgba(255, 255, 255, 0.06);
}

.kv-value {
    color: var(--text-primary);
    text-align: right;
    overflow-wrap: anywhere;
}

.btn-row {
    display: flex;
    gap: 8px;
}

.btn-row > * {
    flex: 1;
}

.btn-danger {
    background: #b91c1c;   /* white on the error red is 3.8:1; this one 6.5:1 */
    color: #fff;
}

/* Red on the sheet surface (#1f2940): the error token gives 3.9:1, this lighter red 5.3:1 */
.btn-danger-outline,
.sheet .form-error,
.confirm .form-error,
.kv-value.photo-missing {
    color: #f87171;
}
</style>
