const opened = new Map<string, Promise<string>>()

function inMemory(path: string) {
  let url = opened.get(path)
  if (!url) {
    url = fetch(path).then(async (response) => {
      if (!response.ok) throw new Error(`${path}: ${response.status}`)
      return URL.createObjectURL(await response.blob())
    })
    url.catch(() => opened.delete(path)) // so the next click tries again
    opened.set(path, url)
  }
  return url
}

/**
 * Open the demo's papers and save its figures from memory.
 *
 * The static host sends these files from another domain, inside a sandbox where the browser's
 * PDF viewer shows a blank page and a download link only opens the picture.
 */
export function openFilesFromMemory(folder: string) {
  document.addEventListener('click', (event) => {
    const link = (event.target as Element).closest?.('a')
    const [path, page] = link?.getAttribute('href')?.split('#') ?? []
    if (!link || !path?.startsWith(`${folder}/`)) return
    event.preventDefault()
    if (link.download) {
      void inMemory(path).then((url) => {
        Object.assign(document.createElement('a'), { href: url, download: link.download }).click()
      })
      return
    }
    // The tab has to open during the click itself, or the browser blocks it as a pop-up.
    const tab = window.open('', '_blank')
    if (!tab) return
    tab.document.title = 'Opening the paper'
    tab.document.body.textContent = 'Opening the paper…'
    inMemory(path)
      .then((url) => tab.location.replace(page ? `${url}#${page}` : url))
      .catch(() => { tab.document.body.textContent = 'This paper could not be loaded. Close this tab and try again.' })
  })
}
