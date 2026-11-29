"""Final bounded, offline SmolVLM discrepancy investigation; no server activation."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import json
import time

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs/results/phase8e-discrepancy.json"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--worker", choices=["baseline", "threads", "models"])
parser.add_argument("--validate", action="store_true", help="Validate the single four-thread correction on current/historical JPEG paths")
args = parser.parse_args()

if args.validate:
    import re
    import uuid
    sys.path.insert(0,str(ROOT/"backend")); os.chdir(ROOT/"backend")
    for line in (ROOT/"scripts/start-viewsense-postgres.cmd").read_text().splitlines():
        match=re.fullmatch(r'set "([^=]+)=(.*)"',line)
        if match: os.environ[match[1]]=match[2]
    from dotenv import dotenv_values
    from tests.integration.postgresql.pg_safety import compute_fingerprint,assert_pg_integration_allowed
    os.environ.update({k:v for k,v in dotenv_values(ROOT/".env.phase7b-test").items() if v is not None})
    os.environ.update(VIEWSENSE_PG_INTEGRATION="1",VIEWSENSE_PHASE8E="1",HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONDONTWRITEBYTECODE="1")
    os.environ["VIEWSENSE_TEST_DB_FINGERPRINT"]=compute_fingerprint(os.environ["TEST_DATABASE_URL"])
    assert_pg_integration_allowed(os.environ["TEST_DATABASE_URL"])
    import pytest
    raise SystemExit(pytest.main(["-q","-s","--import-mode=importlib","-p","no:cacheprovider",
        "--basetemp="+str(ROOT/"tmp"/("phase8e-"+uuid.uuid4().hex)),
        "tests/integration/postgresql/test_phase8e_validation.py"]))

if args.worker is None:
    result = {"scope":"final bounded investigation; isolated child processes; synthetic fixtures only", "workers":{}}
    for mode in ("baseline", "threads", "models"):
        env = os.environ.copy()
        for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS"):
            env.pop(key, None)
        if mode != "baseline": env.update(OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
        env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                   PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK="True", PYTHONDONTWRITEBYTECODE="1")
        try:
            completed = subprocess.run([sys.executable, "-B", __file__, "--worker", mode], env=env,
                cwd=ROOT, timeout=150, check=False)
            result["workers"][mode] = {"exit_code":completed.returncode}
        except subprocess.TimeoutExpired:
            result["workers"][mode] = {"status":"not_completed_within_150_second_worker_budget"}
        path = OUT.with_name("phase8e-"+mode+".json")
        if path.exists(): result["workers"][mode]["measurements"] = json.loads(path.read_text(encoding="utf-8"))
        OUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    raise SystemExit(0)

sys.path.insert(0, str(ROOT/"backend"))
from io import BytesIO
import hashlib
import ctypes
import torch
import transformers
from PIL import Image
from app.services.vlm import smol_vlm_runtime as runtime
from benchmarks.sysinfo import peak_rss_bytes

def machine():
    class Memory(ctypes.Structure):
        _fields_ = [("length",ctypes.c_ulong),("load",ctypes.c_ulong)]+[(n,ctypes.c_ulonglong) for n in
            ("total","available","page_total","page_available","virtual_total","virtual_available","extended")]
    memory=Memory(); memory.length=ctypes.sizeof(memory)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory))
    return dict(torch_threads=torch.get_num_threads(),interop_threads=torch.get_num_interop_threads(),
        peak_rss_mib=peak_rss_bytes()/1048576,available_ram_mib=memory.available/1048576)

data={x["id"]:x for x in json.loads((ROOT/"backend/benchmarks/data/real_vision_evidence.json").read_text())["images"]}
report=dict(mode=args.worker,python=sys.version,torch=torch.__version__,transformers=transformers.__version__,
    startup_environment={k:os.environ.get(k) for k in ("OMP_NUM_THREADS","MKL_NUM_THREADS","OPENBLAS_NUM_THREADS")}, rows=[])
destination=OUT.with_name("phase8e-"+args.worker+".json")
def save(): destination.write_text(json.dumps(report,indent=2),encoding="utf-8")
started=time.perf_counter()
loaded=runtime.load_smol_vlm(Path("C:/viewsense-models/smolvlm-256m-instruct"))
report.update(load_seconds=time.perf_counter()-started,initial_state=machine())
capture={}
original_generate=loaded.model.generate
def generate(**kwargs):
    image_id=loaded.processor.tokenizer.convert_tokens_to_ids("<image>")
    capture.update(input_tokens=int(kwargs["input_ids"].shape[-1]),image_tokens=int((kwargs["input_ids"]==image_id).sum()),
        pixel_shape=list(kwargs["pixel_values"].shape),max_new_tokens=kwargs["max_new_tokens"],do_sample=kwargs["do_sample"],
        splitting=loaded.processor.image_processor.do_image_splitting,dtype=str(loaded.model.dtype),device=str(loaded.model.device),
        state_at_generation=machine())
    t=time.perf_counter()
    output=original_generate(**kwargs)
    tokens=output[0][kwargs["input_ids"].shape[-1]:]
    capture.update(generation_seconds=time.perf_counter()-t,generated_tokens=int(tokens.shape[-1]),
        raw_answer=loaded.processor.decode(tokens,skip_special_tokens=True).strip())
    return output
loaded.model.generate=generate

def call(stage,name="office_clean",*,jpeg=False,metadata=False,tokens=32):
    with Image.open(ROOT/"backend/benchmarks/fixtures/real"/f"{name}.jpg") as im:
        im=im.convert("RGB"); im.thumbnail((512,512))
        if jpeg:
            encoded=BytesIO(); im.save(encoded,format="JPEG",quality=70)
            im=Image.open(BytesIO(encoded.getvalue())).convert("RGB")
        rgb,width,height=im.tobytes(),im.width,im.height
    question="What does the sign say?" if name=="exit_sign_clean" else "Describe this image briefly."
    labels=sorted({d["label"] for d in data[name]["detections"] if d["confidence"]>=.7}) if metadata else []
    text=runtime._build_user_text(question,ocr_snippets=[],labels=labels,language="en")
    row=dict(stage=stage,fixture=name,dimensions=[width,height],rgb_sha256=hashlib.sha256(rgb).hexdigest(),
        jpeg_reencoded=jpeg,metadata_labels=labels,user_text_chars=len(text),user_text=text,deadline=6.,state_before=machine())
    capture.clear(); t=time.perf_counter(); cpu=time.process_time()
    try:
        answer,level=runtime.run_smol_vlm_inference(loaded,rgb=rgb,width=width,height=height,question=question,
            ocr_snippets=[],detection_labels=labels,max_new_tokens=tokens,language="en",timeout_seconds=6.)
        row.update(status="generated",answer=answer,uncertainty=level)
    except TimeoutError: row["status"]="timeout"
    row.update(seconds=time.perf_counter()-t,cpu_seconds=time.process_time()-cpu,**capture)
    report["rows"].append(row); save()
    print(json.dumps(row),flush=True)

held=[]
try:
    call("8b_exact", "office_clean")
    call("8b_exact", "laptop_clean")
    if args.worker == "baseline":
        call("8b_exact", "exit_sign_clean")
        call("jpeg_only",jpeg=True)
        call("metadata_only",metadata=True)
        call("output_limit_only",tokens=16)
        original_processor=loaded.processor
        class Proxy:
            def __getattr__(self,name): return getattr(original_processor,name)
            def __call__(self,*a,**k): return original_processor(*a,**k)
        loaded.processor=Proxy()
        call("8d_processor_proxy_only")
        loaded.processor=original_processor
    if args.worker == "models":
        from app.config import Settings
        from app.services.vision.factory import VisionRuntime
        from app.services.vision.preprocessing import DecodedImage
        from app.services.speech.providers import FasterWhisperStt
        import re
        settings_values={}
        for line in (ROOT/"scripts/start-viewsense-postgres.cmd").read_text().splitlines():
            m=re.fullmatch(r'set "([^=]+)=(.*)"',line)
            if m: settings_values[m[1]]=m[2]
        # All models use their existing files and the existing stable CPU profile.
        t=time.perf_counter()
        held.append(FasterWhisperStt("D:/viewsense-models/speech/faster-whisper-tiny"))
        report["whisper_load_seconds"]=time.perf_counter()-t
        call("plus_whisper")
        for family in ("detector","ocr","embedding"):
            values=dict(settings_values)
            values.update(VISION_DETECTOR="none",VISION_OCR="none",EMBEDDING_PROVIDER="none")
            if family=="detector": values["VISION_DETECTOR"]="yolo_onnx"
            if family=="ocr":
                values.update(VISION_OCR="paddleocr",VISION_OCR_SECONDARY_REC_MODEL_DIR="D:/viewsense-models/ocr/paddlex-cache/official_models/arabic_PP-OCRv5_mobile_rec")
            if family=="embedding": values["EMBEDDING_PROVIDER"]="openclip"
            t=time.perf_counter(); vision=VisionRuntime(Settings(_env_file=None,**values)); pipe=vision.pipeline()
            held.append(vision)
            with Image.open(ROOT/"backend/benchmarks/fixtures/real/exit_sign_clean.jpg") as im:
                im=im.convert("RGB"); decoded=DecodedImage(im.width,im.height,im.tobytes())
            if family=="detector": pipe._detect(decoded,[])
            if family=="ocr": pipe.read_text(decoded)
            if family=="embedding": pipe._embed(decoded,[])
            report[family+"_load_and_warm_seconds"]=time.perf_counter()-t
            report[family+"_status"]={k:vars(v) for k,v in vision.status().items()}
            call("plus_"+family)
        # Match 8D's order: load SmolVLM after the other backends are initialized.
        runtime.unload_smol_vlm(loaded)
        loaded=runtime.load_smol_vlm(Path("C:/viewsense-models/smolvlm-256m-instruct"))
        original_generate=loaded.model.generate
        loaded.model.generate=generate
        call("smol_reloaded_after_other_models")
finally:
    save(); runtime.unload_smol_vlm(loaded)
    for item in held:
        if hasattr(item,"_pipeline") and item._pipeline is not None:
            item._close_providers(item._pipeline)
            item._executor.shutdown()
