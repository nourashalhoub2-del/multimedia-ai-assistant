import 'package:flutter/material.dart';

import '../camera/local_camera.dart';
import '../l10n/app_localizations.dart';
import '../screens/camera_screen.dart';
import '../screens/history_screen.dart';
import '../screens/help_screen.dart';
import '../screens/settings_screen.dart';
import '../livekit/livekit_publisher.dart';
import '../session/active_owner_session.dart';
import '../session/owner_session.dart';
import '../settings/app_preferences.dart';
import '../settings/session_permissions.dart';
import '../speech/answer_playback.dart';
import '../widgets/assist_controls.dart';

enum AppTab { assist, history, settings }

/// Bottom-tab shell. Tab order and labels mirror the Expo app.
class AppShell extends StatefulWidget {
  const AppShell({
    super.key,
    this.cameraGateway,
    this.sessionGateway,
    this.preferences,
    this.permissions,
  });

  final LocalCameraGateway? cameraGateway;
  final OwnerSessionGateway? sessionGateway;
  final AppPreferences? preferences;
  final SessionPermissions? permissions;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  final GlobalKey _tabsKey = GlobalKey(debugLabel: 'persistent-tabs');
  AppTab _current = AppTab.assist;
  final ValueNotifier<OwnerSession?> _activeOwnerSession = ValueNotifier(null);
  final LiveKitPublisherController _liveKitPublisher =
      LiveKitPublisherController();
  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final SessionPermissions _permissions =
      widget.permissions ?? SessionPermissions();
  late final AnswerPlayback _answerPlayback =
      AnswerPlayback(preferredVoice: (language) => _preferences.voiceFor(language));

  @override
  void initState() {
    super.initState();
    _preferences.addListener(_syncEasyHaptics);
    _syncEasyHaptics();
  }

  void _syncEasyHaptics() => easyModeHaptics.value = _preferences.easyMode;

  @override
  void dispose() {
    _preferences.removeListener(_syncEasyHaptics);
    _liveKitPublisher.dispose();
    if (widget.preferences == null) _preferences.dispose();
    if (widget.permissions == null) _permissions.dispose();
    _answerPlayback.dispose();
    _activeOwnerSession.dispose();
    super.dispose();
  }

  void _select(AppTab tab) {
    easyTick();
    if (tab == _current) return;
    setState(() => _current = tab);
  }

  void _openHelp() {
    easyTick();
    Navigator.of(context)
        .push(MaterialPageRoute<void>(builder: (_) => const HelpScreen()));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final size = MediaQuery.sizeOf(context);
    final landscape = size.width > size.height;
    final tabs = [
      (AppTab.assist, 'nav-assist', Icons.visibility_outlined, Icons.visibility, l10n.navAssist),
      (AppTab.history, 'nav-history', Icons.history_outlined, Icons.history, l10n.navHistory),
      (AppTab.settings, 'nav-settings', Icons.settings_outlined, Icons.settings, l10n.navSettings),
    ];

    // IndexedStack keeps each tab's state; inactive tabs are offstage and
    // excluded from the semantics tree, so screen readers only see one screen.
    final body = IndexedStack(
      key: _tabsKey,
      index: _current.index,
      children: [
        CameraScreen(
          gateway: widget.cameraGateway,
          sessionGateway: widget.sessionGateway,
          liveKitPublisher: _liveKitPublisher,
          onOwnerSessionChanged: (session) =>
              _activeOwnerSession.value = session,
          preferences: _preferences,
          permissions: _permissions,
          answerPlayback: _answerPlayback,
          onOpenHelp: _openHelp,
          isActive: _current == AppTab.assist,
        ),
        HistoryScreen(
          liveKitPublisher: _liveKitPublisher,
          onOpenAssist: () => _select(AppTab.assist),
        ),
        SettingsScreen(
          preferences: _preferences,
          permissions: _permissions,
          onOpenHelp: _openHelp,
          answerPlayback: _answerPlayback,
        ),
      ],
    );

    if (landscape) {
      // Landscape: a compact side rail instead of a tall bottom bar. It takes
      // the display cutout/inset on its own side only; the body does not
      // count that inset again.
      final rtl = Directionality.of(context) == TextDirection.rtl;
      final rail = SafeArea(
        left: !rtl,
        right: rtl,
        // Compact: small labels even at Extra large text (icons stay large).
        child: MediaQuery.withClampedTextScaling(
          maxScaleFactor: 1.2,
          child: LayoutBuilder(
          builder: (context, constraints) => SingleChildScrollView(
            child: ConstrainedBox(
              constraints: BoxConstraints(minHeight: constraints.maxHeight),
              child: IntrinsicHeight(
                child: NavigationRail(
                  key: const Key('nav-rail'),
                  selectedIndex: _current.index,
                  onDestinationSelected: (i) => _select(AppTab.values[i]),
                  labelType: NavigationRailLabelType.all,
                  groupAlignment: 0,
                  minWidth: 64,
                  destinations: [
                    for (final (_, key, icon, selected, label) in tabs)
                      NavigationRailDestination(
                        icon: Icon(icon, key: Key(key)),
                        selectedIcon: Icon(selected, key: Key(key)),
                        label: Text(label),
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
        ),
      );
      return ActiveOwnerSessionScope(
        sessionListenable: _activeOwnerSession,
        child: Scaffold(
          body: Row(
            children: [
              rail,
              const VerticalDivider(width: 1),
              Expanded(
                child: MediaQuery.removePadding(
                  context: context,
                  removeLeft: !rtl,
                  removeRight: rtl,
                  child: body,
                ),
              ),
            ],
          ),
        ),
      );
    }

    return ActiveOwnerSessionScope(
      sessionListenable: _activeOwnerSession,
      child: Scaffold(
        body: body,
        bottomNavigationBar: NavigationBar(
          selectedIndex: _current.index,
          onDestinationSelected: (i) => _select(AppTab.values[i]),
          destinations: [
            for (final (_, key, icon, selected, label) in tabs)
              NavigationDestination(
                key: Key(key),
                icon: Icon(icon),
                selectedIcon: Icon(selected),
                label: label,
              ),
          ],
        ),
      ),
    );
  }
}
