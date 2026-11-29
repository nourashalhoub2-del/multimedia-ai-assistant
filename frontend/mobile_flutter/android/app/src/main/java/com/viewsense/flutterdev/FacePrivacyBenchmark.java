package com.viewsense.flutterdev;

import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.os.SystemClock;
import android.util.Log;
import com.google.android.gms.tasks.Tasks;
import org.webrtc.VideoFrame;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicBoolean;

/** Debug-only, same-frame paired comparison. EVERY benchmark output is opaque. */
public final class FacePrivacyBenchmark implements AutoCloseable {
    private static volatile String trial;
    private static final AtomicBoolean BUSY=new AtomicBoolean();
    private static final ExecutorService WORK=Executors.newSingleThreadExecutor(r->new Thread(r,"face-benchmark"));
    private static final int[] EDGES={0,800,640,480};
    private final Context context;
    private RemoteFaceDetector engine;
    private volatile boolean closed;
    private String measuredTrial;
    private long[][] totals=new long[4][10];
    FacePrivacyBenchmark(Context context) {this.context=context.getApplicationContext();engine=new RemoteFaceDetector(context);}
    public static void configure(Intent intent,int flags) {
        if((flags&ApplicationInfo.FLAG_DEBUGGABLE)==0 || !intent.hasExtra("privacyBenchmark")) return;
        if(!intent.getBooleanExtra("privacyBenchmark",false)) {trial=null;return;}
        String label=intent.getStringExtra("privacyTrial");
        if(label==null || !java.util.Arrays.asList("latency","frontal","profile","moving","distant","multiple").contains(label)) label="latency";
        trial=label;
    }
    static boolean enabled() {return trial!=null;}
    void offer(VideoFrame frame) {
        String label=trial;
        if(closed || label==null || !BUSY.compareAndSet(false,true)) return;
        VideoFrame.I420Buffer source=null;
        try {
            source=frame.getBuffer().toI420();
            if(source==null) throw new IllegalStateException();
            final VideoFrame.I420Buffer retained=source;
            int rotation=frame.getRotation();
            WORK.execute(()->{
                try {compare(retained,rotation,label);}
                catch(Exception failure) {
                    Log.i("FacePrivacyBench","trial="+label+" sampleRejected=1");
                    if(!(failure instanceof PrivacyFrameGate.Rejection)) {
                        synchronized(this) {
                            engine.close();if(!closed) engine=new RemoteFaceDetector(context);
                        }
                    }
                }
                finally {retained.release();BUSY.set(false);}
            });
        } catch(Exception failure) {
            if(source!=null) source.release();BUSY.set(false);
        }
    }
    private void compare(VideoFrame.I420Buffer source,int rotation,String label) throws Exception {
        if(closed || !label.equals(trial)) return;
        if(!label.equals(measuredTrial)) {totals=new long[4][10];measuredTrial=label;}
        int w=source.getWidth(),h=source.getHeight();
        RemoteFaceDetector.Result[] results=new RemoteFaceDetector.Result[4];
        long[] work=new long[4];
        for(int i=0;i<EDGES.length;i++) {
            if(closed || !label.equals(trial)) return;
            long start=SystemClock.elapsedRealtimeNanos();
            int[] d=DetectorGeometry.dimensions(w,h,EDGES[i]);
            VideoFrame.I420Buffer input=DetectorInput.scaled(source,d[0],d[1]);
            byte[] pixels;
            try {pixels=DetectorInput.pack(input);} finally {input.release();}
            RemoteFaceDetector.Result result=Tasks.await(engine.process(pixels,d[0],d[1],rotation),
                2500,TimeUnit.MILLISECONDS);
            work[i]=SystemClock.elapsedRealtimeNanos()-start;
            int[][] mapped=new int[result.boxes.length][];
            for(int j=0;j<mapped.length;j++) mapped[j]=DetectorGeometry.upright(result.boxes[j],d[0],d[1],w,h,rotation);
            results[i]=new RemoteFaceDetector.Result(mapped,result.inferenceNs);
        }
        if(closed || !label.equals(trial)) return;
        for(int i=0;i<EDGES.length;i++) {
            int[] d=DetectorGeometry.dimensions(w,h,EDGES[i]);
            int matched=DetectorGeometry.matched(results[0].boxes,results[i].boxes);
            long[] t=totals[i];t[0]++;t[1]+=results[0].boxes.length;t[2]+=matched;t[3]+=results[i].boxes.length;
            t[4]+=results[i].inferenceNs;t[5]+=work[i];t[6]+=matched<results[0].boxes.length?1:0;
            t[7]=Math.max(t[7],results[i].inferenceNs);t[8]+=work[i]>PrivacyFrameGate.MAX_FRAME_NS?1:0;
            t[9]+=results[0].boxes.length==0?1:0;
            Log.i("FacePrivacyBench","trial="+label+" edge="+EDGES[i]+" source="+w+"x"+h+" input="+d[0]+"x"+d[1]+
                " samples="+t[0]+" baselineFaces="+t[1]+" matched="+t[2]+" candidateFaces="+t[3]+
                " missFrames="+t[6]+" baselineEmptyFrames="+t[9]+" meanInferenceMs="+(t[4]/1e6/t[0])+
                " meanWorkMs="+(t[5]/1e6/t[0])+" maxInferenceMs="+(t[7]/1e6)+" workOver180="+t[8]);
        }
    }
    @Override public synchronized void close() {closed=true;engine.close();}
}
