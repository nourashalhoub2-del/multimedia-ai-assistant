package com.viewsense.flutterdev;

import org.junit.Test;
import static org.junit.Assert.*;
import java.util.Arrays;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicLong;
import java.util.concurrent.atomic.AtomicReference;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

public class PrivacyFrameGateTest {
    @Test public void benchmarkNeverAuthorizesPixelsEvenAfterSuccessfulDetection() {
        PrivacyFrameGate gate=new PrivacyFrameGate();byte[] pixels={99};
        assertFalse(gate.process(1,()->0,()->{
            pixels[0]=71;
            throw new PrivacyFrameGate.Rejection(PrivacyFrameGate.Reason.BENCHMARK);
        },()->pixels[0]=16));
        assertEquals(16,pixels[0]);
        Map<String,Object> counters=new HashMap<>();gate.addCounters(counters);
        assertEquals(1L,counters.get("BENCHMARK"));
    }
    @Test public void rejectionCountersAndFreshFrameRecovery() {
        PrivacyFrameGate gate=new PrivacyFrameGate();
        long timestamp=1;
        for(PrivacyFrameGate.Reason reason:PrivacyFrameGate.Reason.values()) {
            assertFalse(gate.process(timestamp++,()->0,()->{throw new PrivacyFrameGate.Rejection(reason);},()->{}));
        }
        assertFalse(gate.process(timestamp++,()->0,()->{throw new TimeoutException();},()->{}));
        assertTrue(gate.process(timestamp,()->0,()->{},()->fail("fresh frame")));
        Map<String,Object> counters=new HashMap<>(); gate.addCounters(counters);
        assertEquals(2L,counters.get("TIMEOUT"));
        for(PrivacyFrameGate.Reason reason:PrivacyFrameGate.Reason.values())
            if(reason!=PrivacyFrameGate.Reason.TIMEOUT) assertEquals(1L,counters.get(reason.name()));
    }
    @Test public void cancelDoesNotBlockAndInFlightFrameBecomesOpaque() throws Exception {
        PrivacyFrameGate gate=new PrivacyFrameGate();
        CountDownLatch entered=new CountDownLatch(1), resume=new CountDownLatch(1);
        byte[] pixels={1};
        AtomicReference<Throwable> failure=new AtomicReference<>();
        Thread capture=new Thread(()->{
            try {
                assertFalse(gate.process(1,()->0,()->{
                    entered.countDown(); assertTrue(resume.await(2,TimeUnit.SECONDS)); pixels[0]=99;
                },()->pixels[0]=16));
            } catch(Throwable error) { failure.set(error); }
        });
        capture.start(); assertTrue(entered.await(2,TimeUnit.SECONDS));
        gate.close(); assertTrue(gate.isClosed()); resume.countDown(); capture.join(2000);
        assertFalse(capture.isAlive()); assertNull(failure.get()); assertEquals(16,pixels[0]);
    }
    @Test public void freshDetectionPassesOnlyItsOwnFrame() {
        PrivacyFrameGate gate=new PrivacyFrameGate();
        int[] calls={0,0};
        assertTrue(gate.process(1,()->0,()->calls[0]++,()->calls[1]++));
        assertEquals(1,calls[0]); assertEquals(0,calls[1]);
        assertFalse(gate.process(1,()->0,()->calls[0]++,()->calls[1]++));
        assertFalse(gate.process(0,()->0,()->calls[0]++,()->calls[1]++));
        assertEquals(1,calls[0]); assertEquals(2,calls[1]);
    }
    @Test public void partialProcessingAndTimeoutNeverReturnPrivatePixels() {
        for(Exception failure:new Exception[]{new TimeoutException(),new IllegalStateException(),new IllegalArgumentException()}) {
            PrivacyFrameGate gate=new PrivacyFrameGate();
            byte[] pixels={1,2,3,4};
            assertFalse(gate.process(1,()->0,()->{ pixels[0]=99; throw failure; },()->Arrays.fill(pixels,(byte)16)));
            assertArrayEquals(new byte[]{16,16,16,16},pixels);
        }
    }
    @Test public void lateResultAndCloseRemainOpaque() {
        PrivacyFrameGate gate=new PrivacyFrameGate(); AtomicLong clock=new AtomicLong();
        int[] shields={0};
        assertFalse(gate.process(1,clock::get,()->clock.set(180000001),()->shields[0]++));
        gate.close();
        assertFalse(gate.process(2,()->0,()->fail("closed detector must not run"),()->shields[0]++));
        assertEquals(2,shields[0]);
    }
}
