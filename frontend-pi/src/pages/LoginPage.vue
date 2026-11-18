<script setup lang="ts">
import { onMounted,ref } from "vue";
import { useRouter } from "vue-router";
import { DEVICE_LOGIN_KEY } from "../config";
import { login,session,refreshSession } from "../services/session";
const loginName=ref(""),password=ref(""),error=ref(""),busy=ref(false),router=useRouter();
onMounted(async()=>{try{const override=localStorage.getItem(DEVICE_LOGIN_KEY);if(override&&override.length<100){loginName.value=override;return;}}catch{}try{const r=await fetch(`${import.meta.env.BASE_URL}device.json`,{cache:"no-store"});const c=await r.json();if(typeof c.defaultLoginName==="string"&&c.defaultLoginName.length<100)loginName.value=c.defaultLoginName;}catch{}});
async function submit(){if(busy.value)return;busy.value=true;error.value="";try{await login(loginName.value.trim(),password.value);password.value="";await router.replace("/tasks");}catch(e){error.value=e instanceof Error?e.message:"登录失败，请重试。";}finally{password.value="";busy.value=false;}}
</script>
<template><section class="login card"><div class="eyebrow">欢迎回来</div><h1>开始今天的练习</h1><p class="muted">使用自己的学生账号登录。</p><form @submit.prevent="submit"><label>学生账号<input v-model="loginName" name="username" autocomplete="username" inputmode="numeric" aria-label="学生账号" required></label><label>密码<input v-model="password" name="password" type="password" autocomplete="current-password" aria-label="密码" required></label><p v-if="error||session.error" class="error" role="alert">{{error||session.error}}</p><button type="submit" class="primary" :disabled="busy||!session.networkReady">{{busy?'正在登录…':'登录'}}</button><button v-if="!session.networkReady" type="button" @click="refreshSession">联网后重试</button></form><p class="hint">登录保留到主动退出、改密或账号停用。请核对上方姓名后答题。</p></section></template>
