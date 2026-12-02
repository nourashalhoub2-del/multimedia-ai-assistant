"""Blur tolerance and bounded image-plane rotation: no real model required."""
from __future__ import annotations

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app.config import Settings
from app.services.vision.decoder import frame_quality
from app.services.vision.factory import VisionRuntime
from app.services.vision.onnx_yolo import SelectiveRotationDetector, rotate_image, unrotate_box
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import DetectionConfig, RawDetection
from benchmarks.vision_robustness import transform_box


def image(width=80,height=40):
    rgb=np.arange(width*height*3,dtype=np.uint8).reshape(height,width,3)
    return DecodedImage(width,height,rgb.tobytes())


@pytest.mark.parametrize('turns',[0,1,2,3])
def test_rotation_inverse_on_non_square_edge_boxes(turns):
    original=image()
    rotated=rotate_image(original,turns)
    expected=(40,80) if turns%2 else (80,40)
    assert (rotated.width,rotated.height)==expected
    assert rotate_image(rotated,(-turns)%4)==original
    for box in [(0,0,80,40),(5,7,30,20),(0,3,1,40),(79,0,80,1)]:
        trial=transform_box(box,80,40,str(turns*90))
        assert unrotate_box(trial,80,40,turns)==pytest.approx(box)
    # Independent pixel oracle: derive transformed bounds from actual pixels,
    # without relying on the benchmark's forward-box formulas.
    mask=np.zeros((40,80,3),dtype=np.uint8)
    mask[7:20,5:30]=255
    rotated_mask=rotate_image(DecodedImage(80,40,mask.tobytes()),turns)
    pixels=np.frombuffer(rotated_mask.rgb,dtype=np.uint8).reshape(rotated_mask.height,rotated_mask.width,3)
    ys,xs=np.where(pixels[:,:,0]>0)
    actual=(int(xs.min()),int(ys.min()),int(xs.max()+1),int(ys.max()+1))
    assert unrotate_box(actual,80,40,turns)==(5,7,30,20)


class Detector:
    name,model_version,labels='yolo-onnx','fake',frozenset({'chair','cup'})
    def __init__(self,results):
        self.results=results
        self.seen=[]
    def detect(self,frame):
        self.seen.append(frame)
        value=self.results[min(len(self.seen)-1,len(self.results)-1)]
        if isinstance(value,Exception):
            raise value
        return value


def detection(conf=0.9,box=(2,3,10,20),label='chair'):
    return RawDetection(label,conf,box)


def wrapper(detector,clock=lambda:0.0,config=DetectionConfig(min_confidence=0.35)):
    return SelectiveRotationDetector(detector,detection_config=config,monotonic=clock)


def test_strong_baseline_has_no_rotated_inference():
    base=[detection()]
    detector=Detector([base])
    assert wrapper(detector).detect(image()) is base
    assert len(detector.seen)==1


def test_retry_remaps_without_merging_duplicates_or_changing_scores():
    detector=Detector([[detection(0.4)],[detection(0.95,box=(4,6,18,31))]])
    result=wrapper(detector).detect(image())
    assert len(detector.seen)==2
    assert result==[detection(0.95,box=(49,4,74,18))]


def test_retries_are_bounded_and_cooldown_keeps_new_baseline_frames():
    detector=Detector([[]])
    clock=[0.0]
    retry=wrapper(detector,clock=lambda:clock[0])
    frame=image()
    retry.detect(frame)
    assert len(detector.seen)==4
    for second in range(1,5):
        clock[0]=second
        retry.detect(frame)
    assert len(detector.seen)==8
    clock[0]=5.0
    retry.detect(frame)
    assert len(detector.seen)==12


def test_slow_retry_exhausts_budget_without_starting_another_model_call():
    detector=Detector([[],[]])
    elapsed=iter([0.0,0.3])
    retry=SelectiveRotationDetector(detector,detection_config=DetectionConfig(),
                                   perf_counter=lambda:next(elapsed))
    assert retry.detect(image())==[]
    assert len(detector.seen)==2


def test_no_better_trial_or_failure_preserves_baseline():
    baseline=[detection(0.5)]
    for trials in [[[],[],[]],[RuntimeError('failed')]]:
        detector=Detector([baseline,*trials])
        assert wrapper(detector).detect(image()) is baseline


def test_per_class_thresholds_do_not_get_lowered_by_retry():
    config=DetectionConfig(min_confidence=0.35,class_min_confidence=(('cup',0.98),))
    detector=Detector([[],[detection(0.95,label='cup')],[],[]])
    assert wrapper(detector,config=config).detect(image())==[]
    assert len(detector.seen)==4


def test_mild_advisory_preserves_original_warning_score_and_pixels():
    rgb=np.zeros((100,100,3),dtype=np.uint8)
    rgb[25:75,25:75]=255
    mild=Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(2.5))
    frame=DecodedImage(100,100,mild.tobytes())
    baseline=frame_quality(frame)
    quality=frame_quality(frame,mild_blur_tolerance=True)
    assert 'image_blurry' in baseline.issues
    assert 'image_mild_blur' in quality.issues
    assert (quality.score,quality.sharpness)==(baseline.score,baseline.sharpness)
    assert frame.rgb==mild.tobytes()
    severe=mild.filter(ImageFilter.GaussianBlur(5))
    quality=frame_quality(DecodedImage(100,100,severe.tobytes()),mild_blur_tolerance=True)
    assert quality.blurry and not quality.mild_blur
    assert quality.issues==('image_blurry',)


@pytest.mark.parametrize('threshold,blurry', [(.08,True),(.001,False)])
def test_new_settings_are_off_by_default_and_factory_uses_opt_in(threshold,blurry):
    assert Settings.model_fields['vision_rotation_retry_enabled'].default is False
    assert Settings.model_fields['vision_mild_blur_tolerance_enabled'].default is False
    runtime=VisionRuntime(Settings(_env_file=None,VISION_MILD_BLUR_TOLERANCE_ENABLED=True,VISION_BLUR_MIN_SHARPNESS=threshold,
                                   VISION_DETECTOR='none',VISION_OCR='none',EMBEDDING_PROVIDER='none'))
    try:
        _,quality_fn=runtime._load_decoder()
        rgb=np.zeros((100,100,3),dtype=np.uint8)
        rgb[25:75,25:75]=255
        mild=Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(2.5))
        quality=quality_fn(DecodedImage(100,100,mild.tobytes()))
        assert quality.blurry is blurry
        assert quality.mild_blur is blurry
        assert runtime.pipeline().enhancer is None
    finally:
        runtime.shutdown()


def test_factory_wraps_only_opt_in_onnx_provider(monkeypatch,tmp_path):
    import sys
    from tests.test_vision_providers_fake_runtime import fake_onnxruntime
    monkeypatch.setitem(sys.modules,'onnxruntime',fake_onnxruntime())
    model=tmp_path/'model.onnx'
    model.write_bytes(b'fake')
    runtime=VisionRuntime(Settings(_env_file=None,VISION_DETECTOR='yolo_onnx',
        VISION_DETECTOR_MODEL_PATH=str(model),VISION_ROTATION_RETRY_ENABLED=True,
        VISION_OCR='none',EMBEDDING_PROVIDER='none'))
    try:
        detector=runtime.pipeline().detector
        assert isinstance(detector,SelectiveRotationDetector)
        assert len(detector.detect(image()))==1
    finally:
        runtime.shutdown()
