package com.viewsense.flutterdev;

import android.content.*;
import android.os.*;
import java.io.OutputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;
import com.google.android.gms.tasks.Task;
import com.google.android.gms.tasks.Tasks;

/** One bounded Binder worker. Watchdog process death unblocks even hung native calls. */
final class RemoteFaceDetector implements AutoCloseable {
    static final class Result {
        final int[][] boxes; final long inferenceNs;
        Result(int[][] boxes,long inferenceNs) {this.boxes=boxes;this.inferenceNs=inferenceNs;}
    }
    private static ExecutorService worker(String name) {
        return new ThreadPoolExecutor(1,1,0,TimeUnit.MILLISECONDS,new ArrayBlockingQueue<>(2),
            r->new Thread(r,name),new ThreadPoolExecutor.AbortPolicy());
    }
    private static final ExecutorService IO=worker("face-private-ipc");
    private static final ExecutorService WRITER=worker("face-private-pipe");
    private static final AtomicLong EPOCH=new AtomicLong();
    private final long session=EPOCH.incrementAndGet();
    private final Context context;
    private volatile IBinder remote;
    private volatile int remotePid;
    private volatile boolean closed,dead;
    private boolean bound;
    private final ServiceConnection connection=new ServiceConnection() {
        public void onServiceConnected(ComponentName name,IBinder binder) {
            if(closed) return;
            try { IO.execute(()->{
                if(closed) return;
                Parcel request=Parcel.obtain(),response=Parcel.obtain();
                try {
                    request.writeInterfaceToken(FaceDetectorService.TOKEN);
                    if(!binder.transact(FaceDetectorService.PID,request,response,0)) throw new RemoteException();
                    int pid=response.readInt();
                    if(pid<=0 || pid==android.os.Process.myPid()) throw new RemoteException();
                    remotePid=pid;remote=binder;dead=false;
                    if(closed) abort();
                } catch(Exception failure) {dead=true;}
                finally {request.recycle();response.recycle();}
            }); } catch(java.util.concurrent.RejectedExecutionException rejected) {dead=true;}
        }
        public void onServiceDisconnected(ComponentName name) {remote=null;dead=true;}
        public void onBindingDied(ComponentName name) {remote=null;dead=true;}
        public void onNullBinding(ComponentName name) {remote=null;dead=true;}
    };
    RemoteFaceDetector(Context context) {
        this.context=context.getApplicationContext();
        bound=this.context.bindService(new Intent(this.context,FaceDetectorService.class),connection,Context.BIND_AUTO_CREATE);
        if(!bound) throw new IllegalStateException("Detector unavailable");
    }
    Task<Result> process(byte[] pixels,int w,int h,int rotation) throws PrivacyFrameGate.Rejection {
        if(closed || dead) throw new IllegalStateException("Detector closed");
        IBinder binder=remote;
        if(binder==null) throw new PrivacyFrameGate.Rejection(PrivacyFrameGate.Reason.INITIALIZATION);
        return Tasks.call(IO,()->{
            if(closed) throw new IllegalStateException("Cancelled");
            ParcelFileDescriptor[] pipes=ParcelFileDescriptor.createPipe();
            Parcel request=Parcel.obtain(),response=Parcel.obtain();
            try {
                request.writeInterfaceToken(FaceDetectorService.TOKEN);request.writeLong(session);
                request.writeInt(w);request.writeInt(h);request.writeInt(rotation);
                request.writeParcelable(pipes[0],0);
                WRITER.execute(()->{
                    try(OutputStream out=new ParcelFileDescriptor.AutoCloseOutputStream(pipes[1])) {out.write(pixels);}
                    catch(java.io.IOException ignored) { /* Reader rejection/death fails the request. */ }
                });
                if(!binder.transact(FaceDetectorService.DETECT,request,response,0)) throw new RemoteException();
                int status=response.readInt();
                if(status!=0 || closed) throw new IllegalStateException("Detector rejected");
                long elapsed=response.readLong();int count=response.readInt();
                if(count<0 || count>1000) throw new IllegalStateException("Invalid response");
                int[][] boxes=new int[count][4];
                for(int[] box:boxes) for(int i=0;i<4;i++) box[i]=response.readInt();
                return new Result(boxes,elapsed);
            } catch(Exception failure) {
                android.util.Log.i("FacePrivacyWorker","ipcFailures=1");
                throw failure;
            } finally {
                request.recycle();response.recycle();
                try {pipes[0].close();} finally {pipes[1].close();}
            }
        });
    }
    // Oneway abort reaches another Binder thread even while inference is blocked.
    void abort() {
        IBinder binder=remote;
        int pid=remotePid;
        // Same-UID process kill works even if every remote Java/Binder thread hangs.
        if(pid>0 && binder!=null && binder.isBinderAlive()) {
            android.os.Process.killProcess(pid);
            return;
        }
        if(binder!=null) {
            Parcel request=Parcel.obtain();
            try {
                request.writeInterfaceToken(FaceDetectorService.TOKEN);request.writeLong(session);
                binder.transact(FaceDetectorService.STOP,request,null,IBinder.FLAG_ONEWAY);
            } catch(RemoteException ignored) { } finally {request.recycle();}
        }
    }
    @Override public void close() {
        if(closed) return;
        closed=true;abort();remote=null;
        if(bound) {context.unbindService(connection);bound=false;}
    }
}
