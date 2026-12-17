<script setup lang="ts">
import { useRouter } from "vue-router";
import noExist from "../../assets/status/404.svg";

const router = useRouter();
</script>

<template>
  <section class="not-found">
    <img :src="noExist" alt="" width="252" height="294" />
    <div>
      <h1>404</h1>
      <p>页面不存在，请从工作台重新选择。</p>
      <el-button type="primary" @click="router.push('/')">返回首页</el-button>
    </div>
  </section>
</template>

<style scoped>
.not-found { display: flex; align-items: center; justify-content: center; min-height: 65vh; gap: 48px; }
h1 { margin-bottom: 12px; font-size: 40px; }
p { margin-bottom: 18px; color: var(--el-text-color-secondary); }
@media (max-width: 680px) {
  .not-found { flex-direction: column; gap: 16px; text-align: center; }
  img { width: 150px; height: auto; }
}
</style>
