package com.viewsense.flutterdev;

import org.junit.Test;
import static org.junit.Assert.*;
import java.nio.ByteBuffer;

public class FaceMaskGeometryTest {
    @Test public void inverseRotationAndPaddingMatchRawCoordinates() {
        int[] expected={60,40,240,220};
        assertArrayEquals(expected,FaceMaskGeometry.padded(100,80,200,180,960,540,0));
        assertArrayEquals(expected,FaceMaskGeometry.padded(360,100,460,200,960,540,90));
        assertArrayEquals(expected,FaceMaskGeometry.padded(760,360,860,460,960,540,180));
        assertArrayEquals(expected,FaceMaskGeometry.padded(80,760,180,860,960,540,270));
    }
    @Test public void paddingClampsAtEdges() {
        assertArrayEquals(new int[]{0,0,140,140},FaceMaskGeometry.padded(0,0,100,100,960,540,0));
        assertArrayEquals(new int[]{820,400,960,540},FaceMaskGeometry.padded(860,440,960,540,960,540,0));
    }
    @Test public void multipleMovingFacesAreIndependentPerFrame() {
        int[] a=FaceMaskGeometry.padded(100,100,200,200,960,540,0);
        int[] b=FaceMaskGeometry.padded(700,300,800,400,960,540,0);
        int[] moved=FaceMaskGeometry.padded(120,110,220,210,960,540,0);
        assertTrue(a[2]<b[0]); assertEquals(a[0]+20,moved[0]); assertEquals(a[1]+10,moved[1]);
    }
    @Test public void pixelationDestroysDetailInsideAllRectanglesAndRespectsStride() {
        ByteBuffer pixels=ByteBuffer.allocate(12*8);
        for(int i=0;i<pixels.capacity();i++) pixels.put(i,(byte)i);
        byte[] original=pixels.array().clone();
        FaceMaskGeometry.pixelate(pixels,12,0,0,4,4);
        FaceMaskGeometry.pixelate(pixels,12,4,4,8,8);
        assertEquals(pixels.get(0),pixels.get(1)); assertEquals(pixels.get(0),pixels.get(12));
        assertEquals(pixels.get(4*12+4),pixels.get(5*12+5));
        assertNotEquals(original[0],pixels.get(0));
        assertEquals(original[9],pixels.get(9)); // Stride padding/non-face region intact.
        assertEquals(original[4],pixels.get(4));
    }
    @Test public void invalidGeometryIsRejected() {
        assertThrows(IllegalArgumentException.class,()->FaceMaskGeometry.padded(0,0,0,10,960,540,0));
        assertThrows(IllegalArgumentException.class,()->FaceMaskGeometry.padded(0,0,10,10,960,540,45));
    }
    @Test public void staleOrClockReversedResultsAreRejected() {
        assertTrue(PrivacyFrameGate.fresh(100,180000100));
        assertFalse(PrivacyFrameGate.fresh(100,180000101));
        assertFalse(PrivacyFrameGate.fresh(100,99));
    }
}
