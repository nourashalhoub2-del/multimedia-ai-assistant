package com.viewsense.flutterdev;

import java.nio.ByteBuffer;

/** Integer geometry in the original, unmirrored I420 buffer coordinate space. */
final class FaceMaskGeometry {
    static int[] padded(int l, int t, int r, int b, int width, int height, int rotation) {
        int left, top, right, bottom;
        switch (rotation) {
            case 0: left=l; top=t; right=r; bottom=b; break;
            case 90: left=t; top=height-r; right=b; bottom=height-l; break;
            case 180: left=width-r; top=height-b; right=width-l; bottom=height-t; break;
            case 270: left=width-b; top=l; right=width-t; bottom=r; break;
            default: throw new IllegalArgumentException("rotation");
        }
        if (right <= left || bottom <= top) throw new IllegalArgumentException("bounds");
        int px = (int)Math.ceil((right-left)*0.4), py=(int)Math.ceil((bottom-top)*0.4);
        left=Math.max(0,left-px); top=Math.max(0,top-py);
        right=Math.min(width,right+px); bottom=Math.min(height,bottom+py);
        if (right <= left || bottom <= top) throw new IllegalArgumentException("bounds");
        return new int[]{left,top,right,bottom};
    }

    /** Reduce the whole padded rectangle to at most 2x2 constant blocks. */
    static void pixelate(ByteBuffer plane, int stride, int l, int t, int r, int b) {
        int stepX=Math.max(1,(r-l+1)/2), stepY=Math.max(1,(b-t+1)/2);
        for (int y=t; y<b; y+=stepY) for (int x=l; x<r; x+=stepX) {
            int endX=Math.min(r,x+stepX), endY=Math.min(b,y+stepY);
            long sum=0; int count=0;
            for (int yy=y; yy<endY; yy++) for(int xx=x; xx<endX; xx++) {
                sum+=plane.get(yy*stride+xx)&255; count++;
            }
            byte value=(byte)(sum/count);
            for (int yy=y; yy<endY; yy++) for(int xx=x; xx<endX; xx++) plane.put(yy*stride+xx,value);
        }
    }
}
