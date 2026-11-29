package com.viewsense.flutterdev;

import org.webrtc.VideoFrame;

final class DetectorInput {
    static VideoFrame.I420Buffer scaled(VideoFrame.I420Buffer source,int w,int h) {
        if(source.getWidth()==w && source.getHeight()==h) {source.retain();return source;}
        VideoFrame.Buffer scaled=source.cropAndScale(0,0,source.getWidth(),source.getHeight(),w,h);
        try {return scaled.toI420();} finally {scaled.release();}
    }
    static byte[] pack(VideoFrame.I420Buffer input) {
        int w=input.getWidth(),h=input.getHeight();byte[] pixels=new byte[w*h*3/2];
        Nv21Converter.copy(w,h,input.getDataY(),input.getStrideY(),input.getDataU(),input.getStrideU(),
            input.getDataV(),input.getStrideV(),pixels);
        return pixels;
    }
}
