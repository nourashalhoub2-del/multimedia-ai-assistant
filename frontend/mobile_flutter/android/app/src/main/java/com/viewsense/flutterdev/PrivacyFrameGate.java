package com.viewsense.flutterdev;

import java.util.function.LongSupplier;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicLongArray;
import java.util.Map;

/** Fail-closed decision shared by the native processor and host privacy tests. */
final class PrivacyFrameGate {
    static final long MAX_FRAME_NS=180000000L;
    interface Work { void run() throws Exception; }
    private long previousTimestamp;
    enum Reason { TIMEOUT, STALE_TIMESTAMP, STALE_FRAME, CONVERSION, PENDING,
        INITIALIZATION, PROCESSING, CLOSED, CANCELLED, BENCHMARK, GEOMETRY }
    static final class Rejection extends Exception {
        final Reason reason;
        Rejection(Reason reason) { this.reason = reason; }
    }
    private final AtomicBoolean closed = new AtomicBoolean();
    private final AtomicLongArray rejected = new AtomicLongArray(Reason.values().length);

    synchronized boolean process(long timestamp, LongSupplier clock, Work work, Runnable shield) {
        return process(timestamp, clock, clock.getAsLong(), work, shield);
    }
    synchronized boolean process(long timestamp, LongSupplier clock, long start, Work work, Runnable shield) {
        boolean success=false;
        try {
            boolean monotonic=timestamp>0 && timestamp>previousTimestamp;
            previousTimestamp=Math.max(previousTimestamp,timestamp);
            if(closed.get()) throw new Rejection(Reason.CLOSED);
            if(!monotonic) throw new Rejection(Reason.STALE_TIMESTAMP);
            work.run();
            if(closed.get()) throw new Rejection(Reason.CANCELLED);
            if(!fresh(start,clock.getAsLong())) throw new Rejection(Reason.STALE_FRAME);
            success=true;
            return true;
        } catch(Exception failure) {
            Reason reason = failure instanceof Rejection ? ((Rejection) failure).reason :
                failure instanceof TimeoutException ? Reason.TIMEOUT : Reason.PROCESSING;
            if (failure instanceof InterruptedException) Thread.currentThread().interrupt();
            rejected.incrementAndGet(reason.ordinal());
            return false;
        } finally {
            if(!success) shield.run();
        }
    }
    static boolean fresh(long start,long now) { return now>=start && now-start<=MAX_FRAME_NS; }
    void close() { closed.set(true); }
    boolean isClosed() { return closed.get(); }
    void addCounters(Map<String,Object> data) {
        for (Reason reason : Reason.values()) data.put(reason.name(), rejected.get(reason.ordinal()));
    }
}
