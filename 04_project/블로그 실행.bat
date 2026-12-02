@echo off
setlocal
chcp 65001 >nul
python -X utf8 -B "%~dp0blog_to_naver.py" --choose-style %*
set "blog_exit_code=%errorlevel%"
echo.
echo 창을 닫으려면 아무 키나 누르세요.
pause >nul
exit /b %blog_exit_code%
