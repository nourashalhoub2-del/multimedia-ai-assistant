"""Opt-in real local ONNX regression for original-coordinate rotated recovery."""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from app.services.vision.onnx_yolo import OnnxYoloDetector, SelectiveRotationDetector
from app.services.vision.providers import DetectionConfig
from benchmarks.vision_robustness import decoded, score, transform, transform_box

pytestmark = [pytest.mark.integration,
    pytest.mark.skipif(not os.environ.get('VIEWSENSE_REAL_YOLO_ONNX'),
                       reason='Existing local ONNX model path required')]


@pytest.fixture(scope='module')
def detector():
    return OnnxYoloDetector(os.environ['VIEWSENSE_REAL_YOLO_ONNX'],intra_op_threads=1)


@pytest.mark.parametrize('scene',['office','bottle_cup','laptop'])
def test_real_270_degree_input_recovers_and_remaps_boxes(detector,scene):
    fixtures=Path(__file__).resolve().parents[2]/'benchmarks'/'fixtures'
    labels=json.loads((fixtures/'robustness_labels.json').read_text())
    entry=next(item for item in labels['images'] if item['id']==scene)
    base=np.array(Image.open(fixtures/'real'/entry['file']).convert('RGB'))
    image=decoded(transform(base,'270'))
    expected=[{**obj,'box':transform_box(obj['box'],base.shape[1],base.shape[0],'270')}
              for obj in entry['objects']]
    baseline=score(detector.detect(image),expected,entry['ignore_labels'])
    retry=SelectiveRotationDetector(detector,detection_config=DetectionConfig(min_confidence=0.35))
    improved=score(retry.detect(image),expected,entry['ignore_labels'])
    assert improved['tp']==len(expected), improved
    assert improved['tp']>baseline['tp'], (baseline,improved)
