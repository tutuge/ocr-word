const { app, BrowserWindow, ipcMain, dialog } = require('electron')
const path = require('path')
const { spawn } = require('child_process')
const fs = require('fs')
const net = require('net')

let mainWindow = null
let backendProcess = null
let apiBase = ''

/**
 * 开发：项目根目录（含 backend/）。
 * 打包：asar 解包目录，供 Python 导入 backend（需在 package.json 配置 asarUnpack）。
 */
function getProjectRoot() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'app.asar.unpacked')
  }
  return path.join(__dirname, '..')
}

/**
 * 内嵌 Python：extraResources 放到 resources/python；开发时在项目 resources/python。
 */
function getPythonExecutable() {
  const isWin = process.platform === 'win32'
  let embedded
  if (app.isPackaged) {
    embedded = isWin
      ? path.join(process.resourcesPath, 'python', 'python.exe')
      : path.join(process.resourcesPath, 'python', 'bin', 'python3')
  } else {
    const root = path.join(__dirname, '..')
    embedded = isWin
      ? path.join(root, 'resources', 'python', 'python.exe')
      : path.join(root, 'resources', 'python', 'bin', 'python3')
  }
  if (process.env.OCR_WORD_PYTHON && fs.existsSync(process.env.OCR_WORD_PYTHON)) {
    return process.env.OCR_WORD_PYTHON
  }
  if (fs.existsSync(embedded)) {
    return embedded
  }
  return isWin ? 'python' : 'python3'
}

/** 是否走 Vite 开发服务器（需另开 npm run dev 或 npm run dev:frontend） */
function useViteDevServer() {
  if (app.isPackaged) return false
  // 本地模拟打包：先 npm run build:frontend，再 OCR_WORD_STATIC=1 electron .
  if (process.env.OCR_WORD_STATIC === '1') return false
  return true
}

function getIndexHtmlPath() {
  return path.join(__dirname, '..', 'frontend', 'dist', 'index.html')
}

function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer()
    srv.listen(0, '127.0.0.1', () => {
      const port = srv.address().port
      srv.close(() => resolve(port))
    })
    srv.on('error', reject)
  })
}

function startBackend(port) {
  // 使用绝对路径，避免 embeddable Python 在 ._pth 隔离模式下忽略 PYTHONPATH 导致找不到 backend
  const root = path.resolve(getProjectRoot())
  const pythonExe = getPythonExecutable()
  const mainPy = path.join(root, 'backend', 'main.py')

  const args = [mainPy, '--host', '127.0.0.1', '--port', String(port)]
  const env = {
    ...process.env,
    PYTHONPATH: root,
    OCR_WORD_PORT: String(port),
    OCR_WORD_HOST: '127.0.0.1',
    PYTHONUNBUFFERED: '1',
    // Paddle 在 Windows 上默认 MKLDNN 可能触发 OneDnnContext / fused_conv2d 错误
    FLAGS_use_mkldnn: process.env.FLAGS_use_mkldnn || '0',
  }

  backendProcess = spawn(pythonExe, args, {
    cwd: root,
    env,
    stdio: ['ignore', 'pipe', 'pipe'],
  })

  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(new Error('backend start timeout')), 120000)
    let acc = ''
    backendProcess.stdout.on('data', (buf) => {
      acc += buf.toString()
      const lines = acc.split(/\r?\n/)
      acc = lines.pop() || ''
      for (const line of lines) {
        const m = line.match(/API_BASE=(\S+)/)
        if (m) {
          apiBase = m[1].trim()
          clearTimeout(timeout)
          resolve(apiBase)
        }
      }
    })
    backendProcess.stderr.on('data', (d) => console.error('[backend]', d.toString()))
    backendProcess.on('error', (e) => {
      clearTimeout(timeout)
      reject(e)
    })
    backendProcess.on('exit', (code) => {
      if (code !== 0 && code !== null) console.error('backend exited', code)
    })
  })
}

async function createWindow() {
  const devUrl = process.env.VITE_DEV_SERVER_URL || 'http://localhost:5173'
  const viteDev = useViteDevServer()

  if (viteDev) {
    apiBase = process.env.OCR_WORD_API || ''
    if (!apiBase) {
      const port = await findFreePort()
      try {
        await startBackend(port)
      } catch (e) {
        console.error('Failed to start backend:', e)
        apiBase = 'http://127.0.0.1:8765'
      }
    }
  } else {
    const port = await findFreePort()
    await startBackend(port)
  }

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 800,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  if (viteDev) {
    await mainWindow.loadURL(devUrl)
    mainWindow.webContents.openDevTools({ mode: 'detach' })
  } else {
    const indexHtml = getIndexHtmlPath()
    if (!fs.existsSync(indexHtml)) {
      console.error('Missing frontend build. Run: npm run build:frontend')
      await mainWindow.loadURL('data:text/html,<h1>请先执行 npm run build:frontend 再启动</h1>')
      return
    }
    await mainWindow.loadFile(indexHtml)
  }
}

app.whenReady().then(createWindow)

app.on('window-all-closed', () => {
  if (backendProcess) {
    backendProcess.kill()
    backendProcess = null
  }
  if (process.platform !== 'darwin') app.quit()
})

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) createWindow()
})

ipcMain.handle('get-api-base', () => apiBase)

ipcMain.handle('save-file-dialog', async (_e, defaultPath) => {
  const r = await dialog.showSaveDialog(mainWindow, {
    defaultPath: defaultPath || 'output.docx',
    filters: [{ name: 'Word', extensions: ['docx'] }],
  })
  return r.canceled ? null : r.filePath
})

ipcMain.handle('write-file', async (_e, filePath, arrayBuffer) => {
  const buf = Buffer.from(arrayBuffer)
  await fs.promises.writeFile(filePath, buf)
  return true
})
