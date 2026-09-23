import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import FullTranslation from './FullTranslation.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <FullTranslation />
  </StrictMode>,
)
