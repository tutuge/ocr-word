# PP-OCRv4 ONNX 模型下载脚本
# 需要先安装 paddle2onnx: pip install paddle2onnx
# 或者直接从 GitHub 社区找已转换好的 ONNX 模型

$modelsDir = $PSScriptRoot

Write-Host "=== 下载 PP-OCRv4 检测模型 ===" -ForegroundColor Green
$detUrl = "https://paddleocr.bj.bcebos.com/PP-OCRv4/chinese/ch_PP-OCRv4_det_infer.tar"
$detTar = Join-Path $modelsDir "ch_PP-OCRv4_det_infer.tar"
if (-not (Test-Path (Join-Path $modelsDir "ch_PP-OCRv4_det_infer.onnx"))) {
    Invoke-WebRequest -Uri $detUrl -OutFile $detTar
    Write-Host "检测模型 tar 已下载，请解压后使用 paddle2onnx 转换："
    Write-Host "  paddle2onnx --model_dir ch_PP-OCRv4_det_infer --model_filename inference.pdmodel --params_filename inference.pdiparams --save_file ch_PP-OCRv4_det_infer.onnx --opset_version 11"
} else {
    Write-Host "检测模型已存在，跳过"
}

Write-Host ""
Write-Host "=== 下载 PP-OCRv4 识别模型 ===" -ForegroundColor Green
$recUrl = "https://paddleocr.bj.bcebos.com/PP-OCRv4/chinese/ch_PP-OCRv4_rec_infer.tar"
$recTar = Join-Path $modelsDir "ch_PP-OCRv4_rec_infer.tar"
if (-not (Test-Path (Join-Path $modelsDir "ch_PP-OCRv4_rec_infer.onnx"))) {
    Invoke-WebRequest -Uri $recUrl -OutFile $recTar
    Write-Host "识别模型 tar 已下载，请解压后使用 paddle2onnx 转换："
    Write-Host "  paddle2onnx --model_dir ch_PP-OCRv4_rec_infer --model_filename inference.pdmodel --params_filename inference.pdiparams --save_file ch_PP-OCRv4_rec_infer.onnx --opset_version 11"
} else {
    Write-Host "识别模型已存在，跳过"
}

Write-Host ""
Write-Host "=== 转换步骤 ===" -ForegroundColor Yellow
Write-Host "1. pip install paddle2onnx"
Write-Host "2. 解压下载的 .tar 文件"
Write-Host "3. 运行上面提示的 paddle2onnx 命令"
Write-Host "4. 将生成的 .onnx 文件放到 models/ 目录"
Write-Host ""
Write-Host "完成后 models/ 目录应包含："
Write-Host "  - ch_PP-OCRv4_det_infer.onnx"
Write-Host "  - ch_PP-OCRv4_rec_infer.onnx"
Write-Host "  - ppocr_keys_v1.txt (已存在)"
