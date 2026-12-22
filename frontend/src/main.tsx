import { StrictMode, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Site } from './Site'
import { Workspace } from './Workspace'
import './styles.css'
import { hosted } from './api'
function App() {
  const [page, setPage] = useState(location.hash.slice(1))
  useLayoutEffect(() => {
    const change = () => setPage(location.hash.slice(1))
    addEventListener('hashchange', change)
    return () => removeEventListener('hashchange', change)
  }, [])
  useLayoutEffect(() => {
    if (page === 'workflow' || page === 'faq' || page === 'product')
      document.getElementById(page)?.scrollIntoView()
    else window.scrollTo(0, 0)
  }, [page])
  const route = page.split('?')[0]
  return ['overview', 'events', 'sources', 'sandbox'].includes(route) || route.startsWith('events/') ? (
    <Workspace page={hosted && route !== 'overview' ? 'sandbox' : route} />
  ) : (
    <Site />
  )
}
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
