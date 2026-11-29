package com.viewsense.flutterdev;

import org.junit.Test;
import static org.junit.Assert.*;
import java.util.concurrent.atomic.AtomicInteger;

public class DetectorSlotTest {
    @Test public void sessionCloseAbortsHungWorkerBeforeWaitingForCompletion() throws Exception {
        AtomicInteger aborts=new AtomicInteger();
        DetectorSlot<Engine> slot=new DetectorSlot<>(Engine::new,engine->aborts.incrementAndGet());
        Object owner=new Object(); DetectorSlot.Lease<Engine> hung=slot.acquire(owner,12);
        slot.closeOwner(owner); assertEquals(1,aborts.get()); assertTrue(hung.cancelled);
        // Remote Binder death completes the old task; old results cannot retire its successor.
        slot.release(hung,true);
        DetectorSlot.Lease<Engine> next=slot.acquire(new Object(),12);
        slot.release(hung,true); assertEquals(0,next.engine.closes);
        slot.release(next,true);
    }
    private static final class Engine implements AutoCloseable {
        int closes;
        public void close() { closes++; }
    }
    @Test public void timeoutKeepsInputExclusiveUntilCompletionThenRecovers() throws Exception {
        DetectorSlot<Engine> slot=new DetectorSlot<>(Engine::new);
        Object owner=new Object();
        DetectorSlot.Lease<Engine> first=slot.acquire(owner,12);
        first.pixels[0]=71;
        // Await timeout does not release the lease or let another frame overwrite input.
        assertEquals(PrivacyFrameGate.Reason.PENDING,
            assertThrows(PrivacyFrameGate.Rejection.class,()->slot.acquire(owner,12)).reason);
        assertEquals(71,first.pixels[0]);
        slot.release(first,false); // Native completion, late result discarded.
        DetectorSlot.Lease<Engine> next=slot.acquire(owner,12);
        assertSame(first.engine,next.engine); assertSame(first.pixels,next.pixels);
        slot.release(first,true); // Duplicate/late callbacks cannot retire a newer lease.
        assertEquals(0,next.engine.closes);
        slot.release(next,false); slot.closeOwner(owner);
        assertEquals(1,next.engine.closes);
    }
    @Test public void restartDuringPendingWorkIsBoundedAndRetiresAfterCompletion() throws Exception {
        AtomicInteger engines=new AtomicInteger();
        DetectorSlot<Engine> slot=new DetectorSlot<>(()->{engines.incrementAndGet();return new Engine();});
        Object old=new Object(), fresh=new Object();
        DetectorSlot.Lease<Engine> pending=slot.acquire(old,12);
        slot.closeOwner(old); assertTrue(pending.cancelled); assertEquals(0,pending.engine.closes);
        for(int i=0;i<100;i++) assertThrows(PrivacyFrameGate.Rejection.class,()->slot.acquire(fresh,12));
        assertEquals(1,engines.get());
        slot.release(pending,false); assertEquals(1,pending.engine.closes);
        DetectorSlot.Lease<Engine> next=slot.acquire(fresh,12);
        assertNotSame(pending.engine,next.engine); assertEquals(2,engines.get());
        slot.closeOwner(old); assertFalse(next.cancelled);
        slot.release(next,false); slot.closeOwner(fresh);
    }
    @Test public void repeatedSessionsAndProcessingFailuresReleaseEngines() throws Exception {
        DetectorSlot<Engine> slot=new DetectorSlot<>(Engine::new);
        for(int i=0;i<100;i++) {
            Object owner=new Object(); DetectorSlot.Lease<Engine> lease=slot.acquire(owner,12);
            slot.release(lease,i%2==0); slot.closeOwner(owner); slot.closeOwner(owner);
            assertEquals(1,lease.engine.closes);
        }
    }
    @Test public void initializationFailureCanRetryWithoutLeakingSlot() throws Exception {
        AtomicInteger attempts=new AtomicInteger();
        DetectorSlot<Engine> slot=new DetectorSlot<>(()->{
            if(attempts.incrementAndGet()==1) throw new IllegalStateException();
            return new Engine();
        });
        Object owner=new Object();
        assertEquals(PrivacyFrameGate.Reason.INITIALIZATION,
            assertThrows(PrivacyFrameGate.Rejection.class,()->slot.acquire(owner,12)).reason);
        DetectorSlot.Lease<Engine> lease=slot.acquire(owner,12);
        slot.closeOwner(owner); slot.release(lease,false);
        assertEquals(1,lease.engine.closes);
    }
}
