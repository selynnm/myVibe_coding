@echo off
setlocal
chcp 65001 >nul
set "blog_python=%~dp0.venv\Scripts\python.exe"
if not exist "%blog_python%" goto environment_error
"%blog_python%" -I -B -c "pass" >nul 2>&1
if errorlevel 1 goto environment_error
"%blog_python%" -X utf8 -B "%~dp0blog_to_naver.py" --choose-style %*
set "blog_exit_code=%errorlevel%"
goto finish

:environment_error
echo 오류: 블로그 전용 Python이 없거나 실행할 수 없습니다. 1>&2
echo 확인 경로: "%blog_python%" 1>&2
echo 이 배치 파일이 있는 폴더에서 다음 명령으로 환경을 구축하세요. 1>&2
echo uv sync --project . --locked --extra ai --no-python-downloads 1>&2
echo 자세한 최초 구축 및 재구축 방법은 기획서.md를 확인하세요. 1>&2
set "blog_exit_code=1"

:finish
echo.
echo 창을 닫으려면 아무 키나 누르세요.
pause >nul
exit /b %blog_exit_code%
