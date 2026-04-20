# ocr-word（FastAPI + Electron + Vue3）

将组织架构类图片中的文本框、连接线、箭头与文字识别为结构化数据，并导出为 Word（OOXML 绘图）。

## 技术栈

- **后端**：Python **3.9–3.13**（推荐 **3.11** 与内嵌环境一致）、FastAPI、Uvicorn、`opencv-python-headless`、中文 OCR **仅 PaddlePaddle + PaddleOCR 2.x**（见 `requirements.txt`）。
- **桌面**：Electron（主进程拉起 FastAPI 子进程）
- **前端**：Vue3 + Vite + Naive UI（[frontend/](frontend/)）

说明：**Python 3.14+** 暂无官方 `paddlepaddle` 轮子，请用 **3.11–3.13** 或项目内 `resources/python` 内嵌解释器运行后端。

## 开发

### 1. Python 依赖

```powershell
cd D:\code\study\golang\ocr-word
set PYTHONPATH=%CD%
pip install -r backend/requirements.txt
```

`requirements.txt` 仅包含 Paddle 系依赖。若仅需框线检测、可手动删减 OCR 相关包。

### 2. 一键启动前后端（推荐）

在项目根目录执行（同时起 FastAPI + Vite，`PYTHONPATH` 已由脚本设置）：

```powershell
cd D:\code\study\golang\ocr-word
npm install
npm run dev
```

浏览器打开终端里提示的地址（一般为 **http://localhost:5173**）。`/api` 会代理到本机 **8765** 端口的后端。

### 3. 分别启动（可选）

后端：

```powershell
set PYTHONPATH=%CD%
python -m backend.main --host 127.0.0.1 --port 8765
```

前端：

```powershell
cd frontend
npm run dev
```

### 4. Electron：一键启动（推荐，不另开 Vite）

**只开一个终端**，在项目根目录任选其一：

```powershell
cd D:\code\study\golang\ocr-word
npm start
```

等价于 `npm run electron:start`（先 `build` 前端，再开 Electron，主进程自动拉起 Python 后端；若存在 **`resources/python/python.exe`** 会优先使用）。

- **Windows 双击**：根目录 [start-electron.bat](start-electron.bat)（需已在本目录执行过 `npm install`）。
- **已构建过前端、只想再开窗口**：`npm run electron:open`（不重新 `build`）。

适合：日常当桌面应用用、或验证接近安装包的行为。

### 5. Electron + Vite 热更新（开发调 UI）

终端 A：`npm run dev`（前后端 + 浏览器）

终端 B：需要桌面壳子时：

```powershell
npm run dev:electron
```

此时 Electron 打开 **http://localhost:5173**，并自动再起一个后端进程（与终端 A 的后端可能端口不同，一般只保留一种方式即可）。

### Paddle 在 Windows 上报 `OneDnnContext` / `fused_conv2d`

根因是 **CPU 推理仍走 Intel OneDNN**，仅设 `FLAGS_use_mkldnn=0` 往往不够。项目在 **`backend/ocr/engine.py`** 里对 `paddle.inference.create_predictor` 打了补丁，在创建预测器前对 `Config` 调用 **`disable_onednn()` / `disable_mkldnn()`**，并 **`PaddleOCR(..., enable_mkldnn=False)`**。

若仍异常，可尝试将 `paddlepaddle` 固定为 **3.2.2** 后再试；内嵌环境示例：

```powershell
.\resources\python\python.exe -m pip install "paddlepaddle==3.2.2" -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
```

### 导出 Word 时提示文件被占用（EBUSY）

请先**关闭**已打开的 `output.docx`（或另存为新文件名），再导出。

## API

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/api/ping` | 健康检查 |
| POST | `/api/recognize` | `multipart/form-data` 字段 `image` |
| POST | `/api/export` | JSON `{ "graph": { ... } }`，返回 docx |

## 打包安装包（electron-builder）

在 **Windows** 上（推荐）于项目根目录执行：

```powershell
npm run electron:pack
```

会依次：**准备内嵌 Python**（见下）→ `build:frontend` → **electron-builder** 生成 NSIS 安装包（输出在 `dist-electron/`）。`backend` 已配置 **asarUnpack**，便于 Python 从解包目录导入包名 `backend`。

### 内嵌 Python（默认流程，终端用户无需安装 Python）

1. `electron:pack` 会先执行 `npm run prepare:python`，自动从 [python.org](https://www.python.org/downloads/windows/) 下载 **Windows embeddable** 到 `resources/python/`，启用 `site`、安装 **pip**，再执行 `pip install -r backend/requirements.txt`（含 FastAPI、OpenCV、PaddleOCR 等，体积较大）。
2. 安装包会把 `resources/python` 作为 **extraResources** 一并带上；运行时 Electron 主进程优先使用 `resources/python/python.exe`（见 [electron/main.js](electron/main.js)），**对方电脑无需安装 Python**。
3. 若仅更新依赖而未删 `resources/python`，可再次执行 `npm run prepare:python`，脚本会检测到已有 `python.exe` 并只同步 `pip install -r`。
4. `resources/python` 下的二进制由 `.gitignore` 忽略，**不提交到 Git**；发布者在打包机上执行一次上述命令即可。

在非 Windows 上开发时，`prepare:python` 会跳过（仍可用本机 Python 跑 `npm run dev`）。若要打 **Windows 安装包**，请在 Windows 环境执行 `prepare:python` 与 `electron:pack`。

**手动 / 离线**：若无法访问外网，可自行将 embeddable 解压到 `resources/python/` 并按 [resources/python/README.txt](resources/python/README.txt) 说明启用 `import site` 与 pip，再执行 `npm run prepare:python`（仅同步依赖）或手动 `pip install -r backend/requirements.txt`。

**环境变量**：若需临时指定解释器，可设置 `OCR_WORD_PYTHON` 为可执行的 `python.exe` 路径（见 `electron/main.js`）。

## 目录结构

```
ocr-word/
├── backend/           # FastAPI、OpenCV 管线、OCR、docx 生成
├── electron/          # main / preload
├── frontend/          # Vue3
├── scripts/           # 打包辅助脚本
├── resources/python/  # 内嵌 Python（可选，不提交二进制）
└── package.json
```

## 许可证

见各依赖库声明；PaddleOCR / OpenCV 等请遵循其许可证。
