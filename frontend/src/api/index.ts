let apiBase = ''

export async function initApiBase(): Promise<void> {
  if (typeof window !== 'undefined' && window.electronAPI?.getApiBase) {
    for (let i = 0; i < 50; i++) {
      try {
        apiBase = await window.electronAPI.getApiBase()
        if (apiBase) return
      } catch {
        /* retry */
      }
      await new Promise((r) => setTimeout(r, 100))
    }
  }
  apiBase = import.meta.env.VITE_API_BASE || 'http://127.0.0.1:8765'
}

export function getApiBase(): string {
  return apiBase
}

export async function recognize(file: File): Promise<unknown> {
  const form = new FormData()
  form.append('image', file)

  const resp = await fetch(`${apiBase}/api/recognize`, {
    method: 'POST',
    body: form,
  })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.json()
}

export async function exportDocx(graph: unknown): Promise<Blob> {
  const resp = await fetch(`${apiBase}/api/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ graph }),
  })
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`)
  return resp.blob()
}

export async function exportDocxWithDialog(graph: unknown): Promise<void> {
  const blob = await exportDocx(graph)
  const buf = await blob.arrayBuffer()

  if (typeof window !== 'undefined' && window.electronAPI?.saveFileDialog && window.electronAPI?.writeFile) {
    const p = await window.electronAPI.saveFileDialog('output.docx')
    if (p) {
      await window.electronAPI.writeFile(p, buf)
      return
    }
  }

  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = 'output.docx'
  a.click()
  URL.revokeObjectURL(url)
}
