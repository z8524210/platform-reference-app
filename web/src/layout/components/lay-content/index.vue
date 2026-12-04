<template>
  <main class="app-main">
    <router-view v-slot="{ Component, route }">
      <transition name="fade-transform" mode="out-in">
        <component :is="Component" :key="route.path" class="main-content" />
      </transition>
    </router-view>
  </main>
</template>

<style scoped>
.app-main { position: relative; width: 100%; min-height: 100vh; padding: 86px 0 1px; }
.main-content { margin: 24px; }
@media (max-width: 760px) { .main-content { margin: 16px; } }
</style>
