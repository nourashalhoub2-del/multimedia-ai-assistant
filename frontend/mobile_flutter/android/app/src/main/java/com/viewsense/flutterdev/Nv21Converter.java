package com.viewsense.flutterdev;

import java.nio.ByteBuffer;

/** Stride-aware I420 to NV21; obtain each plane and stride only once. */
final class Nv21Converter {
    static void copy(int w, int h, ByteBuffer y, int sy, ByteBuffer u, int su,
                     ByteBuffer v, int sv, byte[] out) {
        if (w <= 0 || h <= 0 || (w & 1) != 0 || (h & 1) != 0 ||
            out.length != (long) w * h * 3 / 2 || !valid(y, sy, w, h) ||
            !valid(u, su, w/2, h/2) || !valid(v, sv, w/2, h/2))
            throw new IllegalArgumentException("I420 layout");
        int position = y.position();
        try {
            for (int row = 0; row < h; row++) {
                y.position(row * sy); y.get(out, row * w, w);
            }
        } finally { y.position(position); }
        int i = w * h;
        for (int row = 0; row < h/2; row++) {
            int vo = row * sv, uo = row * su;
            for (int col = 0; col < w/2; col++) {
                out[i++] = v.get(vo + col); out[i++] = u.get(uo + col);
            }
        }
    }
    private static boolean valid(ByteBuffer p, int stride, int w, int h) {
        return stride >= w && (long) (h - 1) * stride + w <= p.limit();
    }
}
