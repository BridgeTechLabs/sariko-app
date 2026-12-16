<script>
import { mapState, mapActions } from 'pinia'
import { useProfileCompletionStore, REQUEST_FIELDS } from '@/stores/seller/profileCompletionStore'
import { BANKS, NATIONALITIES } from '@/stores/join/joinStore'
import { AlertTriangle } from 'lucide-vue-next'
import AddressForm from '@/components/account/AddressForm.vue'
import SectionTitle from '@/components/shared/SectionTitle.vue'

// Backend error code -> [field, i18n key]. Field '' = message above the Save button.
const ERRORS = {
    under_age: ['date_of_birth', 'join_page.error_age'],
    invalid_id_type: ['id_type', 'join_page.error_required'],
    invalid_id_number: ['id_number', 'seller_profile.error_id_number'],
    id_expiry_required: ['id_expiry_date', 'join_page.error_required'],
    id_expired: ['id_expiry_date', 'seller_profile.error_id_expired'],
    id_expiring: ['id_expiry_date', 'seller_profile.error_id_expiring'],
    invalid_email: ['email', 'join_page.error_email'],
    invalid_bank_account: ['bank_account_number', 'join_page.error_account_number'],
    invalid_tax_code: ['tax_code', 'join_page.error_tax_code'],
    invalid_phone: ['phone', 'join_page.error_phone'],
    agreement_required: ['agreed', 'seller_profile.error_agree'],
    consent_required: ['agreed', 'seller_profile.error_agree'],
    signature_mismatch: ['signature_name', 'join_page.error_signature'],
    invalid_full_name: ['full_name', 'join_page.error_full_name'],
    agreement_outdated: ['', 'seller_profile.error_outdated'],
    missing_group: ['', 'seller_profile.error_missing_group'],
    invalid_location: ['', 'seller_profile.error_location'],
    file_too_large: ['id_document', 'join_page.error_file_size'],
    invalid_file_type: ['id_document', 'join_page.error_file_type'],
    too_many_files: ['id_document', 'join_page.error_too_many_files'],
    group_open: ['', 'seller_profile.error_missing_group'],
    request_pending: ['', 'seller_profile.error_request_pending'],
    too_many_requests: ['', 'seller_profile.error_too_many_requests'],
    nothing_to_save: ['', 'seller_profile.error_nothing_to_save'],
    id_document_required: ['id_document', 'seller_profile.error_id_document_required'],
    not_pending: ['', 'seller_profile.error_not_pending'],
}
const PHOTO_FIELDS = ['full_name', 'id_number', 'id_type', 'id_expiry_date']   // a passport change needs a new photo

export default {
    name: 'ProfileCompletionForm',

    components: { AddressForm, AlertTriangle, SectionTitle },

    data() {
        return {
            banks: BANKS,
            nationalities: NATIONALITIES,
            shown: [],          // cards to show: the groups missing when the page opened (+ editGroup)
            editGroup: null,    // complete group opened from Store profile: its changes wait for the admin (T235)
            confirming: false,  // the "Changes to review" dialog
            form: null,
            idFile: null,       // passport photo, sent right after the identity is saved
            errors: {},
            saving: false,
        }
    },

    computed: {
        ...mapState(useProfileCompletionStore, ['data', 'missing', 'loading']),
        limits() {
            return this.data?.limits || {}
        },
        prefill() {
            return this.data?.prefill || {}
        },
        idTypes() {
            return [
                { value: 'cccd', label: this.$t('join_page.id_type_cccd') },
                { value: 'passport', label: this.$t('join_page.id_type_passport') },
            ]
        },
        residentOptions() {
            return ['yes', 'no'].map(v => ({ value: v, label: this.$t(`join_page.resident_${v}`) }))
        },
        // A passport photo is needed when the seller picks passport, or saved one without a photo.
        // Editing a complete ID: only when the change needs a new one.
        needsPassportPhoto() {
            if (this.editGroup === 'identity') return this.form.id_type === 'passport' && this.changedFields.some(f => PHOTO_FIELDS.includes(f))
            return (this.has('identity') && this.form.id_type === 'passport') || this.missing.includes('id_document')
        },
        // The ID card also shows the account holder, so a new name can bring the matching holder along (L116).
        holderInIdentity() {
            return this.editGroup === 'identity' && !this.missing.includes('bank')
        },
        // Complete groups this Save sends for review.
        requestGroups() {
            if (!this.editGroup) return []
            const holder = this.holderInIdentity && this.form.bank_account_holder.trim() !== this.prefill.bank_account_holder
            return this.editGroup === 'identity' && holder ? ['identity', 'bank'] : [this.editGroup]
        },
        // Fields that differ from the saved ones; an empty ID / account number keeps the saved one.
        changedFields() {
            return this.requestGroups.flatMap(g => Object.entries(this.groupBody(g)).filter(([k, v]) =>
                k.endsWith('_number') ? !!v.trim() : String(v ?? '').trim() !== String(this.prefill[k] ?? '').trim()).map(([k]) => k))
        },
        fullName() {
            return this.form.full_name || this.prefill.full_name
        },
        // The pickup address is saved by its own form above; the rest goes in one request.
        waitingForAddress() {
            return this.has('pickup_address') && this.missing.includes('pickup_address')
        },
        canSave() {
            // Only the passport photo missing and none picked: Save still runs and says so under the photo field.
            return !this.saving && !this.waitingForAddress
        },
        // Cards on the page, in order: each is numbered "n/total" when there are several.
        steps() {
            const shows = {
                identity: this.has('identity') || this.has('id_document'), tax: this.has('tax'), bank: this.has('bank'),
                contact: this.has('phone') || this.has('pickup_address'), agreement: this.has('agreement'),
            }
            return Object.keys(shows).filter(k => shows[k])
        },
        // YYYYMMDD -> DD/MM/YYYY
        agreementDate() {
            const v = String(this.data?.agreement_version_current || '')
            return `${v.slice(6, 8)}/${v.slice(4, 6)}/${v.slice(0, 4)}`
        },
        payloadGroups() {
            return this.shown.filter(g => !['pickup_address', 'id_document'].includes(g) && this.missing.includes(g))
        },
        fieldNames() {
            const idNumber = `seller_profile.field_id_number_${this.form.id_type === 'passport' ? 'passport' : 'cccd'}`
            return this.changedFields.map(f => this.$t(f === 'id_number' ? idNumber : `seller_profile.field_${f}`)).join(', ')
        },
    },

    methods: {
        ...mapActions(useProfileCompletionStore, ['fetch', 'save', 'uploadIdDocument', 'sendChangeRequest']),

        has(group) {
            return this.shown.includes(group)
        },

        // Still to send: shown when the page opened AND still missing after a save (the API refuses a complete group)
        pending(group) {
            return this.has(group) && this.missing.includes(group)
        },

        stepTitle(key) {
            const title = this.$t(`seller_profile.group_${key}`)
            return this.steps.length > 1 ? this.$t('seller_profile.step_title', { n: this.steps.indexOf(key) + 1, total: this.steps.length, title }) : title
        },

        // Store profile links here with ?section=<group>: open on that card.
        async scrollToSection() {
            const q = this.$route.query.section
            const key = q === 'id_document' ? 'identity' : q
            if (!this.steps.includes(key)) return
            await this.$nextTick()
            this.$el.querySelector(`#step-${key}`)?.scrollIntoView({ behavior: 'instant', block: 'start' })
        },

        err(field) {
            return this.errors[field] || ''
        },

        initForm() {
            const p = this.prefill
            const knownNationality = !p.nationality || NATIONALITIES.includes(p.nationality)
            const knownBank = !p.bank_name || BANKS.includes(p.bank_name)
            this.form = {
                full_name: p.full_name, date_of_birth: p.date_of_birth || '',
                nationality: knownNationality ? p.nationality : 'Other', nationality_other: knownNationality ? '' : p.nationality,
                id_type: p.id_type || 'cccd', id_number: '', id_expiry_date: p.id_expiry_date || '',
                residential_address: p.residential_address, email: p.email,
                tax_resident: p.tax_resident === true ? 'yes' : p.tax_resident === false ? 'no' : null, tax_code: p.tax_code,
                bank_name: knownBank ? p.bank_name : 'Other', bank_name_other: knownBank ? '' : p.bank_name,
                bank_account_number: '', bank_account_holder: p.bank_account_holder,
                phone: p.phone,
                agree_accurate: false, agree_data: false, agree_agreement: false, signature_name: '',
            }
        },

        groupBody(group) {
            const f = this.form
            if (group === 'identity') {
                return {
                    full_name: f.full_name, date_of_birth: f.date_of_birth || null,
                    nationality: f.nationality === 'Other' ? f.nationality_other : f.nationality,
                    id_type: f.id_type, id_number: f.id_number, id_expiry_date: f.id_expiry_date || null,
                    residential_address: f.residential_address, email: f.email,
                }
            }
            if (group === 'tax') return { tax_resident: f.tax_resident ? f.tax_resident === 'yes' : null, tax_code: f.tax_code }
            return {
                bank_name: f.bank_name === 'Other' ? f.bank_name_other : f.bank_name,
                bank_account_number: f.bank_account_number, bank_account_holder: f.bank_account_holder,
            }
        },

        payload() {
            const f = this.form
            const body = {}
            for (const g of Object.keys(REQUEST_FIELDS)) if (this.pending(g)) body[g] = this.groupBody(g)
            if (this.pending('phone')) body.phone = f.phone
            if (this.pending('agreement')) {
                body.agreement = {
                    agreed: f.agree_accurate && f.agree_agreement, personal_data_consent: f.agree_data,
                    agreement_version: this.data.agreement_version_current, signature_name: f.signature_name,
                }
            }
            return body
        },

        showError(e) {
            const d = e?.response?.data?.detail
            const [field, key] = ERRORS[d?.code] || ['', 'seller_profile.error_save']
            const params = {
                ...this.limits, ...d,
                minAge: this.limits.min_age, mb: this.limits.max_file_mb, maxFiles: this.limits.max_files_per_kind,
                items: (d?.groups || []).map(g => this.$t(`seller_profile.group_${g}`)).join(', '),
            }
            this.errors = { [d?.code === 'missing_field' ? d.field : field]: this.$t(d?.code === 'missing_field' ? 'join_page.error_required' : key, params) }
            this.revealError()
        },

        // Save sits at the bottom, the field in error is often far above it: scroll there and say so (BUGS #43).
        // A form error stays as a line right above Save, no toast (T235).
        async revealError() {
            await this.$nextTick()
            this.$el.querySelector('.q-field--error, .field-error, .form-error')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
            if (!this.errors['']) this.$q.notify({ classes: 'quasar-notify-negative', message: this.$t('seller_profile.check_red'), position: 'bottom', timeout: 2500 })
        },

        async onSave() {
            if (!this.canSave) return
            this.errors = {}
            // checked here, before the dialog; only a missing group shown with it changed (e.g. a new agreement): saved straight
            if (this.editGroup && (this.changedFields.length || !this.payloadGroups.length)) {
                const error = !this.changedFields.length ? ['', 'seller_profile.error_nothing_to_save']
                    : this.needsPassportPhoto && !this.idFile ? ['id_document', 'seller_profile.error_id_document_required'] : null
                if (error) {
                    this.errors = { [error[0]]: this.$t(error[1]) }
                    this.revealError()
                } else this.confirming = true
                return
            }
            await this.saveAll()
        },

        // Missing groups first, then the change request: a failed request keeps what was saved.
        async saveAll() {
            const request = this.editGroup && this.changedFields.length > 0
            this.confirming = false
            this.saving = true
            this.errors = {}
            try {
                if (this.payloadGroups.length) await this.save(this.payload())
                if (this.idFile && this.missing.includes('id_document')) {
                    await this.uploadIdDocument(this.idFile)
                    this.idFile = null
                }
                if (this.missing.includes('id_document')) {   // passport saved without its photo
                    if (!this.shown.includes('id_document')) this.shown.push('id_document')
                    this.errors = { id_document: this.$t('join_page.error_id_document') }
                    this.revealError()
                    return
                }
                if (request) {
                    const body = Object.fromEntries(this.requestGroups.map(g => [g, this.groupBody(g)]))
                    // The email box may show the login email; untouched, it is no change ("" = keep)
                    if (body.identity && !this.changedFields.includes('email')) body.identity.email = ''
                    await this.sendChangeRequest(body, this.needsPassportPhoto ? this.idFile : null)
                }
                this.$q.notify({
                    classes: 'quasar-notify-positive',
                    message: `✔️ ${this.$t(request ? 'seller_profile.request_sent' : 'seller_profile.saved')}`,
                    position: 'bottom',
                    timeout: 1500,
                })
                this.$router.push('/seller/me/profile')   // Store profile reloads the missing rows
            } catch (e) {
                this.showError(e)
            } finally {
                this.saving = false
            }
        },
    },

    async mounted() {
        await this.fetch()
        // Store profile opens a complete row with ?section=<group>; a request needs the ID complete, one at a time.
        const q = this.$route.query.section
        if (Object.keys(REQUEST_FIELDS).includes(q) && this.data && !this.missing.includes(q) && !this.missing.includes('identity')
            && this.data.change_request?.status !== 'pending') this.editGroup = q
        this.shown = [...this.missing, ...(this.editGroup ? [this.editGroup] : [])]
        this.initForm()
        this.scrollToSection()
    },
}
</script>

<template>
    <div class="profile-form">
        <div v-if="!form" class="form-skeleton">
            <q-skeleton v-for="n in 3" :key="n" type="rect" height="140px" animation="pulse" class="sk-card" />
        </div>

        <template v-else>
            <div v-if="!shown.length" class="all-done">{{ $t('seller_profile.all_done') }}</div>
            <div v-else class="form-hint">{{ $t(shown.some(g => g !== editGroup) ? 'seller_profile.form_hint' : 'seller_profile.edit_hint') }}</div>

            <!-- Identity + ID document -->
            <div v-if="steps.includes('identity')" id="step-identity">
                <SectionTitle>{{ stepTitle('identity') }}</SectionTitle>
                <div class="card">
                <template v-if="has('identity')">
                    <div class="card-hint">{{ $t('join_page.about_hint') }}</div>
                    <q-input v-model="form.full_name" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_full_name')" :hint="$t('join_page.hint_full_name')" :error="!!err('full_name')" :error-message="err('full_name')" maxlength="300" />
                    <q-input v-model="form.date_of_birth" dark outlined dense hide-bottom-space color="amber" stack-label type="date" :label="$t('join_page.label_date_of_birth')" :error="!!err('date_of_birth')" :error-message="err('date_of_birth')" />
                    <q-select v-model="form.nationality" dark outlined dense hide-bottom-space color="amber" :options="nationalities" :label="$t('join_page.label_nationality')" :error="!!err('nationality')" :error-message="err('nationality')" />
                    <q-input v-if="form.nationality === 'Other'" v-model="form.nationality_other" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_nationality_other')" maxlength="300" />
                    <div class="field-label">{{ $t('join_page.label_id_type') }}</div>
                    <q-option-group v-model="form.id_type" :options="idTypes" type="radio" inline dark color="amber" />
                    <q-input v-model="form.id_number" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_id_number')" :hint="prefill.id_number_masked ? $t('seller_profile.hint_keep_number', { masked: prefill.id_number_masked }) : undefined" :error="!!err('id_number')" :error-message="err('id_number')" maxlength="300" />
                    <q-input v-model="form.id_expiry_date" dark outlined dense hide-bottom-space color="amber" stack-label type="date" :label="$t('seller_profile.label_id_expiry')" :hint="form.id_type === 'passport' ? $t('seller_profile.hint_passport_validity', { months: limits.min_id_validity_months }) : undefined" :error="!!err('id_expiry_date')" :error-message="err('id_expiry_date')" />
                    <q-input v-model="form.residential_address" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_residential_address')" :hint="$t('join_page.hint_residential_address')" :error="!!err('residential_address')" :error-message="err('residential_address')" maxlength="300" />
                    <q-input v-model="form.email" dark outlined dense hide-bottom-space color="amber" type="email" :label="$t('join_page.label_email')" :hint="$t('join_page.hint_optional')" :error="!!err('email')" :error-message="err('email')" maxlength="300" />
                    <div v-if="form.id_type === 'cccd'" class="card-hint">{{ $t('seller_profile.hint_no_cccd_photo') }}</div>
                    <q-input v-if="holderInIdentity" v-model="form.bank_account_holder" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_bank_account_holder')" :hint="$t('join_page.hint_bank_account_holder')" :error="!!err('bank_account_holder')" :error-message="err('bank_account_holder')" maxlength="300" />
                </template>
                <template v-if="needsPassportPhoto">
                    <div class="field-label">{{ $t('seller_profile.label_passport_photo') }}</div>
                    <!-- Not a q-file hint: Quasar positions hints absolutely, a 3-line one spills out of the card -->
                    <div class="card-hint">{{ $t('join_page.documents_hint', { mb: limits.max_file_mb }) }}</div>
                    <q-file v-model="idFile" dark outlined dense hide-bottom-space color="amber" accept="image/jpeg,image/png,application/pdf" :label="$t('join_page.documents_add')" :error="!!err('id_document')" :error-message="err('id_document')" />
                </template>
                </div>
            </div>

            <!-- Tax -->
            <div v-if="steps.includes('tax')" id="step-tax">
                <SectionTitle>{{ stepTitle('tax') }}</SectionTitle>
                <div class="card">
                <div class="field-label">{{ $t('join_page.label_tax_resident') }}</div>
                <q-option-group v-model="form.tax_resident" :options="residentOptions" type="radio" inline dark color="amber" />
                <div v-if="err('tax_resident')" class="field-error">{{ err('tax_resident') }}</div>
                <q-input v-model="form.tax_code" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_tax_code')" :hint="$t('join_page.hint_optional')" :error="!!err('tax_code')" :error-message="err('tax_code')" maxlength="300" />
                </div>
            </div>

            <!-- Bank -->
            <div v-if="steps.includes('bank')" id="step-bank">
                <SectionTitle>{{ stepTitle('bank') }}</SectionTitle>
                <div class="card">
                <div class="card-hint">{{ $t('join_page.payout_hint') }}</div>
                <q-select v-model="form.bank_name" dark outlined dense hide-bottom-space color="amber" :options="banks" :label="$t('join_page.label_bank_name')" :error="!!err('bank_name')" :error-message="err('bank_name')" />
                <q-input v-if="form.bank_name === 'Other'" v-model="form.bank_name_other" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_bank_name_other')" maxlength="300" />
                <q-input v-model="form.bank_account_number" dark outlined dense hide-bottom-space color="amber" inputmode="numeric" :label="$t('join_page.label_bank_account_number')" :hint="prefill.bank_account_number_masked ? $t('seller_profile.hint_keep_number', { masked: prefill.bank_account_number_masked }) : undefined" :error="!!err('bank_account_number')" :error-message="err('bank_account_number')" maxlength="30" />
                <q-input v-model="form.bank_account_holder" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_bank_account_holder')" :hint="$t('join_page.hint_bank_account_holder')" :error="!!err('bank_account_holder')" :error-message="err('bank_account_holder')" maxlength="300" />
                </div>
            </div>

            <!-- Contact + pickup address -->
            <div v-if="steps.includes('contact')" id="step-contact">
                <SectionTitle>{{ stepTitle('contact') }}</SectionTitle>
                <div class="card">
                <q-input v-if="has('phone')" v-model="form.phone" dark outlined dense hide-bottom-space color="amber" type="tel" :label="$t('join_page.label_phone')" :hint="$t('join_page.hint_phone')" :error="!!err('phone')" :error-message="err('phone')" maxlength="30" />
                <template v-if="has('pickup_address')">
                    <div class="field-label">{{ $t('join_page.label_pickup_address') }}</div>
                    <div class="card-hint">{{ $t('join_page.hint_pickup_address') }}</div>
                    <div v-if="!waitingForAddress" class="saved-note">✔️ {{ $t('seller_profile.address_saved') }}</div>
                    <AddressForm embedded @saved="fetch" />
                </template>
                </div>
            </div>

            <!-- Agreement -->
            <div v-if="steps.includes('agreement')" id="step-agreement">
                <SectionTitle>{{ stepTitle('agreement') }}</SectionTitle>
                <div class="card">
                <a href="/docs/sariko_seller_agreement.html" target="_blank" class="doc-link">{{ $t('join_page.agreement_open') }}</a>
                <q-checkbox v-model="form.agree_accurate" class="agree" dark color="amber" :label="$t('join_page.agree_accurate')" />
                <q-checkbox v-model="form.agree_data" class="agree" dark color="amber" :label="$t('join_page.agree_data')" />
                <q-checkbox v-model="form.agree_agreement" class="agree" dark color="amber" :label="$t('join_page.agree_agreement', { version: agreementDate })" />
                <div v-if="err('agreed')" class="field-error">{{ err('agreed') }}</div>
                <q-input v-model="form.signature_name" dark outlined dense hide-bottom-space color="amber" :label="$t('join_page.label_signature')" :hint="fullName ? $t('join_page.hint_signature', { name: fullName }) : undefined" :error="!!err('signature_name')" :error-message="err('signature_name')" maxlength="300" />
                </div>
            </div>

            <template v-if="shown.length">
                <div v-if="err('')" class="form-error" role="alert"><AlertTriangle :size="14" aria-hidden="true" />{{ err('') }}</div>
                <div v-if="waitingForAddress" class="card-hint">{{ $t('seller_profile.hint_save_address_first') }}</div>
                <q-btn unelevated no-caps class="btn-save" color="amber" text-color="black" :label="$t('seller_profile.save')" :loading="saving" :disable="!canSave" @click="onSave" />
            </template>

            <q-dialog v-model="confirming">
                <div class="review">
                    <div class="review-title">{{ $t('seller_profile.review_title') }}</div>
                    <ul>
                        <li>{{ $t('seller_profile.review_fields', { fields: fieldNames }) }}</li>
                        <li v-if="changedFields.some(f => f.startsWith('bank_'))">{{ $t('seller_profile.review_bank') }}</li>
                        <li v-if="changedFields.some(f => f.startsWith('tax_'))">{{ $t('seller_profile.review_tax') }}</li>
                        <li>{{ $t('seller_profile.review_days', { n: limits.review_days }) }}</li>
                    </ul>
                    <div class="review-btns">
                        <q-btn v-close-popup flat no-caps class="review-btn" :label="$t('seller_profile.review_back')" />
                        <q-btn unelevated no-caps class="review-btn" color="amber" text-color="black" :label="$t('seller_profile.review_send')" @click="saveAll" />
                    </div>
                </div>
            </q-dialog>
        </template>
    </div>
</template>

<style scoped>
.profile-form {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding-bottom: 96px;   /* clear of the fixed seller nav */
}

.form-hint,
.all-done {
    font-size: 13px;
    color: var(--text-secondary);
}

.card {
    background: rgb(255, 255, 255, 0.08);
    border-radius: 12px;
    padding: 14px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

[id^="step-"] {
    scroll-margin-top: 12px;
}

.agree {
    min-height: 44px;
}

.agree :deep(.q-checkbox__label) {
    font-size: 14px;
    line-height: 1.4;
}

.card-hint {
    font-size: 12px;
    color: var(--text-secondary);
}

.field-label {
    font-size: 13px;
    color: var(--text-secondary);
    margin-top: 4px;
}

.field-error,
.form-error {
    font-size: 12px;
    color: var(--color-error);
}

.form-error {
    display: flex;
    align-items: center;
    gap: 6px;
}

.saved-note {
    font-size: 13px;
    color: var(--color-success);
}

.doc-link {
    font-size: 13px;
    color: var(--text-active);
}

.btn-save {
    width: 100%;
    min-height: 44px;
    font-weight: 600;
}

.review {
    width: 100%;
    max-width: 400px;
    padding: 20px 16px 16px;
    background: var(--bg-surface);
    border-radius: 14px;
    color: var(--text-primary);
}

.review-title {
    font-size: 16px;
    font-weight: 700;
}

.review ul {
    margin: 12px 0;
    padding-left: 18px;
    font-size: 14px;
    line-height: 1.5;
}

.review-btns {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
}

.review-btn {
    min-height: 44px;
    font-weight: 600;
}

.sk-card {
    border-radius: 12px;
    margin-bottom: 12px;
}
</style>
