const root = document.documentElement
function preference(key, value) {
  try {
    if (value) localStorage.setItem('pulsebridge.' + key, value)
    return localStorage.getItem('pulsebridge.' + key)
  } catch {
    return value
  }
}
root.dataset.mode = preference('mode') || 'dark'
root.dataset.accent = preference('accent') || 'teal'
// Keep the select as the data source and use a top-layer list for consistent rendering.
let nextPicker = 0
function stylePicker(select, palette = false) {
  if (!HTMLElement.prototype.showPopover || select.hidden) return
  const label = select.getAttribute('aria-label')
  const trigger = document.createElement('button')
  trigger.type = 'button'
  trigger.className = palette ? 'palette-trigger' : 'picker-trigger'
  trigger.setAttribute('role', 'combobox')
  trigger.setAttribute('aria-label', label)
  trigger.setAttribute('aria-expanded', 'false')
  const list = document.createElement('div')
  list.id = 'choices-' + ++nextPicker
  list.popover = 'auto'
  list.className = 'picker-list'
  list.setAttribute('role', 'listbox')
  list.setAttribute('aria-label', label)
  trigger.setAttribute('aria-controls', list.id)
  const heading = document.createElement('div')
  heading.className = 'picker-heading'
  heading.setAttribute('aria-hidden', 'true')
  heading.textContent = label
  list.append(heading)
  const items = Array.from(select.options, (option, index) => {
    const item = document.createElement('div')
    item.id = list.id + '-' + index
    item.setAttribute('role', 'option')
    if (palette) {
      const dot = document.createElement('span')
      dot.className = 'swatch'
      dot.dataset.accent = option.value
      item.append(dot)
    }
    item.append(option.label)
    item.onclick = () => choose(index)
    list.append(item)
    return item
  })
  select.hidden = true
  select.after(trigger, list)
  let active = 0
  const opened = () => list.matches(':popover-open')
  function sync() {
    const text = select.selectedOptions[0].label
    trigger.textContent = palette ? '' : text
    if (palette) trigger.setAttribute('aria-label', label + ', ' + text)
    items.forEach((item, i) =>
      item.setAttribute('aria-selected', String(i === select.selectedIndex)),
    )
  }
  function highlight(index) {
    active = index
    items.forEach((item, i) => item.toggleAttribute('data-active', i === index))
    trigger.setAttribute('aria-activedescendant', items[index].id)
    items[index].scrollIntoView({ block: 'nearest' })
  }
  function choose(index) {
    list.hidePopover()
    trigger.focus({ preventScroll: true })
    if (index === select.selectedIndex) return
    select.selectedIndex = index
    sync()
    select.dispatchEvent(new Event('change', { bubbles: true }))
  }
  function position() {
    const rect = trigger.getBoundingClientRect()
    const below = innerHeight - rect.bottom - 20,
      above = rect.top - 20
    const up = below < list.scrollHeight + 2 && above > below
    list.style.maxHeight = Math.max(60, up ? above : below) + 'px'
    list.style.left =
      Math.max(
        12,
        Math.min(
          innerWidth - list.offsetWidth - 12,
          rect.right - list.offsetWidth,
        ),
      ) + 'px'
    list.style.top =
      (up ? rect.top - list.offsetHeight - 8 : rect.bottom + 8) + 'px'
  }
  function open() {
    list.showPopover()
    position()
    trigger.setAttribute('aria-expanded', 'true')
    highlight(select.selectedIndex)
  }
  list.onbeforetoggle = (e) => {
    if (e.newState === 'open') {
      window.addEventListener('resize', position)
      document.addEventListener('scroll', position, true)
    } else {
      window.removeEventListener('resize', position)
      document.removeEventListener('scroll', position, true)
      trigger.setAttribute('aria-expanded', 'false')
      trigger.removeAttribute('aria-activedescendant')
    }
  }
  trigger.popoverTargetElement = list
  trigger.onclick = (e) => {
    e.preventDefault()
    if (opened()) list.hidePopover()
    else open()
  }
  trigger.onkeydown = (e) => {
    const key = e.key
    if (key === 'Tab' || key === 'Escape') {
      if (opened()) list.hidePopover()
      return
    }
    if (e.ctrlKey || e.metaKey) return
    const letter = key.length === 1 && /[a-z]/i.test(key)
    if (
      !letter &&
      !['ArrowDown', 'ArrowUp', 'Home', 'End', 'Enter', ' '].includes(key)
    )
      return
    e.preventDefault()
    const wasOpen = opened()
    if (!wasOpen) open()
    if (key === 'Enter' || key === ' ') {
      if (wasOpen) choose(active)
      return
    }
    if (letter) {
      const match = items.findIndex((item) =>
        item.textContent.toLowerCase().startsWith(key.toLowerCase()),
      )
      if (match >= 0) highlight(match)
    } else if (key === 'Home' || key === 'End')
      highlight(key === 'Home' ? 0 : items.length - 1)
    else
      highlight(
        (active + (key === 'ArrowDown' ? 1 : -1) + items.length) % items.length,
      )
  }
  select.addEventListener('change', sync)
  sync()
}

class AppearanceControls extends HTMLElement {
  connectedCallback() {
    this.className = 'appearance'
    this.innerHTML =
      '<button type="button" aria-label="Light mode" title="Toggle light mode"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><g class="sun"><circle cx="12" cy="12" r="4"/><path d="M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/></g><path class="moon" d="M21 14A9.2 9.2 0 0 1 10 3a9.2 9.2 0 1 0 11 11Z"/></svg></button><select title="Accent colour" aria-label="Accent colour">' +
      ['Teal', 'Iris', 'Coral', 'Sky', 'Amber']
        .map(
          (name) =>
            '<option value="' + name.toLowerCase() + '">' + name + '</option>',
        )
        .join('') +
      '</select>'
    const button = this.querySelector('button'),
      select = this.querySelector('select')
    const sync = () => {
      button.setAttribute('aria-pressed', String(root.dataset.mode === 'light'))
      select.value = root.dataset.accent
      dispatchEvent(new Event('themechange'))
    }
    button.onclick = () => {
      root.dataset.mode = preference(
        'mode',
        root.dataset.mode === 'light' ? 'dark' : 'light',
      )
      sync()
    }
    select.onchange = () => {
      root.dataset.accent = preference('accent', select.value)
      sync()
    }
    sync()
    stylePicker(select, true)
  }
}
if (!customElements.get('pb-appearance'))
  customElements.define('pb-appearance', AppearanceControls)
