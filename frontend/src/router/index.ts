import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'
import MaskingView from '@/views/masking/MaskingView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    // 遮蔽试算为独立工作流（凭单、收件簿、复核多对象关联），置于通配模块路由之前。
    { path: '/masking', name: 'masking', component: MaskingView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
