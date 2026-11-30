@echo off
setlocal
rem Explicit experimental local demo; reuses the portable stable launcher.
rem Set SMOL_VLM_MODEL_PATH to an already installed model; nothing is downloaded.
set "VLM_PROVIDER=local_smol"
set "SMOL_VLM_MAX_NEW_TOKENS=32"
set "SMOL_VLM_FOUR_THREAD_SCOPE_ENABLED=true"
set "SMOL_VLM_SELECTIVE_SCENES_ENABLED=true"
set "PRIVATE_IMAGE_STORAGE_ENABLED=true"
set "SMOL_VLM_HISTORICAL_SCENES_ENABLED=true"
call "%~dp0start-viewsense-postgres.cmd"
exit /b %ERRORLEVEL%
