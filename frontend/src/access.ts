export function workspaceRoute(page: string, hosted: boolean) {
  const [route, query] = page.split('?')
  if (route === 'sandbox') return 'public'
  if (route === 'overview' && (hosted || new URLSearchParams(query).get('scope') === 'sandbox'))
    return 'public'
  if (['overview', 'events', 'sources'].includes(route) || route.startsWith('events/'))
    return hosted ? 'sandbox' : 'private'
  return 'site'
}
