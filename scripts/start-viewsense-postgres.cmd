@echo off
setlocal
set "VIEWSENSE_DEMO_PATH_ERROR="
cd /d "%~dp0..\backend"
rem Local demo only: configure these in the calling shell; never commit private values.
if not defined VIEWSENSE_DEMO_LAN_IP goto :missing_ip
if not defined VIEWSENSE_DEMO_MODEL_ROOT goto :missing_models
if not defined VIEWSENSE_DEMO_DATA_ROOT set "VIEWSENSE_DEMO_DATA_ROOT=%VIEWSENSE_DEMO_MODEL_ROOT%"
if not defined VIEWSENSE_DEMO_PYTHON set "VIEWSENSE_DEMO_PYTHON=%~dp0..\backend\.venv\Scripts\python.exe"
if not exist "%VIEWSENSE_DEMO_PYTHON%" goto :missing_python
if not defined VISION_DETECTOR_MODEL_PATH set "VISION_DETECTOR_MODEL_PATH=%VIEWSENSE_DEMO_MODEL_ROOT%\yolo-world\yolo-world-s.onnx"
if not defined VISION_OCR_DET_MODEL_DIR set "VISION_OCR_DET_MODEL_DIR=%VIEWSENSE_DEMO_DATA_ROOT%\ocr\paddlex-cache\official_models\PP-OCRv5_mobile_det"
if not defined VISION_OCR_REC_MODEL_DIR set "VISION_OCR_REC_MODEL_DIR=%VIEWSENSE_DEMO_DATA_ROOT%\ocr\paddlex-cache\official_models\en_PP-OCRv5_mobile_rec"
if not defined VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR set "VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR=%VIEWSENSE_DEMO_DATA_ROOT%\ocr\paddlex-cache\official_models\PP-LCNet_x1_0_textline_ori"
if not defined EMBEDDING_MODEL_PATH set "EMBEDDING_MODEL_PATH=%VIEWSENSE_DEMO_MODEL_ROOT%\openclip\open_clip_pytorch_model.bin"
if not defined STT_MODEL_DIR set "STT_MODEL_DIR=%VIEWSENSE_DEMO_DATA_ROOT%\speech\faster-whisper-tiny"
if not defined VIEWSENSE_DEMO_BILINGUAL_OCR set "VIEWSENSE_DEMO_BILINGUAL_OCR=1"
if /I "%VIEWSENSE_DEMO_BILINGUAL_OCR%"=="1" if not defined VISION_OCR_SECONDARY_REC_MODEL_DIR set "VISION_OCR_SECONDARY_REC_MODEL_DIR=%VIEWSENSE_DEMO_DATA_ROOT%\ocr\paddlex-cache\official_models\arabic_PP-OCRv5_mobile_rec"
if /I "%VIEWSENSE_DEMO_BILINGUAL_OCR%"=="0" set "VISION_OCR_SECONDARY_REC_MODEL_DIR="
for %%V in (VISION_DETECTOR_MODEL_PATH VISION_OCR_DET_MODEL_DIR VISION_OCR_REC_MODEL_DIR VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR EMBEDDING_MODEL_PATH STT_MODEL_DIR) do call :check_path %%V
if defined VIEWSENSE_DEMO_PATH_ERROR exit /b 2
if defined VISION_OCR_SECONDARY_REC_MODEL_DIR call :check_path VISION_OCR_SECONDARY_REC_MODEL_DIR
if defined VIEWSENSE_DEMO_PATH_ERROR exit /b 2
set "APP_ENV=development"
set "SESSION_AUTH_MODE=enforced"
set "MEDIA_STREAMING_ENABLED=true"
set "LIVEKIT_ROOM_CONTROL=livekit"
set "LIVEKIT_URL=ws://%VIEWSENSE_DEMO_LAN_IP%:7880"
set "FRAME_INGESTION_ENABLED=true"
set "LIVEKIT_FRAME_SAMPLER_ENABLED=true"
set "FRAME_INGEST_WORKER_ENABLED=true"
set "FRAME_INGEST_QUEUE_MAX=1"
set "FRAME_MAX_CONCURRENT=1"
set "FRAME_MIN_INTERVAL_MS=1000"
set "FRAME_RATE_LIMIT_PER_MINUTE=60"
set "LIVEKIT_SAMPLE_INTERVAL_MS=1000"
set "LIVEKIT_SAMPLE_QUEUE_MAX=1"
set "LIVEKIT_OCR_INTERVAL_MS=5000"
set "VISION_DETECTOR=yolo_onnx"
set "VISION_DETECTOR_MIN_CONFIDENCE=0.35"
if not defined VISION_DETECTOR_CLASS_MIN_CONFIDENCE set "VISION_DETECTOR_CLASS_MIN_CONFIDENCE=door:0.2,closed door:0.2,open door:0.25"
set "VISION_DEVICE=cpu"
rem Phone logs: normal scenes have sharpness median 0.01-0.35, dark/blocked 0.0004-0.0015.
if not defined VISION_BLUR_MIN_SHARPNESS set "VISION_BLUR_MIN_SHARPNESS=0.01"
if not defined VISION_THREADS set "VISION_THREADS=4"
set "VISION_OCR=paddleocr"
set "VISION_OCR_LANGUAGE=en"
set "VISION_OCR_ENABLE_MKLDNN=false"
set "EMBEDDING_PROVIDER=openclip"
set "EMBEDDING_DEVICE=cpu"
set "OPENCLIP_MODEL_ARCH=ViT-B-32"
set "EMBEDDING_DIMENSIONS=512"
rem Cold local OpenCLIP initialization exceeded the default 10-second step deadline.
set "VISION_STEP_TIMEOUT_SECONDS=30"
if not defined VLM_PROVIDER set "VLM_PROVIDER=grounded"
if /I "%VLM_PROVIDER%"=="local_smol" call :check_path SMOL_VLM_MODEL_PATH
if defined VIEWSENSE_DEMO_PATH_ERROR exit /b 2
if not defined SMOL_VLM_HISTORICAL_SCENES_ENABLED set "SMOL_VLM_HISTORICAL_SCENES_ENABLED=false"
set "ARABIC_ANSWER_DRAFT_ENABLED=true"
set "PROACTIVE_ALERTS_ENABLED=true"
set "ALERT_PROXIMITY_ONLY=false"
if not defined ALERT_DOOR_MIN_AREA set "ALERT_DOOR_MIN_AREA=0.35"
rem Legacy height setting is parsed for compatibility but never triggers a door warning.
set "ALERT_DOOR_MIN_HEIGHT=0"
set "ALERT_DOOR_MIN_CONFIDENCE=0.2"
set "ALERT_WALL_MIN_AREA=0.40"
set "ALERT_WALL_MIN_CONFIDENCE=0.35"
set "ALERT_SIGN_MIN_CONFIDENCE=0.5"
set "ALERT_MIN_CONFIDENCE=0.6"
set "ALERT_POSSIBLE_MIN_CONFIDENCE=0.35"
set "ALERT_COOLDOWN_SECONDS=20"
set "ALERT_CLOSED_DOOR_MIN_PROBABILITY=1.0"
rem Warning policy: only camera blocked, wall and closed/unknown door are red warnings.
if not defined ALERT_WARNING_CLASSES set "ALERT_WARNING_CLASSES=wall,door,closed door,camera_blocked"
if not defined ALERT_CAMERA_BLOCKED_MAX_SHARPNESS set "ALERT_CAMERA_BLOCKED_MAX_SHARPNESS=0.004"
if not defined ALERT_CAMERA_BLOCKED_SECONDS set "ALERT_CAMERA_BLOCKED_SECONDS=0.8"
if not defined ALERT_DOOR_STATE_STRONG_MARGIN set "ALERT_DOOR_STATE_STRONG_MARGIN=0.08"
if not defined ALERT_OBSTACLE_CLASSES set "ALERT_OBSTACLE_CLASSES=person,chair,bench,bicycle,motorcycle,car,dog,cat,suitcase,potted plant,dining table,desk,couch,bed,stairs,staircase,trash can,pole,pillar,table,bus,truck,stroller,wheelchair,cabinet,box"
set "VOICE_QUESTIONS_ENABLED=true"
set "STT_PROVIDER=faster_whisper"
set "STT_MODEL_SIZE=tiny"
set "STT_DEVICE=cpu"
set "STT_COMPUTE_TYPE=int8"
set "TTS_PROVIDER=none"
set "INTERNAL_FRAME_PROCESS_ENABLED=false"
set "IMAGE_ENHANCEMENT_ENABLED=false"
if /I "%VIEWSENSE_DEMO_ENHANCEMENT%"=="1" set "IMAGE_ENHANCEMENT_ENABLED=true"
set "VISION_MILD_BLUR_TOLERANCE_ENABLED=false"
set "VISION_ROTATION_RETRY_ENABLED=false"
set "VISION_ROTATION_RETRY_INTERVAL_MS=5000"
rem Independently opt in after local validation; no image filter is enabled.
if /I "%VIEWSENSE_DEMO_MILD_BLUR%"=="1" set "VISION_MILD_BLUR_TOLERANCE_ENABLED=true"
if /I "%VIEWSENSE_DEMO_ROTATION_RETRY%"=="1" set "VISION_ROTATION_RETRY_ENABLED=true"
set "SESSION_REGISTRY_BACKEND=postgres"
set "SESSION_STORE_BACKEND=postgres"
set "VISUAL_MEMORY_BACKEND=postgres"
set "VISUAL_MEMORY_RETENTION_SECONDS=180"
set "PURGE_EVIDENCE_ON_CAMERA_WITHDRAWAL=true"
set "ACCESS_LOG_REDACTION=true"
set "PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True"
set "HF_HUB_OFFLINE=1"
set "OMP_NUM_THREADS=1"
set "MKL_NUM_THREADS=1"
rem Dry-run validates paths/settings without starting another backend or printing credentials.
if /I "%VIEWSENSE_DEMO_CHECK_ONLY%"=="1" (
  "%VIEWSENSE_DEMO_PYTHON%" -B -c "from app.config import Settings; s=Settings(_env_file=None); print('Demo settings valid; threads=', s.vision_threads, 'enhancement=', s.image_enhancement_enabled, 'blur_min_sharpness=', s.vision_blur_min_sharpness, 'proactive_alerts_enabled=', s.proactive_alerts_enabled, 'proximity_only=', s.alert_proximity_only, 'door_area=', s.alert_door_min_area, 'door_height=', s.alert_door_min_height, 'door_confidence=', s.alert_door_min_confidence, 'wall_area=', s.alert_wall_min_area, 'warning_classes=', s.alert_warning_classes, 'detector_class_min_confidence=', s.vision_detection_class_min_confidence)"
  exit /b
)
if /I "%ALERT_DEBUG%"=="1" set "VIEWSENSE_DEMO_ALERT_DEBUG=1"
if /I "%VIEWSENSE_DEMO_ALERT_DEBUG%"=="1" (
  "%VIEWSENSE_DEMO_PYTHON%" -B -c "import logging,uvicorn; logging.basicConfig(level=logging.INFO); logging.getLogger('app.services.alerts.service').setLevel(logging.DEBUG); logging.getLogger('app.services.alerts.door').setLevel(logging.DEBUG); logging.getLogger('app.services.vision.ingestion').setLevel(logging.DEBUG); uvicorn.run('app.main:app', host='0.0.0.0', port=8000, proxy_headers=False)"
  exit /b
)
"%VIEWSENSE_DEMO_PYTHON%" -B -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
exit /b %ERRORLEVEL%

:check_path
call set "VIEWSENSE_DEMO_CHECK_PATH=%%%~1%%"
if not defined VIEWSENSE_DEMO_CHECK_PATH (
  echo Missing %~1. Set it to an existing local model path.
  set "VIEWSENSE_DEMO_PATH_ERROR=1"
  exit /b 2
)
if not exist "%VIEWSENSE_DEMO_CHECK_PATH%" (
  echo Missing local file or directory for %~1. Check your model roots or override this variable.
  set "VIEWSENSE_DEMO_PATH_ERROR=1"
  exit /b 2
)
exit /b 0
:missing_ip
echo Set VIEWSENSE_DEMO_LAN_IP to your laptop Wi-Fi IPv4 address from ipconfig.
exit /b 2
:missing_models
echo Set VIEWSENSE_DEMO_MODEL_ROOT to the directory holding your existing local models.
exit /b 2
:missing_python
echo Set VIEWSENSE_DEMO_PYTHON to an existing Python executable with the backend model runtimes.
exit /b 2

