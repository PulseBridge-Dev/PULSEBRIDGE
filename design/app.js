const $ = (id) => document.getElementById(id)
const initialEvents = [
  {
    id: 'evt_104',
    name: 'payment.confirmed',
    source: 'Checkout API',
    time: '10:00:00',
    routes: [
      ['Orders API', 'ok', '204'],
      ['Team chat', 'ok', '200'],
      ['CRM sync', 'unknown', 'Timeout'],
    ],
  },
  {
    id: 'evt_103',
    name: 'customer.updated',
    source: 'Accounts API',
    time: '09:56:18',
    routes: [['CRM sync', 'bad', '422']],
  },
  {
    id: 'evt_102',
    name: 'refund.processed',
    source: 'Checkout API',
    time: '09:53:42',
    routes: [['Orders API', 'ok', '204']],
  },
  {
    id: 'evt_101',
    name: 'order.created',
    source: 'Checkout API',
    time: '09:48:11',
    routes: [
      ['Orders API', 'ok', '204'],
      ['Team chat', 'ok', '200'],
    ],
  },
  {
    id: 'evt_100',
    name: 'invoice.finalized',
    source: 'Billing API',
    time: '09:41:03',
    routes: [['Orders API', 'ok', '204']],
  },
]
let events = structuredClone(initialEvents)
const words = {
  ok: 'Delivered',
  bad: 'Rejected',
  unknown: 'Outcome unknown',
  wait: 'Queued',
}
const titles = {
  overview: 'Overview',
  events: 'Event explorer',
  incidents: 'Incidents',
  destinations: 'Destinations',
  detail: 'Event detail',
}
let detail,
  selected,
  filter = '',
  query = '',
  statusTimer,
  range = '24h'
const audit = new Map()
const pill = (label, state) =>
  '<span class="pill ' + state + '">' + label + '</span>'
const failed = (event) =>
  event.routes.some(([, state]) => ['bad', 'unknown'].includes(state))
function summary(event) {
  const states = event.routes.map((route) => route[1])
  if (states.every((s) => s === 'ok')) return pill('Delivered', 'ok')
  if (states.includes('wait')) return pill('Replay queued', 'wait')
  if (states.includes('ok')) return pill('Partial failure', 'unknown')
  return states.includes('unknown')
    ? pill('Outcome unknown', 'unknown')
    : pill('Needs attention', 'bad')
}
function openEvent(event) {
  location.hash = 'detail/' + event.id
}
function head(name, description, action = '', label = '') {
  return (
    '<div class="page-head"><div>' +
    (label ? '<p class="eyebrow">' + label + '</p>' : '') +
    '<h1 tabindex="-1">' +
    name +
    '</h1><p class="sub">' +
    description +
    '</p></div>' +
    action +
    '</div>'
  )
}
function table(items) {
  if (!items.length)
    return '<p class="empty">No events match these filters.</p>'
  return (
    '<div class="table-wrap"><table><thead><tr><th scope="col">Event</th><th scope="col">Source</th><th scope="col">Delivery status</th><th scope="col">Destinations</th><th scope="col">Received · UTC</th></tr></thead><tbody>' +
    items
      .map(
        (e) =>
          '<tr><td><button class="text-button" data-event="' +
          e.id +
          '">' +
          e.name +
          '</button><small class="mono">' +
          e.id +
          '</small></td><td>' +
          e.source +
          '</td><td>' +
          summary(e) +
          '</td><td>' +
          e.routes.filter((r) => r[1] === 'ok').length +
          ' of ' +
          e.routes.length +
          ' delivered</td><td class="mono">' +
          e.time +
          '</td></tr>',
      )
      .join('') +
    '</tbody></table></div>'
  )
}
function incidents() {
  const open = events.filter(failed)
  return open.length
    ? open
        .map((e) => {
          const r = e.routes.find((r) => r[1] !== 'ok')
          return (
            '<button class="incident" data-event="' +
            e.id +
            '">' +
            pill(r[1] === 'unknown' ? 'Outcome unknown' : 'Rejected', r[1]) +
            '<strong>' +
            (r[1] === 'unknown'
              ? 'CRM response timed out'
              : 'CRM rejected the payload') +
            '</strong><small>' +
            e.name +
            ' <span>' +
            e.time.slice(0, 5) +
            ' UTC →</span></small></button>'
          )
        })
        .join('')
    : '<p class="empty">No open incidents.</p>'
}
function overview() {
  const cards = [
    [
      'Events received',
      range === '24h' ? '12,846' : '86,214',
      range === '24h' ? 'Last 24 hours' : 'Last 7 days',
      '',
    ],
    [
      'Delivery success',
      range === '24h' ? '99.24%' : '99.12%',
      'Successful HTTP deliveries',
      'mint',
    ],
    [
      'p95 delivery latency',
      range === '24h' ? '284 ms' : '312 ms',
      'Successful attempts',
      '',
    ],
    [
      'Open incidents',
      String(events.filter(failed).length),
      'Requires review',
      'warn',
    ],
  ]
  return (
    head(
      'Integration overview',
      'Monitor event delivery and recover failed destinations.',
      '<button class="primary" id="simulate">＋ Send test event</button>',
    ) +
    '<details class="walkthrough"><summary>Try two recovery scenarios</summary>' +
    '<p>Open the timeout and review why replay is blocked. Then inspect the rejection, enter a repair reason and queue a CRM-only replay.</p>' +
    '<div><button data-event="evt_104">Inspect timeout</button> <button data-event="evt_103">Inspect rejection</button></div></details>' +
    '<dl class="stats">' +
    cards
      .map(
        ([label, value, caption, tone]) =>
          '<div class="metric"><dt>' +
          label +
          '</dt><dd class="' +
          tone +
          '">' +
          value +
          '</dd><small>' +
          caption +
          '</small></div>',
      )
      .join('') +
    '</dl>' +
    '<div class="grid"><section class="panel"><div class="panel-head"><div><h2>Delivery activity</h2><small>Successful and failed attempts</small></div><div class="legend"><span><i></i>Delivered</span><span><i></i>Failed</span></div><select id="range" aria-label="Time range"><option value="24h">24 hours</option><option value="7d" ' +
    (range === '7d' ? 'selected' : '') +
    '>7 days</option></select></div><canvas id="chart" class="chart" aria-label="Illustrative chart showing delivery activity. Most attempts succeeded." role="img"></canvas></section>' +
    '<section class="panel"><div class="panel-head"><div><h2>Needs attention</h2><small>Destinations with unresolved failures</small></div></div>' +
    incidents() +
    '<div class="inc-footer"><button class="text-button" data-page="incidents">Open incident queue →</button></div></section></div>' +
    '<section class="panel table-panel"><div class="panel-head"><h2>Recent events</h2><button class="text-button" data-page="events">All events →</button></div>' +
    table(events.slice(0, 4)) +
    '</section>'
  )
}
function explore() {
  return (
    head(
      'Event explorer',
      'Find an event and inspect every destination attempt.',
    ) +
    '<section class="panel"><div class="panel-head"><h2>Events</h2></div><div class="filters"><input id="search" type="search" aria-label="Search events" placeholder="Search event name or ID"><select id="filter" aria-label="Delivery status"><option value="">All statuses</option><option value="failed">Needs attention</option><option value="complete">Delivered</option></select></div><div id="results"></div></section>'
  )
}
function refreshResults() {
  $('results').innerHTML = table(
    events.filter(
      (e) =>
        (e.name + ' ' + e.id).includes(query.toLowerCase()) &&
        (filter === 'failed'
          ? failed(e)
          : filter === 'complete'
            ? e.routes.every((r) => r[1] === 'ok')
            : true),
    ),
  )
}
function detailPage() {
  const [name, state, result] = detail.routes[selected]
  const unknown = state === 'unknown',
    rejected = state === 'bad'
  const attempts = unknown
    ? [
        ['10:00:01 UTC', '429 · Rate limited', 'Retry-After set to 30 seconds'],
        [
          '10:00:36 UTC',
          'Timeout after 5 seconds',
          'No response received. Remote outcome unknown.',
        ],
      ]
    : rejected
      ? [
          [
            '09:56:19 UTC',
            '422 · Validation failed',
            'CRM confirmed the request was rejected.',
          ],
        ]
      : state === 'wait'
        ? [
            [
              '09:56:19 UTC',
              '422 · Validation failed',
              'Original attempt retained.',
            ],
            [
              'Pending',
              'Replay queued',
              'Only the selected destination will receive another attempt.',
            ],
          ]
        : [
            [
              detail.time + ' UTC',
              result + ' · Accepted',
              'Receiver accepted the request.',
            ],
          ]
  return (
    '<div class="links"><button class="text-button" data-page="events">← Event explorer</button></div>' +
    head(
      detail.name,
      detail.id + '  ·  ' + detail.source + '  ·  ' + detail.time + ' UTC',
      summary(detail),
      'EVENT DETAIL',
    ) +
    '<div class="details"><div><section class="panel pad"><h2>Destinations</h2><p class="sub">Select a destination to view its attempts.</p>' +
    detail.routes
      .map(
        ([route, s], i) =>
          '<button class="delivery" data-route="' +
          i +
          '" aria-pressed="' +
          (i === selected) +
          '"><strong>' +
          route +
          '</strong>' +
          pill(words[s], s) +
          '</button>',
      )
      .join('') +
    '</section>' +
    '<section class="panel pad"><h2>' +
    name +
    ' attempt history</h2><div class="timeline">' +
    attempts
      .map(
        ([time, title, description]) =>
          '<div class="attempt"><small class="mono">' +
          time +
          '</small><strong>' +
          title +
          '</strong><small>' +
          description +
          '</small></div>',
      )
      .join('') +
    '</div></section></div>' +
    '<div><section class="panel pad"><h2>Recovery</h2><p class="sub">Applies to ' +
    name +
    ' only.</p>' +
    (unknown
      ? '<div class="callout"><strong>Check the receiver receipt</strong><p>CRM may have saved the record. Verify its operation key before sending again.</p></div>'
      : rejected
        ? '<div class="callout"><strong>Receiver confirmed rejection</strong><p>Correct the receiver mapping before sending the same event again.</p></div>'
        : state === 'wait'
          ? '<div class="callout ok"><strong>Replay accepted</strong><p>Queued for this destination only.</p></div>'
          : '<div class="callout ok">This destination has already accepted the event.</div>') +
    (unknown || rejected
      ? '<button id="preview" class="primary">Review replay</button>'
      : '') +
    (audit.has(detail.id)
      ? '<p class="mono audit">Audit receipt ' + audit.get(detail.id) + '</p>'
      : '') +
    '</section><section class="panel pad"><h2>Incident evidence</h2><p class="sub">' +
    (unknown
      ? 'CRM throttled the first attempt and timed out on the next. Verify the receiver record before scheduling another send.'
      : rejected
        ? 'HTTP 422 indicates the CRM rejected the request content. Review the mapping at the destination.'
        : 'The delivery timeline records the result for this destination.') +
    '</p></section></div></div>'
  )
}
function preview() {
  const [name, state] = detail.routes[selected],
    eligible = state === 'bad'
  $('dialog-body').innerHTML =
    '<form id="review-form"><p class="eyebrow">RECOVERY REVIEW</p><h2 id="dialog-title">Review replay</h2><dl class="kv"><div><dt>Destination</dt><dd>' +
    name +
    '</dd></div><div><dt>Event</dt><dd class="mono">' +
    detail.id +
    '</dd></div><div><dt>Operation key</dt><dd class="mono">' +
    detail.id +
    '-crm</dd></div><div><dt>Destination version</dt><dd class="mono">v3 · unchanged</dd></div><div><dt>Other destinations</dt><dd>Unaffected</dd></div></dl>' +
    (eligible
      ? '<div class="callout ok">CRM confirmed rejection. Verify the mapping was repaired before you replay.</div><label class="field">Recovery reason<input id="reason" required maxlength="120" placeholder="e.g. Fixed the CRM field mapping"></label>'
      : '<div class="callout"><strong>Replay blocked</strong><p>The previous send may have succeeded. Find the CRM receipt using the operation key above.</p></div>') +
    '<div class="modal-actions"><button type="button" id="close">Close</button><button type="submit" class="primary" ' +
    (eligible ? '' : 'disabled') +
    '>Queue replay</button></div></form>'
  $('replay').showModal()
  $('close').focus()
  $('close').onclick = () => $('replay').close()
  $('review-form').onsubmit = (e) => {
    e.preventDefault()
    if (detail.routes[selected][1] !== 'bad') return
    const reason = $('reason').value.trim()
    if (!reason) {
      $('reason').value = ''
      $('reason').reportValidity()
      return
    }
    detail.routes[selected][1] = 'wait'
    audit.set(detail.id, 'rpl_' + detail.id.slice(4))
    $('replay').close()
    render()
    $('main').querySelector('h1').focus()
    notify('Replay queued for ' + name + ' · ' + audit.get(detail.id))
  }
}
function notify(message) {
  clearTimeout(statusTimer)
  $('toast').textContent = message
  statusTimer = setTimeout(() => ($('toast').textContent = ''), 4400)
}
function simulate() {
  const id = 'evt_' + (105 + events.length - 5)
  const e = {
    id,
    name: 'payment.confirmed',
    source: 'Test sender',
    time: new Date().toISOString().slice(11, 19),
    routes: [
      ['Orders API', 'ok', '204'],
      ['Team chat', 'ok', '200'],
      ['CRM sync', 'unknown', 'Timeout'],
    ],
  }
  events.unshift(e)
  openEvent(e)
  notify('Simulated event ' + id + ' received.')
}
function drawChart() {
  const canvas = $('chart')
  if (!canvas) return
  const w = canvas.clientWidth,
    h = canvas.clientHeight,
    d = devicePixelRatio || 1
  canvas.width = w * d
  canvas.height = h * d
  const ctx = canvas.getContext('2d')
  ctx.scale(d, d)
  const left = 49,
    right = w - 21,
    top = 12,
    bottom = h - 31,
    plot = bottom - top
  const color = (name) =>
    getComputedStyle(canvas)
      .getPropertyValue('--' + name)
      .trim()
  ctx.font = color('type-meta') + ' ' + color('mono')
  ctx.fillStyle = color('muted')
  const labels =
    range === '24h'
      ? ['00:00', '04:00', '08:00', '12:00', '16:00', '20:00']
      : ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
  for (let i = 0; i < 5; i++) {
    const y = top + (i * plot) / 4
    ctx.strokeStyle = color('border')
    ctx.beginPath()
    ctx.moveTo(left, y)
    ctx.lineTo(right, y)
    ctx.stroke()
    ctx.fillText((800 - i * 200).toString(), 17, y + 4)
  }
  labels.forEach((label, i) => {
    if (w < 380 && i % 2) return
    const x = left + ((right - left) * i) / (labels.length - 1)
    ctx.fillText(label, Math.min(x - 8, right - 24), bottom + 20)
  })
  const values =
    range === '24h'
      ? [
          360, 375, 340, 420, 405, 482, 450, 530, 500, 591, 556, 622, 598, 684,
          648, 710, 659, 732, 697, 759, 724, 773, 712, 748,
        ]
      : [
          420, 460, 438, 510, 497, 528, 560, 531, 589, 565, 630, 600, 650, 631,
          694, 668, 721, 691, 742, 711, 769, 745, 762, 779,
        ]
  const coords = (series) =>
    series.map((v, i) => [
      left + ((right - left) * i) / (series.length - 1),
      bottom - (v / 800) * plot,
    ])
  function trace(points) {
    ctx.beginPath()
    points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)))
  }
  const primary = coords(values),
    fill = ctx.createLinearGradient(0, top, 0, bottom)
  // Smoothstep keeps the fill tangent to the canvas at each end.
  const accent = color('accent')
  for (let step = 0; step <= 16; step++) {
    const t = step / 16
    const opacity = Math.round(70 * (1 - t * t * (3 - 2 * t)))
    fill.addColorStop(t, accent + opacity.toString(16).padStart(2, '0'))
  }
  trace(primary)
  ctx.lineTo(right, bottom)
  ctx.lineTo(left, bottom)
  ctx.closePath()
  ctx.fillStyle = fill
  ctx.fill()
  trace(primary)
  ctx.strokeStyle = color('accent')
  ctx.lineWidth = 2.4
  ctx.lineJoin = 'round'
  ctx.stroke()
  trace(
    coords([
      24, 28, 23, 31, 30, 23, 39, 31, 30, 45, 32, 51, 72, 31, 27, 39, 29, 34,
      33, 51, 30, 39, 25, 27,
    ]),
  )
  ctx.strokeStyle = color('warning')
  ctx.lineWidth = 1.7
  ctx.stroke()
}
function render() {
  const [route, id] = location.hash.slice(1).split('/')
  let page = Object.hasOwn(titles, route) ? route : 'overview'
  if (page === 'detail') {
    const current = events.find((e) => e.id === id)
    if (!current) {
      page = 'events'
    } else if (current !== detail) {
      detail = current
      const match = detail.routes.findIndex(([, state]) => state !== 'ok')
      selected = Math.max(0, match)
    }
  }
  $('crumb').textContent = titles[page]
  $('nav-count').textContent = events.filter(failed).length
  document
    .querySelectorAll('nav button')
    .forEach((b) =>
      b.dataset.page === (page === 'detail' ? 'events' : page)
        ? b.setAttribute('aria-current', 'page')
        : b.removeAttribute('aria-current'),
    )
  if (page === 'overview') {
    $('main').innerHTML = overview()
    $('simulate').onclick = simulate
    stylePicker($('range'))
    $('range').onchange = (e) => {
      range = e.target.value
      render()
      document
        .querySelector('.picker-trigger, #range:not([hidden])')
        .focus({ preventScroll: true })
    }
    drawChart()
  }
  if (page === 'events') {
    $('main').innerHTML = explore()
    $('search').value = query
    $('filter').value = filter
    stylePicker($('filter'))
    $('search').oninput = (e) => {
      query = e.target.value
      refreshResults()
    }
    $('filter').onchange = (e) => {
      filter = e.target.value
      refreshResults()
    }
    refreshResults()
  }
  if (page === 'incidents')
    $('main').innerHTML =
      head(
        'Incidents',
        'Review unresolved delivery failures and ambiguous outcomes.',
      ) +
      '<section class="panel"><div class="panel-head"><h2>Open incidents</h2></div>' +
      incidents() +
      '</section>'
  if (page === 'destinations')
    $('main').innerHTML =
      head('Destinations', 'Receivers connected to the Checkout project.') +
      '<section class="panel"><div class="panel-head"><h2>Configured receivers</h2></div><div class="table-wrap destinations-table"><table><thead><tr><th>Destination</th><th>Policy</th><th>Health</th></tr></thead><tbody><tr><td>Orders API</td><td>Receiver deduplicates</td><td>' +
      pill('Healthy', 'ok') +
      '</td></tr><tr><td>Team chat</td><td>Hold on unknown outcome</td><td>' +
      pill('Healthy', 'ok') +
      '</td></tr><tr><td>CRM sync</td><td>Hold on unknown outcome</td><td>' +
      pill(
        events.some(failed) ? 'Needs attention' : 'Healthy',
        events.some(failed) ? 'unknown' : 'ok',
      ) +
      '</td></tr></tbody></table></div></section>'
  if (page === 'detail') {
    $('main').innerHTML = detailPage()
    if ($('preview')) $('preview').onclick = preview
  }
}
document.addEventListener('click', (e) => {
  const button = e.target.closest(
    'button[data-page],button[data-event],button[data-route]',
  )
  if (!button) return
  if (button.dataset.page) {
    if ($('drawer').open) $('drawer').close()
    location.hash = button.dataset.page
    return
  }
  if (button.dataset.event) {
    openEvent(events.find((item) => item.id === button.dataset.event))
    return
  }
  selected = Number(button.dataset.route)
  render()
  document.querySelector('[data-route="' + selected + '"]').focus()
})
addEventListener('hashchange', () => {
  if ($('replay').open) $('replay').close()
  render()
  scrollTo(0, 0)
  $('main').querySelector('h1').focus({ preventScroll: true })
})
addEventListener('resize', drawChart)
$('replay').addEventListener('close', () => {
  if ($('preview')) $('preview').focus()
})

$('reset-demo').onclick = () => {
  events = structuredClone(initialEvents)
  audit.clear()
  detail = undefined
  selected = 0
  query = ''
  filter = ''
  range = '24h'
  $('pilot-form').reset()
  $('dialog-body').replaceChildren()
  history.replaceState(null, '', '#overview')
  render()
  scrollTo(0, 0)
  $('main').querySelector('h1').focus({ preventScroll: true })
  notify('Demo reset. Both original incidents are ready to review.')
}

$('open-pilot').onclick = () => $('pilot').showModal()
$('cancel-pilot').onclick = () => $('pilot').close()
$('pilot-form').onsubmit = (event) => {
  event.preventDefault()
  const fields = new FormData(event.currentTarget)
  const url = new URL('https://github.com/Rudranilkesh/PULSEBRIDGE/issues/new')
  url.searchParams.set(
    'title',
    'Pilot request from ' + fields.get('team').trim(),
  )
  url.searchParams.set(
    'body',
    [
      'Team: ' + fields.get('team').trim(),
      'Source: ' + fields.get('source').trim(),
      'Proposed test: ' + fields.get('integration').trim(),
      'Please reply here to arrange the next step.',
    ].join('\n'),
  )
  window.open(url.toString(), '_blank', 'noopener,noreferrer')
}
render()

const rail = document.querySelector('.rail')
if (
  location.pathname === '/demo/index.html' ||
  location.pathname === '/demo/'
) {
  rail.querySelector('.logo').href = '/'
} else {
  rail.querySelector('.logo').onclick = () => $('drawer').close()
}
const mobile = matchMedia('(max-width:900px)')
function placeRail() {
  if (mobile.matches) $('drawer').append(rail)
  else {
    $('drawer').close()
    document.body.prepend(rail)
  }
  drawChart()
}
$('menu').onclick = () => $('drawer').showModal()
$('close-menu').onclick = () => $('drawer').close()
$('collapse').onclick = () => {
  $('collapse').setAttribute(
    'aria-pressed',
    String(document.body.classList.toggle('compact')),
  )
  drawChart()
}
placeRail()
mobile.addEventListener('change', placeRail)
addEventListener('themechange', drawChart)
document.fonts.ready.then(drawChart)
