<script>
import { mapWritableState, mapActions } from 'pinia';
import { useAuthStore } from '@/stores/auth/authStore';
import { UserRound, Mail, LockKeyhole } from 'lucide-vue-next';

// Name, email and password of the app's sign-up form (/signup, /paskulitan): values, checks and errors in authStore.
export default {

    components: {
        UserRound,
        Mail,
        LockKeyhole
    },

    computed: {
        ...mapWritableState(useAuthStore, [
            "inputSignUpFullName",
            "inputSignUpEmail",
            "inputSignUpPassword",
            "errors"
        ])
    },

    methods: {
        ...mapActions(useAuthStore, [
            "validateField"
        ])
    }
}
</script>

<template>
    <div class="signup-fields">
        <div class="input-label">
            {{ $t('auth_page.auth_input_fields.common.input_label_full_name') }}
        </div>

        <div class="input-container">
            <q-input
            dense
            outlined
            type="text"
            class="input"
            bg-color="bgInputField"
            :placeholder="$t('auth_page.auth_input_fields.common.placeholder_full_name')"
            :error="!!errors.inputSignUpFullName"
            :error-message="errors.inputSignUpFullName"
            @blur="validateField('inputSignUpFullName')"
            v-model="inputSignUpFullName"
            >
                <template v-slot:prepend>
                     <UserRound color="white" class="icon"/>
                </template>
                <template v-slot:hint>
                    <span class="hint-text">{{ $t('auth_page.auth_input_fields.common.hint_full_name') }}</span>
                </template>
            </q-input>
        </div>

        <div class="input-label">
            {{ $t('auth_page.auth_input_fields.common.input_label_email') }}
        </div>

        <div class="input-container">
            <q-input
            dense
            outlined
            type="text"
            class="input"
            bg-color="bgInputField"
            :placeholder="$t('auth_page.auth_input_fields.common.placeholder_email')"
            :error="!!errors.inputSignUpEmail"
            :error-message="errors.inputSignUpEmail"
            @blur="validateField('inputSignUpEmail')"
            v-model="inputSignUpEmail"
            >
                <template v-slot:prepend>
                     <Mail color="white" class="icon"/>
                </template>

                <template v-slot:hint>
                    <span class="hint-text">{{ $t('auth_page.auth_input_fields.common.hint_email') }}</span>
                </template>
            </q-input>
        </div>
        <slot name="after-email" />

        <div class="input-label">
            {{ $t('auth_page.auth_input_fields.common.input_label_password') }}
        </div>

        <div class="input-container">
            <q-input
            dense
            outlined
            type="password"
            class="input"
            bg-color="bgInputField"
            :placeholder="$t('auth_page.auth_input_fields.common.placeholder_password')"
            :error="!!errors.inputSignUpPassword"
            :error-message="errors.inputSignUpPassword"
            @blur="validateField('inputSignUpPassword')"
        
            v-model="inputSignUpPassword"
            >
                <template v-slot:prepend>
                     <LockKeyhole color="white" class="icon"/>
                </template>

                <template v-slot:hint>
                    <span class="hint-text">{{ $t('auth_page.auth_input_fields.common.hint_password') }}</span>
                </template>
            
            </q-input>
        </div>
    </div>
</template>

<style lang="scss" scoped>
.signup-fields {
    width: 100%;
}

.input-label {
    font-weight: 700;
    font-size: 10px;
    margin-bottom: 5px;
}

.input-container {
    display: flex;
    align-items: center;
    width: 100%;
    border-radius: .75rem;
    margin-bottom: 10px;
}

.icon {
    margin-right: 10px;
}

.input {
    width: 100%;
}

:deep(.q-field__native::placeholder) {
    font-family: $sariko-font-family-secondary; 
    font-size: 12px;
    color: rgba(255, 255, 255, 0.25);
}

:deep(.q-field__native) {
    color: #ffffff; 
}

:deep(.q-field__control) {
    border-radius: 0.75rem;
}

.hint-text {
    color: rgb(255, 255, 255, 0.5)
}
</style>
