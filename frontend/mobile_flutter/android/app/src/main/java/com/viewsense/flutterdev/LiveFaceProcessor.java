package com.viewsense.flutterdev;

import android.content.Context;
import android.os.SystemClock;
import com.cloudwebrtc.webrtc.video.LocalVideoTrack;
import com.google.android.gms.tasks.Task;
import com.google.android.gms.tasks.Tasks;
import org.webrtc.JavaI420Buffer;
import org.webrtc.VideoFrame;
import org.webrtc.YuvHelper;
import java.nio.ByteBuffer;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import static com.viewsense.flutterdev.PrivacyFrameGate.Reason;

/** Never returns input on failure. Only this frame's completed result is used. */
final class LiveFaceProcessor implements LocalVideoTrack.ExternalVideoFrameProcessing {
    private static DetectorSlot<RemoteFaceDetector> detectorSlot;
    private final DetectorSlot<RemoteFaceDetector> detector;
    private final Context context;
    private volatile FacePrivacyBenchmark benchmark;
    LiveFaceProcessor(Context context) {
        this.context = context.getApplicationContext();
        synchronized (LiveFaceProcessor.class) {
            if (detectorSlot == null) detectorSlot = new DetectorSlot<>(
                () -> new RemoteFaceDetector(this.context), RemoteFaceDetector::abort);
            detector = detectorSlot;
        }
    }
    private final PrivacyFrameGate gate = new PrivacyFrameGate();
    private final AtomicLong frames = new AtomicLong(), opaque = new AtomicLong();
    private final AtomicLong elapsedTotal = new AtomicLong(), lastProtectedAt = new AtomicLong();
    private final AtomicLong firstFrameAt = new AtomicLong();
    private final AtomicLong inferenceTotal = new AtomicLong(), inferences = new AtomicLong();
    private volatile int sourceWidth, sourceHeight, inputWidth, inputHeight;

    @Override public synchronized VideoFrame onFrame(VideoFrame frame) {
        long start = SystemClock.elapsedRealtimeNanos();
        firstFrameAt.compareAndSet(0, start);
        // Sinks retain output, so this buffer cannot safely be reused.
        JavaI420Buffer output = JavaI420Buffer.allocate(frame.getBuffer().getWidth(), frame.getBuffer().getHeight());
        boolean protectedFrame = gate.process(frame.getTimestampNs(), SystemClock::elapsedRealtimeNanos, start,
            () -> {
                if (FacePrivacyBenchmark.enabled()) {
                    if (benchmark == null) benchmark = new FacePrivacyBenchmark(context);
                    if (gate.isClosed()) {benchmark.close();reject(Reason.CANCELLED);}
                    benchmark.offer(frame);
                    reject(Reason.BENCHMARK);
                }
                if(benchmark!=null) {benchmark.close();benchmark=null;}
                detectAndMask(frame, output, start);
            }, () -> {
                fill(output.getDataY(), (byte) 16);
                fill(output.getDataU(), (byte) 128); fill(output.getDataV(), (byte) 128);
            });
        if (!protectedFrame) { lastProtectedAt.set(0); opaque.incrementAndGet(); }
        else lastProtectedAt.set(SystemClock.elapsedRealtimeNanos());
        elapsedTotal.addAndGet(SystemClock.elapsedRealtimeNanos() - start);
        frames.incrementAndGet();
        return new VideoFrame(output, frame.getRotation(), frame.getTimestampNs());
    }

    private void detectAndMask(VideoFrame frame, JavaI420Buffer output, long start) throws Exception {
        int width = output.getWidth(), height = output.getHeight();
        if (width % 2 != 0 || height % 2 != 0 || width <= 0 || height <= 0 ||
            (long) width * height * 3 / 2 > Integer.MAX_VALUE) reject(Reason.CONVERSION);
        int[] dimensions = DetectorGeometry.dimensions(width, height, DetectorGeometry.ACCEPTED_MAX_EDGE);
        int dw = dimensions[0], dh = dimensions[1];
        sourceWidth=width;sourceHeight=height;inputWidth=dw;inputHeight=dh;
        DetectorSlot.Lease<RemoteFaceDetector> lease = detector.acquire(this, dw * dh * 3 / 2);
        VideoFrame.I420Buffer source = null, input = null;
        Task<RemoteFaceDetector.Result> task = null;
        boolean retire = false;
        try {
            if (gate.isClosed() || lease.cancelled) reject(Reason.CANCELLED);
            ByteBuffer y, u, v;
            int sy, su, sv;
            try {
                source = frame.getBuffer().toI420();
                if (source == null || source.getWidth() != width || source.getHeight() != height) reject(Reason.CONVERSION);
                y = source.getDataY(); u = source.getDataU(); v = source.getDataV();
                sy = source.getStrideY(); su = source.getStrideU(); sv = source.getStrideV();
                input = DetectorInput.scaled(source, dw, dh);
                Nv21Converter.copy(dw, dh, input.getDataY(), input.getStrideY(), input.getDataU(),
                    input.getStrideU(), input.getDataV(), input.getStrideV(), lease.pixels);
            } catch (Exception failure) { throw new PrivacyFrameGate.Rejection(Reason.CONVERSION); }
            if (gate.isClosed() || lease.cancelled) reject(Reason.CANCELLED);
            if (!PrivacyFrameGate.fresh(start, SystemClock.elapsedRealtimeNanos())) reject(Reason.STALE_FRAME);
            try {task = lease.engine.process(lease.pixels, dw, dh, frame.getRotation());}
            catch(RuntimeException failure) {retire=true;throw failure;}
            task.addOnCompleteListener(Runnable::run, completed -> {
                if(completed.isSuccessful()) {
                    inferenceTotal.addAndGet(completed.getResult().inferenceNs);
                    inferences.incrementAndGet();
                }
            });
            long remaining = PrivacyFrameGate.MAX_FRAME_NS - (SystemClock.elapsedRealtimeNanos() - start);
            if (remaining <= 0) reject(Reason.STALE_FRAME);
            RemoteFaceDetector.Result detection = Tasks.await(task, remaining, TimeUnit.NANOSECONDS);
            if (gate.isClosed() || lease.cancelled) reject(Reason.CANCELLED);
            if (!PrivacyFrameGate.fresh(start, SystemClock.elapsedRealtimeNanos())) reject(Reason.STALE_FRAME);
            ByteBuffer oy = output.getDataY(), ou = output.getDataU(), ov = output.getDataV();
            int osy = output.getStrideY(), osu = output.getStrideU(), osv = output.getStrideV();
            YuvHelper.copyPlane(y, sy, oy, osy, width, height);
            YuvHelper.copyPlane(u, su, ou, osu, width / 2, height / 2);
            YuvHelper.copyPlane(v, sv, ov, osv, width / 2, height / 2);
            for (int[] box : detection.boxes) {
                int[] p;
                try {p = DetectorGeometry.padded(box, dw, dh, width, height, frame.getRotation());}
                catch(IllegalArgumentException failure) {reject(Reason.GEOMETRY);return;}
                FaceMaskGeometry.pixelate(oy, osy, p[0], p[1], p[2], p[3]);
                FaceMaskGeometry.pixelate(ou, osu, p[0]/2, p[1]/2, (p[2]+1)/2, (p[3]+1)/2);
                FaceMaskGeometry.pixelate(ov, osv, p[0]/2, p[1]/2, (p[2]+1)/2, (p[3]+1)/2);
            }
        } catch (java.util.concurrent.ExecutionException failure) {
            retire = true; throw failure;
        } finally {
            try {
                if (input != null) input.release();
                if (source != null) source.release();
            } finally {
                if (task != null && !task.isComplete()) {
                    final boolean retireAfterCompletion = retire;
                    // No main-thread listener, retained frame, or per-session worker.
                    task.addOnCompleteListener(Runnable::run,
                        completed -> detector.release(lease, retireAfterCompletion || !completed.isSuccessful()));
                } else detector.release(lease, retire || gate.isClosed() || (task != null && !task.isSuccessful()));
            }
        }
    }

    private static void reject(Reason reason) throws PrivacyFrameGate.Rejection {
        throw new PrivacyFrameGate.Rejection(reason);
    }
    private static void fill(ByteBuffer plane, byte value) {
        for (int i = 0; i < plane.capacity(); i++) plane.put(i, value);
    }

    // Never wait behind frame processing on the Android main thread.
    Map<String,Object> status() {
        Map<String,Object> data = new HashMap<>();
        long count = frames.get(), black = opaque.get(), now = SystemClock.elapsedRealtimeNanos();
        long last = lastProtectedAt.get(), first = firstFrameAt.get();
        data.put("state", !gate.isClosed() && last > 0 && now - last < TimeUnit.SECONDS.toNanos(1) ? "active" : "shielded");
        data.put("frames", count); data.put("opaqueFrames", black); data.put("protectedFrames", count - black);
        data.put("meanProcessingMs", count == 0 ? 0.0 : elapsedTotal.get() / 1e6 / count);
        data.put("deliveredFps", first == 0 || now <= first ? 0.0 : count * 1e9 / (now - first));
        data.put("protectedFps", first == 0 || now <= first ? 0.0 : (count-black) * 1e9 / (now-first));
        long completed=inferences.get();
        data.put("meanInferenceMs", completed==0 ? 0.0 : inferenceTotal.get()/1e6/completed);
        data.put("sourceWidth",sourceWidth);data.put("sourceHeight",sourceHeight);
        data.put("inputWidth",inputWidth);data.put("inputHeight",inputHeight);
        Map<String,Object> reasons = new HashMap<>(); gate.addCounters(reasons);
        data.put("rejections", reasons);
        return data;
    }
    void close() {
        gate.close(); lastProtectedAt.set(0); detector.closeOwner(this);
        if (benchmark != null) benchmark.close();
    }
}
