<template>
  <div class="app-shell">
    <header class="site-header">
      <div class="container header-inner">
        <router-link to="/" class="brand">
          <span class="brand-dot"></span>
          考研院校推荐
          <small>择校 · 评估 · 记录</small>
        </router-link>
        <nav class="nav">
          <router-link to="/" exact-active-class="active">首页</router-link>
          <router-link to="/universities" active-class="active">院校库</router-link>
          <router-link to="/planning" active-class="active">择校情报</router-link>
          <router-link to="/profile" active-class="active">开始评估</router-link>
          <router-link to="/forum" active-class="active">论坛</router-link>
          <router-link to="/feedback" active-class="active">意见台</router-link>
          <router-link to="/review" active-class="active">审核台</router-link>
          <router-link to="/history" active-class="active">我的记录</router-link>
        </nav>
      </div>
    </header>

    <main class="container main-area">
      <router-view />
    </main>

    <footer class="site-footer">
      <div class="container">
        课程实践作品 · 院校、分数线与报录比为脱敏演示数据，请以院校研究生院官网为准 ·
        AI 结论仅供参考，重要决定请人工核实
      </div>
    </footer>
  </div>
</template>
