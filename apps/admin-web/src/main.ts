import { createPinia } from 'pinia'
import { createApp } from 'vue'
import {
  ElAlert, ElButton, ElCheckbox, ElCheckboxGroup, ElDialog, ElDrawer, ElIcon,
  ElImage, ElImageViewer, ElInput, ElOption, ElSelect, ElSkeleton, ElTable, ElTableColumn, ElTag, ElTree,
} from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import '../../../packages/ui-tokens/tokens.css'
import './tokens.css'
import './style.css'

const app = createApp(App).use(createPinia())
for (const component of [
  ElAlert, ElButton, ElCheckbox, ElCheckboxGroup, ElDialog, ElDrawer, ElIcon,
  ElImage, ElImageViewer, ElInput, ElOption, ElSelect, ElSkeleton, ElTable, ElTableColumn, ElTag, ElTree,
]) {
  app.use(component)
}
app.mount('#app')
