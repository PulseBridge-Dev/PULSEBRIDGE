import { StrictMode, useLayoutEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Site } from './Site'
import { Workspace } from './Workspace'
import './styles.css'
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
  return page === 'overview' || page === 'events' || page.startsWith('events/') || page === 'sources' || page.split('?')[0] === 'sandbox' ? (
    <Workspace page={page.split('?')[0]} />
  ) : (
    <Site />
  )
}
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
