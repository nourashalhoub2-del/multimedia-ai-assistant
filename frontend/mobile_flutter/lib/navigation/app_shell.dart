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
import '../speech/answer_playback.dart';

enum AppTab { assist, history, settings }

/// Bottom-tab shell. Tab order and labels mirror the Expo app.
class AppShell extends StatefulWidget {
  const AppShell({super.key, this.cameraGateway, this.sessionGateway});

  final LocalCameraGateway? cameraGateway;
  final OwnerSessionGateway? sessionGateway;

  @override
  State<AppShell> createState() => _AppShellState();
}

class _AppShellState extends State<AppShell> {
  AppTab _current = AppTab.assist;
  final ValueNotifier<OwnerSession?> _activeOwnerSession = ValueNotifier(null);
  final LiveKitPublisherController _liveKitPublisher =
      LiveKitPublisherController();
  final AppPreferences _preferences = AppPreferences();
  final AnswerPlayback _answerPlayback = AnswerPlayback();

  @override
  void dispose() {
    _liveKitPublisher.dispose();
    _preferences.dispose();
    _answerPlayback.dispose();
    _activeOwnerSession.dispose();
    super.dispose();
  }

  void _select(AppTab tab) {
    if (tab == _current) return;
    setState(() => _current = tab);
  }

  void _openHelp() {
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
              answerPlayback: _answerPlayback,
              onOpenHelp: _openHelp,
              isActive: _current == AppTab.assist,
            ),
            HistoryScreen(
              liveKitPublisher: _liveKitPublisher,
              onOpenAssist: () => _select(AppTab.assist),
            ),
            SettingsScreen(preferences: _preferences, onOpenHelp: _openHelp,
              answerPlayback: _answerPlayback),
          ],
        ),
        bottomNavigationBar: NavigationBar(
          selectedIndex: _current.index,
          onDestinationSelected: (i) => _select(AppTab.values[i]),
          destinations: [
            NavigationDestination(
              key: const Key('nav-assist'),
              icon: const Icon(Icons.photo_camera_outlined),
              selectedIcon: const Icon(Icons.photo_camera),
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
