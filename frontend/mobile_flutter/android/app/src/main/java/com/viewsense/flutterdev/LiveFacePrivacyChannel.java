package com.viewsense.flutterdev;

import android.os.SystemClock;
import android.util.Log;
import android.content.Context;

import com.cloudwebrtc.webrtc.FlutterWebRTCPlugin;
import com.cloudwebrtc.webrtc.LocalTrack;
import com.cloudwebrtc.webrtc.video.LocalVideoTrack;
import io.flutter.plugin.common.BinaryMessenger;
import io.flutter.plugin.common.MethodChannel;
import java.util.HashMap;
import java.util.Map;

/** Track-scoped guards are NEVER removed from a live track. Closing makes it opaque. */
public final class LiveFacePrivacyChannel {
    private final MethodChannel channel;
    private final Map<String,LiveFaceProcessor> processors=new HashMap<>();
    private long initializationErrors, lastDiagnosticsAt;
    public LiveFacePrivacyChannel(BinaryMessenger messenger, Context context) {
        channel=new MethodChannel(messenger,"viewsense/live_face_privacy");
        channel.setMethodCallHandler((call,result)-> {
            String id=call.argument("trackId");
            if(id==null) { result.error("privacy_args","Track required",null); return; }
            try {
                LiveFaceProcessor processor=processors.get(id);
                switch(call.method) {
                    case "attach":
                        if(processor!=null) throw new IllegalStateException();
                        FlutterWebRTCPlugin plugin=FlutterWebRTCPlugin.sharedSingleton;
                        LocalTrack track=plugin==null ? null : plugin.getLocalTrack(id);
                        if(!(track instanceof LocalVideoTrack)) throw new IllegalStateException();
                        processor=new LiveFaceProcessor(context);
                        try { ((LocalVideoTrack)track).addProcessor(processor); }
                        catch (Exception failure) { processor.close(); throw failure; }
                        processors.put(id,processor);
                        result.success(null); break;
                    case "status":
                        if(processor==null) throw new IllegalStateException();
                        Map<String,Object> status=processor.status();
                        status.put("attachmentInitializationErrors",initializationErrors);
                        long now=SystemClock.elapsedRealtime();
                        if(now-lastDiagnosticsAt>=5000) {
                            lastDiagnosticsAt=now;
                            // Aggregate numbers/state only; no IDs, boxes, pixels or exceptions.
                            Log.i("LiveFacePrivacy",status.toString());
                        }
                        result.success(status); break;
                    case "close":
                        if(processor!=null) { processor.close(); processors.remove(id); }
                        result.success(null); break;
                    default: result.notImplemented();
                }
            } catch(Exception ignored) {
                if("attach".equals(call.method)) initializationErrors++;
                result.error("privacy_unavailable","Video privacy unavailable",null);
            }
        });
    }
    public void close() {
        channel.setMethodCallHandler(null);
        for(LiveFaceProcessor processor:processors.values()) processor.close();
        processors.clear();
    }
}
