import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import './styles.css'
import App from './App.tsx'
import { OrgProvider } from './org.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <HashRouter>
      <OrgProvider>
        <App />
      </OrgProvider>
    </HashRouter>
  </StrictMode>,
)
