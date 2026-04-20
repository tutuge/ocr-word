/**
 * 在 Windows 上调用 prepare_embedded_python.ps1，下载并配置 resources/python。
 * 非 Windows 直接退出 0（开发时使用系统 Python；若需内嵌环境请在 Windows 上执行打包）。
 */
const { spawnSync } = require('child_process')
const path = require('path')

const root = path.join(__dirname, '..')

if (process.platform !== 'win32') {
  console.log('[prepare:python] 当前非 Windows，跳过内嵌 Python（打包 Windows 安装包请在 Windows 上执行 npm run prepare:python）。')
  process.exit(0)
}

const ps1 = path.join(__dirname, 'prepare_embedded_python.ps1')
const r = spawnSync(
  'powershell',
  ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ps1],
  { stdio: 'inherit', cwd: root, shell: false }
)
process.exit(r.status === null ? 1 : r.status)
