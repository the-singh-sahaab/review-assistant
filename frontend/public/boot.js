// Boot watchdog: surface startup failures instead of a silent blank page.
// Runs before the app bundle; React removes [data-boot] when it mounts.
(function () {
  var banner = null
  function show(text) {
    if (!document.body) return
    if (!banner) {
      banner = document.createElement('div')
      banner.style.cssText = 'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);width:min(540px,90vw);background:#18181b;border:1px solid #f59e0b;color:#fde68a;padding:12px 16px;border-radius:12px;font:14px system-ui,sans-serif;z-index:9999'
      document.body.appendChild(banner)
    }
    banner.textContent = text
  }
  // Capture phase catches resource load failures (blocked/404 scripts).
  window.addEventListener('error', function (e) {
    var target = e.target
    if (target && target.src) {
      show('A file LitFlow needs could not be loaded (' + target.src.split('/').pop() + '). Please reload the page.')
    } else if (e.message) {
      show('LitFlow hit a snag while starting: ' + e.message + ' — please reload the page.')
    }
  }, true)
  window.addEventListener('unhandledrejection', function (e) {
    show('LitFlow could not reach the server: ' + ((e.reason && e.reason.message) || 'network error') + ' — please reload the page.')
  })
  setTimeout(function () {
    if (document.querySelector('[data-boot]')) {
      show('Still loading… the free server may be waking up (this can take about a minute). If this message stays, try reloading.')
    }
  }, 20000)
  var root = document.getElementById('root')
  if (root) {
    new MutationObserver(function () {
      if (!document.querySelector('[data-boot]') && banner) banner.remove()
    }).observe(root, { childList: true })
  }
})()
