/// <reference types="vite/client" />

interface ElectronAPI {
  getApiBase: () => Promise<string>
  saveFileDialog: (defaultPath?: string) => Promise<string | null>
  writeFile: (filePath: string, buffer: ArrayBuffer) => Promise<boolean>
}

declare global {
  interface Window {
    electronAPI?: ElectronAPI
  }
}

export {}
