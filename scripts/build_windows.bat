@echo off
setlocal
python -m pip install --upgrade pyinstaller pywebview pystray pillow httpx fastapi uvicorn
python -m pip install -r requirements-fishwatch.txt
python -m PyInstaller fishwatch.spec --clean
if exist release rmdir /s /q release
mkdir release
powershell -NoProfile -Command "Compress-Archive -Path dist\FishWatch-win-x64 -DestinationPath release\FishWatch-win-x64.zip -Force"
for /f "delims=" %%H in ('certutil -hashfile release\FishWatch-win-x64.zip SHA256 ^| findstr /v "CertUtil"') do echo %%H
echo BUILD_COMPLETE
