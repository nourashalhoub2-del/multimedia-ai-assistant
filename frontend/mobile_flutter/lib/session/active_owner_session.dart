import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';

import 'owner_session.dart';

/// In-memory owner session shared across tabs (Task 31 history UI).
class ActiveOwnerSessionScope extends InheritedNotifier<ValueNotifier<OwnerSession?>> {
  const ActiveOwnerSessionScope({
    required ValueNotifier<OwnerSession?> sessionListenable,
    required super.child,
    super.key,
  }) : super(notifier: sessionListenable);

  static OwnerSession? read(BuildContext context) {
    return context
        .dependOnInheritedWidgetOfExactType<ActiveOwnerSessionScope>()
        ?.notifier
        .value;
  }

  static ValueNotifier<OwnerSession?> writeHandle(BuildContext context) {
    final scope = context.getInheritedWidgetOfExactType<ActiveOwnerSessionScope>();
    assert(scope != null, 'ActiveOwnerSessionScope missing above widget tree.');
    return scope!.notifier;
  }
}
