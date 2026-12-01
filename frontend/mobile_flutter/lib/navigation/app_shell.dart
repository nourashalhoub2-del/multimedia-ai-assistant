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
  AppTab _current = AppTab.assist;
  final ValueNotifier<OwnerSession?> _activeOwnerSession = ValueNotifier(null);
  final LiveKitPublisherController _liveKitPublisher =
      LiveKitPublisherController();
  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final SessionPermissions _permissions =
      widget.permissions ?? SessionPermissions();
  final AnswerPlayback _answerPlayback = AnswerPlayback();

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

    return ActiveOwnerSessionScope(
      sessionListenable: _activeOwnerSession,
      child: Scaffold(
        // IndexedStack keeps each tab's state; inactive tabs are offstage and
        // excluded from the semantics tree, so screen readers only see one screen.
        body: IndexedStack(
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
        ),
        bottomNavigationBar: NavigationBar(
          selectedIndex: _current.index,
          onDestinationSelected: (i) => _select(AppTab.values[i]),
          destinations: [
            NavigationDestination(
              key: const Key('nav-assist'),
              icon: const Icon(Icons.visibility_outlined),
              selectedIcon: const Icon(Icons.visibility),
              label: l10n.navAssist,
            ),
            NavigationDestination(
              key: const Key('nav-history'),
              icon: const Icon(Icons.history_outlined),
              selectedIcon: const Icon(Icons.history),
              label: l10n.navHistory,
            ),
            NavigationDestination(
              key: const Key('nav-settings'),
              icon: const Icon(Icons.settings_outlined),
              selectedIcon: const Icon(Icons.settings),
              label: l10n.navSettings,
            ),
          ],
        ),
      ),
    );
  }
}
