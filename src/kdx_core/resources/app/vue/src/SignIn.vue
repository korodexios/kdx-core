<script setup lang="ts">
import { computed, onMounted, ref } from "vue";

import { SignInError, createFirstAccount, signIn, signInInfo, signInWithPassword } from "./kdx";
import type { SignInInfo } from "./kdx";
import { t } from "./state";

// Shown when the daemon refuses us. A password or a token is typed here and goes only into a
// request body: never into code, the address or storage.
const emit = defineEmits<{ done: [] }>();
const MIN_PASSWORD = 8;
const info = ref<SignInInfo | null>(null);
const name = ref("");
const password = ref("");
const again = ref("");
const code = ref("");
const remember = ref(true);
const token = ref("");
const error = ref("");
const busy = ref(false);

onMounted(async () => {
  info.value = await signInInfo();
});

const methods = computed(() => info.value?.methods ?? ["password", "link", "token"]);
const passwordOn = computed(() => methods.value.includes("password") && !info.value?.strict_refuses_http);
const setup = computed(() => passwordOn.value && info.value?.setup_needed === true);
const plain = computed(() => info.value !== null && !info.value.secure && !info.value.local);

function describe(failure: unknown): string {
  if (!(failure instanceof SignInError)) return (failure as Error).message;
  const text = t(failure.message);
  return failure.status === 429 && failure.wait > 0 ? `${text} (${Math.ceil(failure.wait)} s)` : text;
}

async function attempt(work: () => Promise<void>) {
  error.value = "";
  busy.value = true;
  try {
    await work();
    password.value = again.value = code.value = "";
    emit("done");
  } catch (failure) {
    error.value = describe(failure);
  } finally {
    busy.value = false;
  }
}

const logIn = () => attempt(() => signInWithPassword(name.value.trim(), password.value, remember.value));

function createAccount() {
  if (password.value.length < MIN_PASSWORD) {
    error.value = t("The password must be at least 8 characters long.");
    return;
  }
  if (password.value !== again.value) {
    error.value = t("The two passwords are not the same.");
    return;
  }
  return attempt(async () => {
    const who = name.value.trim().toLowerCase();
    const { token: first } = await createFirstAccount(who, password.value, info.value?.setup_needs_code ? code.value.trim() : undefined);
    // a remembered session from the new password; where the daemon takes no passwords (core.ui.sign_in) the new account's token signs in
    await signInWithPassword(who, password.value, true).catch(() => signIn(first));
  });
}

const withToken = () => attempt(async () => { await signIn(token.value); token.value = ""; });
</script>

<template>
  <div class="signin-page">
  <div class="card signin">
    <p class="signin-brand"><span class="signin-mark" aria-hidden="true">{{ "@TITLE@".charAt(0).toUpperCase() }}</span>@TITLE@</p>
    <h2>{{ setup ? t("Welcome") : t("Sign in") }}</h2>
    <p v-if="plain" class="muted" role="note">
      {{ t("This connection is not encrypted") }}. {{ t("Others on the network could read your password.") }}
    </p>
    <form v-if="setup" class="setup" @submit.prevent="createAccount">
      <p class="muted">{{ t("Create the first account. It is the admin: it can add other people later.") }}</p>
      <input v-model="name" type="text" :aria-label="t('Your name')" :placeholder="t('Your name')" autocomplete="username" />
      <input v-model="password" type="password" :aria-label="t('Password')" :placeholder="t('Password')" autocomplete="new-password" />
      <input v-model="again" type="password" :aria-label="t('Password again')" :placeholder="t('Password again')" autocomplete="new-password" />
      <input v-if="info?.setup_needs_code" v-model="code" type="text" inputmode="numeric" :aria-label="t('Setup code')" :placeholder="t('Setup code')" autocomplete="off" />
      <button type="submit" class="primary" :disabled="busy">{{ t("Create the account") }}</button>
    </form>
    <form v-else-if="passwordOn" class="password" @submit.prevent="logIn">
      <input v-model="name" type="text" :aria-label="t('Your name')" :placeholder="t('Your name')" autocomplete="username" />
      <input v-model="password" type="password" :aria-label="t('Password')" :placeholder="t('Password')" autocomplete="current-password" />
      <label><input v-model="remember" type="checkbox" /> {{ t("Remember me") }}</label>
      <button type="submit" class="primary" :disabled="busy">{{ t("Sign in") }}</button>
    </form>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <details :open="!passwordOn">
      <summary>{{ t("Other ways to sign in") }}</summary>
      <p v-if="methods.includes('link')" class="muted">{{ t("A one-time link") }}: <code>kdx ui link</code></p>
      <form v-if="methods.includes('token')" class="token" @submit.prevent="withToken">
        <p class="muted">{{ t("Paste the token from 'kdx ui --no-browser' or var/chassis.ipc.") }}</p>
        <input v-model="token" type="password" :aria-label="t('Token')" :placeholder="t('Token')" autocomplete="off" />
        <button type="submit" :disabled="busy">{{ t("Sign in") }}</button>
      </form>
    </details>
  </div>
  </div>
</template>
