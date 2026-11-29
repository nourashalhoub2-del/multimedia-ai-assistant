package com.viewsense.flutterdev;

import android.app.Service;
import android.content.Intent;
import android.os.*;
import java.io.InputStream;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import com.google.android.gms.tasks.Tasks;
import com.google.mlkit.vision.common.InputImage;
import com.google.mlkit.vision.face.*;

/** Private killable ML Kit process. No network, storage, or exported API. */
public final class FaceDetectorService extends Service {
    static final int DETECT=IBinder.FIRST_CALL_TRANSACTION, STOP=DETECT+1, PID=DETECT+2;
    static final String TOKEN="com.viewsense.flutterdev.FaceDetectorService";
    private final AtomicBoolean busy=new AtomicBoolean();
    private final Handler watchdog=new Handler(Looper.getMainLooper());
    private volatile long owner;
    private FaceDetector detector;
    private byte[] input;
    private final Binder binder=new Binder() {
        @Override protected boolean onTransact(int code,Parcel data,Parcel reply,int flags) throws RemoteException {
            if(code==INTERFACE_TRANSACTION) {reply.writeString(TOKEN);return true;}
            if(code==PID) {data.enforceInterface(TOKEN);reply.writeInt(android.os.Process.myPid());return true;}
            if(code!=DETECT && code!=STOP) return super.onTransact(code,data,reply,flags);
            data.enforceInterface(TOKEN);
            long session=data.readLong();
            if(code==STOP) {
                if(owner==session) android.os.Process.killProcess(android.os.Process.myPid());
                return true;
            }
            if(!busy.compareAndSet(false,true)) {reply.writeInt(2);return true;}
            owner=session;
            Runnable kill=()->android.os.Process.killProcess(android.os.Process.myPid());
            watchdog.postDelayed(kill,2000);
            ParcelFileDescriptor pipe=null; boolean succeeded=false;
            String stage="READ";
            try {
                int w=data.readInt(),h=data.readInt(),rotation=data.readInt();
                pipe=data.readParcelable(ParcelFileDescriptor.class.getClassLoader());
                long bytes=(long)w*h*3/2;
                if(pipe==null || w<=0 || h<=0 || bytes>16*1024*1024) throw new IllegalArgumentException();
                if(input==null || input.length!=(int)bytes) input=new byte[(int)bytes];
                try(InputStream stream=new ParcelFileDescriptor.AutoCloseInputStream(pipe)) {
                    int offset=0;
                    while(offset<input.length) {
                        int read=stream.read(input,offset,input.length-offset);
                        if(read<0) throw new java.io.EOFException();
                        offset+=read;
                    }
                }
                pipe=null;
                stage="INITIALIZATION";
                if(detector==null) {
                    // ML Kit's manifest InitProvider runs only in the default app process.
                    com.google.mlkit.common.MlKit.initialize(getApplicationContext());
                    detector=FaceDetection.getClient(new FaceDetectorOptions.Builder()
                    .setPerformanceMode(FaceDetectorOptions.PERFORMANCE_MODE_FAST)
                    .setLandmarkMode(FaceDetectorOptions.LANDMARK_MODE_NONE)
                    .setClassificationMode(FaceDetectorOptions.CLASSIFICATION_MODE_NONE)
                    .setContourMode(FaceDetectorOptions.CONTOUR_MODE_NONE)
                    .setMinFaceSize(0.05f).enableTracking().build());
                }
                long start=SystemClock.elapsedRealtimeNanos();
                stage="DETECTION";
                List<Face> faces=Tasks.await(detector.process(InputImage.fromByteArray(input,w,h,rotation,
                    InputImage.IMAGE_FORMAT_NV21)),1900,TimeUnit.MILLISECONDS);
                long elapsed=SystemClock.elapsedRealtimeNanos()-start;
                stage="RESPONSE";
                reply.writeInt(0);reply.writeLong(elapsed);reply.writeInt(faces.size());
                for(Face f:faces) {
                    android.graphics.Rect b=f.getBoundingBox();
                    reply.writeInt(b.left);reply.writeInt(b.top);reply.writeInt(b.right);reply.writeInt(b.bottom);
                }
                succeeded=true;
            } catch(Exception failure) {
                android.util.Log.i("FacePrivacyWorker","serviceFailures=1 stage="+stage);
                // Reset parcel so a partially written response can never authorize output.
                reply.setDataSize(0);reply.setDataPosition(0);reply.writeInt(1);
                // Failed/unfinished native work is never retained in a reusable worker.
                watchdog.post(kill);
            } finally {
                if(pipe!=null) try {pipe.close();} catch(java.io.IOException ignored) {}
                // Failed native tasks keep their private input until process death.
                if(succeeded) {watchdog.removeCallbacks(kill);busy.set(false);}
            }
            return true;
        }
    };
    @Override public IBinder onBind(Intent intent) {return binder;}
    @Override public void onDestroy() {
        // This process contains only the private detector; kill also releases hung native work.
        android.os.Process.killProcess(android.os.Process.myPid());
    }
}
