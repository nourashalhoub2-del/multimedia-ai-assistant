package com.viewsense.flutterdev;

/** Detector coordinates are upright; scale outwards before inverse rotation/padding. */
final class DetectorGeometry {
    // Reduced inference stays disabled until physical coverage acceptance.
    static final int ACCEPTED_MAX_EDGE = 0;
    static int[] dimensions(int w, int h, int edge) {
        if(w<=0 || h<=0 || (w&1)!=0 || (h&1)!=0 || edge<0 || (edge!=0 && edge<2))
            throw new IllegalArgumentException("dimensions");
        if(edge==0 || Math.max(w,h)<=edge) return new int[]{w,h};
        double ratio=(double)edge/Math.max(w,h);
        return new int[]{Math.max(2,((int)(w*ratio))&~1), Math.max(2,((int)(h*ratio))&~1)};
    }
    static int[] upright(int[] b,int dw,int dh,int w,int h,int rotation) {
        if(b.length!=4 || b[2]<=b[0] || b[3]<=b[1] || dw<=0 || dh<=0 || w<=0 || h<=0 ||
            (rotation!=0 && rotation!=90 && rotation!=180 && rotation!=270))
            throw new IllegalArgumentException("box");
        double sx=(double)(rotation%180==0?w:h)/(rotation%180==0?dw:dh);
        double sy=(double)(rotation%180==0?h:w)/(rotation%180==0?dh:dw);
        return new int[]{(int)Math.floor(b[0]*sx),(int)Math.floor(b[1]*sy),
            (int)Math.ceil(b[2]*sx),(int)Math.ceil(b[3]*sy)};
    }
    static int[] padded(int[] b,int dw,int dh,int w,int h,int rotation) {
        int[] full=upright(b,dw,dh,w,h,rotation);
        return FaceMaskGeometry.padded(full[0],full[1],full[2],full[3],w,h,rotation);
    }
    // One-to-one overlap comparison, aggregate only; baseline is not ground truth.
    static int matched(int[][] baseline,int[][] candidate) {
        boolean[] used=new boolean[candidate.length]; int matches=0;
        for(int[] a:baseline) {
            int best=-1; double score=0.5;
            for(int i=0;i<candidate.length;i++) if(!used[i]) {
                int[] b=candidate[i];
                double intersection=(double)Math.max(0,Math.min(a[2],b[2])-Math.max(a[0],b[0]))*
                    Math.max(0,Math.min(a[3],b[3])-Math.max(a[1],b[1]));
                double union=(double)(a[2]-a[0])*(a[3]-a[1])+(double)(b[2]-b[0])*(b[3]-b[1])-intersection;
                double iou=union<=0?0:intersection/union;
                if(iou>=score) {score=iou;best=i;}
            }
            if(best>=0) {used[best]=true;matches++;}
        }
        return matches;
    }
}
