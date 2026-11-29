package com.viewsense.flutterdev;

import org.junit.Test;
import static org.junit.Assert.*;

public class DetectorGeometryTest {
    @Test public void dimensionsPreserveAspectWithoutUpscalingAndStayEven() {
        assertArrayEquals(new int[]{640,480},DetectorGeometry.dimensions(960,720,640));
        assertArrayEquals(new int[]{480,640},DetectorGeometry.dimensions(720,960,640));
        assertArrayEquals(new int[]{320,240},DetectorGeometry.dimensions(320,240,640));
        assertArrayEquals(new int[]{640,360},DetectorGeometry.dimensions(960,540,640));
        assertArrayEquals(new int[]{960,720},DetectorGeometry.dimensions(960,720,0));
        assertEquals(0,DetectorGeometry.ACCEPTED_MAX_EDGE); // Coverage acceptance is a release gate.
    }
    @Test public void allRotationsScaleBeforePaddingAndMatchOriginalGeometry() {
        for(int rotation:new int[]{0,90,180,270}) {
            int[] b={100,80,200,180};
            assertArrayEquals(FaceMaskGeometry.padded(200,160,400,360,960,720,rotation),
                DetectorGeometry.padded(b,480,360,960,720,rotation));
        }
    }
    @Test public void fractionalScalingRoundsOutwardsAndUsesRotatedAxes() {
        assertArrayEquals(new int[]{1,1,5,5},DetectorGeometry.upright(new int[]{1,1,3,3},640,480,960,720,0));
        int[] b=DetectorGeometry.upright(new int[]{1,1,3,3},640,358,960,540,90);
        assertArrayEquals(new int[]{1,1,5,5},b);
        assertThrows(IllegalArgumentException.class,()->DetectorGeometry.upright(new int[]{0,0,10,10},640,480,960,720,45));
    }
    @Test public void multipleAndMovingFacesCannotShareOneCoverageMatch() {
        int[][] baseline={{10,10,110,110},{200,10,300,110}};
        assertEquals(2,DetectorGeometry.matched(baseline,new int[][]{{15,10,115,110},{205,10,305,110}}));
        assertEquals(1,DetectorGeometry.matched(baseline,new int[][]{{15,10,115,110}}));
        assertEquals(1,DetectorGeometry.matched(new int[][]{baseline[0],baseline[0]},new int[][]{baseline[0]}));
        assertEquals(0,DetectorGeometry.matched(baseline,new int[0][]));
    }
}
