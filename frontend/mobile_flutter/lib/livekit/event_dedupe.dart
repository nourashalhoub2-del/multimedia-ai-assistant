/// Bounded dedupe for LiveKit data replays (Task 37/52).
class EventDedupe {
  EventDedupe({this.maxSize = 256});

  final int maxSize;
  final Set<String> _keys = {};
  final List<String> _order = [];

  bool accept(String key) {
    if (_keys.contains(key)) return false;
    _keys.add(key);
    _order.add(key);
    while (_order.length > maxSize) {
      final old = _order.removeAt(0);
      _keys.remove(old);
    }
    return true;
  }

  void reset() {
    _keys.clear();
    _order.clear();
  }
}
