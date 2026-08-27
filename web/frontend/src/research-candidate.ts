import { createApp } from 'vue'
import './design-tokens.css'
import './style.css'
import './frontend-redesign.css'
import './strategy-library.css'
import ResearchWorkspaceShell from './app/ResearchWorkspaceShell.vue'

const candidateRoute = new URLSearchParams(window.location.search).get('__route')
if (window.location.pathname === '/research-candidate.html' && candidateRoute?.startsWith('/')) {
  window.history.replaceState(window.history.state, '', candidateRoute)
}

createApp(ResearchWorkspaceShell).mount('#app')
