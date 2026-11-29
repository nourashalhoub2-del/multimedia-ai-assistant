package com.viewsense.flutterdev;

/** One engine/input/outstanding request across all track generations. */
final class DetectorSlot<E extends AutoCloseable> {
    interface Factory<E> { E create() throws Exception; }
    static final class Lease<E> {
        final Object owner;
        final E engine;
        final byte[] pixels;
        volatile boolean cancelled;
        boolean retire;
        Lease(Object owner, E engine, byte[] pixels) {
            this.owner = owner; this.engine = engine; this.pixels = pixels;
        }
    }
    private final Factory<E> factory;
    private final java.util.function.Consumer<E> abort;
    private E engine;
    private Object lastOwner;
    private byte[] pixels;
    private Lease<E> active;
    DetectorSlot(Factory<E> factory) { this(factory, engine -> {}); }
    DetectorSlot(Factory<E> factory, java.util.function.Consumer<E> abort) {
        this.factory = factory; this.abort = abort;
    }

    synchronized Lease<E> acquire(Object owner, int bytes) throws PrivacyFrameGate.Rejection {
        if (active != null) throw new PrivacyFrameGate.Rejection(PrivacyFrameGate.Reason.PENDING);
        if (engine == null) {
            try { engine = factory.create(); }
            catch (Exception failure) {
                throw new PrivacyFrameGate.Rejection(PrivacyFrameGate.Reason.INITIALIZATION);
            }
        }
        if (pixels == null || pixels.length != bytes) pixels = new byte[bytes];
        lastOwner = owner;
        active = new Lease<>(owner, engine, pixels);
        return active;
    }
    // Called only after native completion, or if no request was submitted.
    synchronized void release(Lease<E> lease, boolean retire) {
        if (active != lease) return;
        active = null;
        if (retire || lease.retire) retireEngine();
    }
    synchronized void closeOwner(Object owner) {
        if (active != null && active.owner == owner) {
            active.cancelled = true;
            active.retire = true; // Completion owns cleanup; never close during inference.
            abort.accept(active.engine);
        } else if (active == null && lastOwner == owner) retireEngine();
    }
    private void retireEngine() {
        E old = engine;
        engine = null; pixels = null; lastOwner = null;
        if (old != null) {
            try { old.close(); } catch (Exception ignored) { /* Never reused. */ }
        }
    }
}
