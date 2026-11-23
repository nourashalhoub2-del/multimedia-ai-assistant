"""Local real YOLO evaluation: controlled blur and 2D orientation, no downloads.

Run from backend: python -m benchmarks.vision_robustness --model <local.onnx>
  --out <report.json> --repeats 3
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
from statistics import median
import time

import cv2
import numpy as np
from PIL import Image, ImageFilter

from app.services.vision.decoder import frame_quality
from app.services.vision.onnx_yolo import OnnxYoloDetector
from app.services.vision.preprocessing import DecodedImage


def decoded(rgb):
    return DecodedImage(rgb.shape[1], rgb.shape[0], np.ascontiguousarray(rgb).tobytes())


def iou(a, b):
    intersection = max(0, min(a[2], b[2])-max(a[0], b[0])) * max(0, min(a[3], b[3])-max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection
    return intersection/union if union > 0 else 0


def score(detections, objects, ignore_labels=()):
    remaining = list(objects)
    false_positives = 0
    matches = []
    for detection in sorted(detections, key=lambda d: -d.confidence):
        if detection.confidence < 0.35 or detection.label in ignore_labels:
            continue
        candidates = [(iou(detection.box, obj['box']), n) for n, obj in enumerate(remaining)
                      if obj['label'] == detection.label]
        overlap, index = max(candidates, default=(0, -1))
        if overlap >= 0.5:
            matches.append(remaining.pop(index)['label'])
        else:
            false_positives += 1
    return {'tp': len(matches), 'fn': len(remaining), 'fp': false_positives, 'matched': matches}


def transform(rgb, name):
    if name == 'flip':
        return np.ascontiguousarray(rgb[:, ::-1])
    return np.ascontiguousarray(np.rot90(rgb, int(name)//90))


def transform_box(box, width, height, name):
    x0,y0,x1,y1 = box
    return {'0': box, '90': [y0,width-x1,y1,width-x0],
            '180': [width-x1,height-y1,width-x0,height-y0],
            '270': [height-y1,x0,height-y0,x1],
            'flip': [width-x1,y0,width-x0,y1]}[name]


def candidate(rgb, name):
    if name == 'original':
        return rgb
    if name == 'bilateral':
        return cv2.bilateralFilter(rgb, 5, 25, 25)
    if name == 'median':
        return cv2.medianBlur(rgb, 3)
    amount = {'unsharp_0.6': 0.6, 'unsharp_1.2': 1.2}[name]
    return cv2.addWeighted(rgb, 1+amount, cv2.GaussianBlur(rgb, (0,0), 1.0), -amount, 0)


def measure(detector, rgb, objects, ignored, repeats, method='original'):
    times, enhancement_times, scores = [], [], []
    detections = []
    for _ in range(repeats):
        started = time.perf_counter()
        processed = candidate(rgb, method)
        enhanced = time.perf_counter()
        detections = detector.detect(decoded(processed))
        times.append((time.perf_counter()-started)*1000)
        enhancement_times.append((enhanced-started)*1000)
        scores.append(score(detections, objects, ignored))
    assert all(s == scores[0] for s in scores), scores
    return {**scores[0], 'median_ms': median(times), 'samples_ms': times,
            'enhance_ms': median(enhancement_times),
            'detections': [asdict(d) for d in detections if d.confidence >= 0.35]}


def measure_quality(image, repeats):
    baseline, improved = [], []
    for _ in range(repeats):
        started = time.perf_counter()
        frame_quality(image)
        baseline.append((time.perf_counter()-started)*1000)
        started = time.perf_counter()
        frame_quality(image, mild_blur_tolerance=True)
        improved.append((time.perf_counter()-started)*1000)
    return {'baseline_quality_median_ms': median(baseline),
            'improved_quality_median_ms': median(improved)}


def run(model, repeats):
    detector = OnnxYoloDetector(model, intra_op_threads=1)
    fixtures = Path(__file__).parent/'fixtures'
    manifest = json.loads((fixtures/'robustness_labels.json').read_text())
    detector.detect(decoded(np.zeros((512,768,3), np.uint8)))  # warm model
    report = {'model': detector.model_version, 'threshold': 0.35, 'iou': 0.5,
              'repeats': repeats, 'annotation_note': manifest['note'], 'blur': [], 'rotation': []}
    for entry in manifest['images']:
        base = np.array(Image.open(fixtures/'real'/entry['file']).convert('RGB'))
        for level, radius in [('sharp',0),('mild',1.2),('severe',5)]:
            rgb = np.array(Image.fromarray(base).filter(ImageFilter.GaussianBlur(radius))) if radius else base
            row = {'id':entry['id'],'level':level,'radius':radius,
                   'quality':asdict(frame_quality(decoded(rgb))),
                   'issues':frame_quality(decoded(rgb)).issues, 'methods':{}}
            for method in ['original','unsharp_0.6','unsharp_1.2','bilateral','median']:
                row['methods'][method] = measure(detector,rgb,entry['objects'],entry['ignore_labels'],repeats,method)
            report['blur'].append(row)
        for orientation in ['0','90','180','270','flip']:
            rgb = transform(base, orientation)
            objects = [{**obj,'box':transform_box(obj['box'],base.shape[1],base.shape[0],orientation)}
                       for obj in entry['objects']]
            row = {'id':entry['id'],'orientation_ccw':orientation,
                   'baseline':measure(detector,rgb,objects,entry['ignore_labels'],repeats), 'probes':{}}
            # Diagnostic upper bound; NOT an implementation of always-on TTA.
            for undo in ['90','180','270']:
                probe = transform(rgb, undo)
                target = [{**obj,'box':transform_box(obj['box'],rgb.shape[1],rgb.shape[0],undo)} for obj in objects]
                row['probes'][undo] = measure(detector,probe,target,entry['ignore_labels'],repeats)
            report['rotation'].append(row)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--repeats',type=int,default=3)
    parser.add_argument('--ocr-models',type=Path)
    parser.add_argument('--improved',action='store_true')
    args=parser.parse_args()
    if args.ocr_models:
        report=run_ocr(args.ocr_models,args.repeats)
        args.out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
        for row in report['ocr']:
            print(row['id'],row['level'],'sharpness',row['quality']['sharpness'],
                  {method: (round(result['cer'],3), round(result['median_ms'],1)) for method,result in row['methods'].items()})
        return
    if args.improved:
        report=run_improved(args.model,args.repeats)
        args.out.write_text(json.dumps(report,indent=2),encoding='utf-8')
        for orientation in ['0','90','180','270','flip']:
            rows=[r for r in report['rotation'] if r['orientation_ccw']==orientation]
            for mode in ['baseline','improved']:
                print(orientation,mode,{k:sum(r[mode][k] for r in rows) for k in ['tp','fn','fp']},
                      'median_ms',round(median(r[mode]['median_ms'] for r in rows),2))
        print('REPORT',args.out)
        return
    report=run(args.model,args.repeats)
    args.out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    for section, key in [('blur','level'),('rotation','orientation_ccw')]:
        for group in dict.fromkeys(row[key] for row in report[section]):
            rows=[r for r in report[section] if r[key]==group]
            modes=rows[0]['methods'].keys() if section=='blur' else ['baseline']
            for mode in modes:
                values=[r['methods'][mode] if section=='blur' else r[mode] for r in rows]
                print(section,group,mode,{k:sum(v[k] for v in values) for k in ['tp','fn','fp']},
                      'median_ms',round(median(v['median_ms'] for v in values),2))
    print('REPORT',args.out)


def run_ocr(models, repeats):
    from app.services.vision.adapters import PaddleOcrEngine
    from app.services.vision.providers import normalize_ocr, OcrConfig
    from app.services.vision.ocr_metrics import character_error_rate, ocr_lines_to_text

    engine=PaddleOcrEngine(language='en',det_model_dir=str(models/'PP-OCRv5_mobile_det'),
        rec_model_dir=str(models/'en_PP-OCRv5_mobile_rec'),
        secondary_rec_model_dir=str(models/'arabic_PP-OCRv5_mobile_rec'),
        textline_orientation_model_dir=str(models/'PP-LCNet_x1_0_textline_ori'))
    report={'model':engine.model_version,'repeats':repeats,'ocr':[]}
    fixtures=Path(__file__).parent/'fixtures'/'real'
    cases=[('exit_sign','EXIT'),('room_204','ROOM 204'),('arabic_exit','مخرج الطوارئ')]
    try:
        for case,expected in cases:
            base=Image.open(fixtures/f'{case}_clean.jpg').convert('RGB')
            for level,radius in [('sharp',0),('mild',1.2),('moderate',2.5),('severe',5)]:
                rgb=np.array(base.filter(ImageFilter.GaussianBlur(radius)))
                row={'id':case,'level':level,'radius':radius,'expected':expected,
                     'quality':asdict(frame_quality(decoded(rgb))),'methods':{}}
                for method in ['original','unsharp_0.6','unsharp_1.2','bilateral','median']:
                    times=[]
                    for _ in range(repeats):
                        started=time.perf_counter()
                        image=decoded(candidate(rgb,method))
                        raw=engine.read(image,engine.languages)
                        lines=normalize_ocr(raw,width=image.width,height=image.height,
                                            config=OcrConfig(languages=engine.languages))
                        actual=ocr_lines_to_text(lines)
                        times.append((time.perf_counter()-started)*1000)
                    row['methods'][method]={'text':actual,'cer':character_error_rate(reference=expected,hypothesis=actual),
                                            'median_ms':median(times),'samples_ms':times}
                report['ocr'].append(row)
    finally:
        engine.close()
    return report


def run_improved(model, repeats):
    from app.services.vision.onnx_yolo import SelectiveRotationDetector
    from app.services.vision.providers import DetectionConfig

    detector=OnnxYoloDetector(model,intra_op_threads=1)
    detector.detect(decoded(np.zeros((512,768,3),np.uint8)))
    clock=[0.0]
    class Counted:
        name,model_version,labels=detector.name,detector.model_version,detector.labels
        calls=0
        def detect(self,image):
            self.calls+=1
            return detector.detect(image)
    counted=Counted()
    retry=SelectiveRotationDetector(counted,detection_config=DetectionConfig(min_confidence=0.35),
                                    monotonic=lambda:clock[0])
    fixtures=Path(__file__).parent/'fixtures'
    manifest=json.loads((fixtures/'robustness_labels.json').read_text())
    report={'model':detector.model_version,'threshold':0.35,'iou':0.5,'repeats':repeats,
            'annotation_note':manifest['note'],'blur':[],'rotation':[],'cooldown':[]}
    for entry in manifest['images']:
        base=np.array(Image.open(fixtures/'real'/entry['file']).convert('RGB'))
        for level,radius in [('sharp',0),('mild',1.2),('severe',5)]:
            rgb=np.array(Image.fromarray(base).filter(ImageFilter.GaussianBlur(radius)))
            image=decoded(rgb)
            quality_times=[]
            for _ in range(repeats):
                started=time.perf_counter()
                quality=frame_quality(image,mild_blur_tolerance=True)
                quality_times.append((time.perf_counter()-started)*1000)
            report['blur'].append({'id':entry['id'],'level':level,
                'baseline_quality':asdict(frame_quality(image)),'improved_quality':asdict(quality),
                'baseline_issues':frame_quality(image).issues,'improved_issues':quality.issues,
                'quality_median_ms':median(quality_times),
                **measure_quality(image,repeats),
                'detection':measure(detector,rgb,entry['objects'],entry['ignore_labels'],repeats)})
        for orientation in ['0','90','180','270','flip']:
            rgb=transform(base,orientation)
            objects=[{**obj,'box':transform_box(obj['box'],base.shape[1],base.shape[0],orientation)} for obj in entry['objects']]
            baseline=measure(detector,rgb,objects,entry['ignore_labels'],repeats)
            times,scores,calls=[],[],[]
            for _ in range(repeats):
                clock[0]+=10  # independent eligible event; cooldown assessed separately
                counted.calls=0
                started=time.perf_counter()
                detections=retry.detect(decoded(rgb))
                times.append((time.perf_counter()-started)*1000)
                scores.append(score(detections,objects,entry['ignore_labels']))
                calls.append(counted.calls)
            improved={**scores[0],'repeat_scores':scores,
                      'median_ms':median(times),'samples_ms':times,'inference_calls':calls,
                      'detections':[asdict(d) for d in detections if d.confidence>=0.35]}
            report['rotation'].append({'id':entry['id'],'orientation_ccw':orientation,
                                       'baseline':baseline,'improved':improved})
    blank=decoded(np.full((512,768,3),128,np.uint8))
    retry=SelectiveRotationDetector(counted,detection_config=DetectionConfig(min_confidence=0.35),
                                    monotonic=lambda:clock[0])
    for now in range(6):
        clock[0]=float(now)
        counted.calls=0
        started=time.perf_counter()
        detections=retry.detect(blank)
        report['cooldown'].append({'second':now,'inference_calls':counted.calls,
                                  'latency_ms':(time.perf_counter()-started)*1000,
                                  'fp':sum(d.confidence>=0.35 for d in detections)})
    return report


if __name__=='__main__':
    main()
