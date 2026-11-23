import { createApp } from 'vue'
import { Button, Field, Form, Icon } from 'vant'
import 'vant/lib/index.css'
import App from './App.vue'
import '../../../packages/ui-tokens/tokens.css'
import './style.css'

createApp(App).use(Button).use(Field).use(Form).use(Icon).mount('#app')

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`).catch(error => {
    console.warn('移动工作台离线页面注册失败', error)
  })
}
