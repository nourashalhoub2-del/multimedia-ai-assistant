import 'dart:async';

import '../session/owner_session.dart';
import 'live_detections.dart';
import 'session_data_client.dart';
import '../diagnostics/warning_diagnostics.dart';

typedef ProactiveAlertFetcher = Future<ProactiveAlertBatch> Function(
  OwnerSession session, {
  int afterSequence,
});

class ProactiveAlertPoller {
  ProactiveAlertPoller(
    this._fetch,
    this._onAlerts, {
    Duration interval = const Duration(seconds: 2),
    PeriodicSchedule? schedule,
  }) : assert(interval >= const Duration(seconds: 2)),
       _interval = interval,
       _schedule =
           schedule ??
           ((duration, callback) => _AlertTimerHandle(duration, callback));

  final ProactiveAlertFetcher _fetch;
  final void Function(List<ProactiveAlert> alerts) _onAlerts;
  final Duration _interval;
  final PeriodicSchedule _schedule;
  PollingHandle? _handle;
  OwnerSession? _session;
  int _generation = 0;
  int _afterSequence = 0;
  bool _inFlight = false;

  void start(OwnerSession session) {
    stop();
    _session = session;
    _afterSequence = 0;
    final generation = ++_generation;
    _handle = _schedule(_interval, () => unawaited(_poll(generation)));
    unawaited(_poll(generation));
  }

  void stop() {
    _generation += 1;
    _handle?.cancel();
    _handle = null;
    _session = null;
    _inFlight = false;
  }

  Future<void> _poll(int generation) async {
    final session = _session;
    if (session == null || generation != _generation || _inFlight) return;
    _inFlight = true;
    try {
      final batch = await _fetch(session, afterSequence: _afterSequence);
      if (generation == _generation && _session != null) {
        _afterSequence = batch.nextSequence;
        warningDiagnostic('poll events=${batch.alerts.length} enabled=${batch.enabled} cursor=$_afterSequence');
        if (batch.enabled && batch.alerts.isNotEmpty) _onAlerts(batch.alerts);
      }
    } on Object catch (error) {
      warningDiagnostic('poll_failed ${error.runtimeType}');
      // A warning poll failure must not interrupt the camera session.
    } finally {
      if (generation == _generation) _inFlight = false;
    }
  }
}

class _AlertTimerHandle implements PollingHandle {
  _AlertTimerHandle(Duration interval, void Function() callback)
    : _timer = Timer.periodic(interval, (_) => callback());

  final Timer _timer;

  @override
  void cancel() => _timer.cancel();
}
