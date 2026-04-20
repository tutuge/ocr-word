内嵌 Python（Windows）用于打包后的安装包，终端用户无需单独安装 Python。

推荐方式（自动下载 + 安装依赖）：
  在项目根目录执行：
    npm run prepare:python

打包前会自动执行上述步骤（见根目录 package.json 中 electron:pack）。

手动方式（可选）：
  1. 从 https://www.python.org/downloads/windows/ 下载 “Windows embeddable package (64-bit)”（建议 3.11.x），解压到本目录，使 python.exe 位于 resources/python/python.exe
  2. 编辑本目录下的 python3xx._pth，取消注释 “import site”
  3. 下载 https://bootstrap.pypa.io/get-pip.py 并运行：python.exe get-pip.py
  4. 在项目根目录执行：resources\python\python.exe -m pip install -r backend\requirements.txt

说明：python.exe、DLL、Lib 等由 .gitignore 忽略，不纳入版本库；在发布机构建机上生成即可。
