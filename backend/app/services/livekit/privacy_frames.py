"""Same-frame full-resolution processing. Input is never mutated or written to disk."""
from collections import Counter
from time import perf_counter

import numpy as np

from app.services.vision.image_anonymizer import LocalImageAnonymizer


class FaceFrameProcessor:
    def __init__(self, detector=None):
        self.detector = detector or LocalImageAnonymizer()
        self.counts = Counter()

    def process(self, rgb: bytes, width: int, height: int):
        import cv2
        start = perf_counter()
        if min(width, height) <= 0 or len(rgb) != width * height * 3:
            raise ValueError("Invalid frame layout")
        original = np.frombuffer(rgb, np.uint8).reshape(height, width, 3)
        output = original.copy()
        gray = cv2.cvtColor(original, cv2.COLOR_RGB2GRAY)
        faces = self.detector._faces(gray)
        if not faces:
            return None, 0, (perf_counter()-start)*1000
        for x, y, w, h in faces:
            x, y, w, h = map(int, (x, y, w, h))
            if w <= 0 or h <= 0 or x < 0 or y < 0 or x+w > width or y+h > height:
                raise ValueError("Invalid face geometry")
            px, py = int(np.ceil(w*.4)), int(np.ceil(h*.4))
            left, top = max(0,x-px), max(0,y-py)
            right, bottom = min(width,x+w+px), min(height,y+h+py)
            roi = output[top:bottom,left:right]
            # Irreversible coarse blocks, then rectangular blur; no alpha/overlay.
            tiny = cv2.resize(roi,(2,2),interpolation=cv2.INTER_AREA)
            tiny = cv2.GaussianBlur(tiny,(3,3),0)
            output[top:bottom,left:right] = cv2.resize(tiny,(right-left,bottom-top),interpolation=cv2.INTER_NEAREST)
        return output.tobytes(), len(faces), (perf_counter()-start)*1000


def _run(pipe):
    import cv2
    cv2.setNumThreads(2)
    processor = FaceFrameProcessor()
    # Load existing OpenCV/cascades before declaring readiness; never download.
    processor.detector._faces(np.zeros((24,24),np.uint8))
    pipe.send("ready")
    try:
        while True:
            item = pipe.recv()
            if item is None:
                break
            try:
                pipe.send(processor.process(*item))
            except Exception:
                pipe.send(None)  # No pixels/exception payload on failure.
    except (EOFError, BrokenPipeError):
        pass
    finally:
        pipe.close()


class FrameWorker:
    """One child, one RPC, killable on timeout; startup is outside frame processing."""
    def __init__(self, target=_run):
        import multiprocessing as mp
        context = mp.get_context("spawn")
        self.pipe, child = context.Pipe()
        self.process = context.Process(target=target,args=(child,),daemon=True)
        self.process.start()
        child.close()
        self.closed = False

    def ready(self):
        return self.pipe.poll() and self.pipe.recv() == "ready"

    def run(self, rgb, width, height, timeout=.18):
        # Watchdog includes a blocked send, not just the detector's reply wait.
        import threading
        timer = threading.Timer(timeout, self.terminate)
        timer.daemon = True
        timer.start()
        try:
            self.pipe.send((rgb,width,height))
            return self.pipe.recv() if self.pipe.poll(timeout) else None
        except (OSError, EOFError):
            return None
        finally:
            timer.cancel()

    def terminate(self):
        if self.process.is_alive():
            self.process.terminate()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.terminate()
        self.process.join(timeout=1)
        if self.process.is_alive():
            self.process.kill()
            self.process.join(timeout=1)
        self.pipe.close()
