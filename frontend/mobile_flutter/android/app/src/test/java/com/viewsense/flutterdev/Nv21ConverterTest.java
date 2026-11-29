package com.viewsense.flutterdev;

import java.nio.ByteBuffer;
import java.util.Random;
import org.junit.Test;
import static org.junit.Assert.*;

public class Nv21ConverterTest {
    @Test public void matchesReferenceForPaddedDirectPlanesAndAllByteValues() {
        Random random = new Random(71);
        for (int w : new int[]{2, 4, 32, 960}) for (int h : new int[]{2, 6}) {
            int sy=w+7, su=w/2+3, sv=w/2+9;
            ByteBuffer y=plane(sy*h,random),u=plane(su*h/2,random),v=plane(sv*h/2,random);
            byte[] expected=new byte[w*h*3/2], actual=new byte[expected.length];
            int i=0;
            for(int row=0;row<h;row++) for(int col=0;col<w;col++) expected[i++]=y.get(row*sy+col);
            for(int row=0;row<h/2;row++) for(int col=0;col<w/2;col++) {
                expected[i++]=v.get(row*sv+col); expected[i++]=u.get(row*su+col);
            }
            y.position(1); u.position(1); v.position(1);
            Nv21Converter.copy(w,h,y,sy,u,su,v,sv,actual);
            assertArrayEquals(expected,actual);
            assertEquals(1,y.position()); assertEquals(1,u.position()); assertEquals(1,v.position());
            Nv21Converter.copy(w,h,y,sy,u,su,v,sv,actual);
            assertArrayEquals(expected,actual); // Same storage safely reused after completion.
        }
    }
    private static ByteBuffer plane(int n,Random random) {
        ByteBuffer p=ByteBuffer.allocateDirect(n);
        for(int i=0;i<n;i++) p.put(i,(byte)random.nextInt(256));
        return p;
    }
    @Test public void rejectsOddDimensionsShortPlanesAndInvalidStrides() {
        ByteBuffer p=ByteBuffer.allocate(16);
        assertThrows(IllegalArgumentException.class,()->Nv21Converter.copy(3,2,p,4,p,2,p,2,new byte[9]));
        assertThrows(IllegalArgumentException.class,()->Nv21Converter.copy(4,4,p,3,p,2,p,2,new byte[24]));
        assertThrows(IllegalArgumentException.class,()->Nv21Converter.copy(4,4,p,5,p,2,p,2,new byte[24]));
        assertThrows(IllegalArgumentException.class,()->Nv21Converter.copy(4,4,p,4,p,2,p,2,new byte[23]));
    }
}
