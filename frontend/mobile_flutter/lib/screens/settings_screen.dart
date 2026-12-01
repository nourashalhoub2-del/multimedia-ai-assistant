import 'dart:async';

import 'package:flutter/material.dart';

import '../api/session_data_client.dart';
import '../api/viewer_grant_client.dart';
import '../l10n/app_localizations.dart';
import '../localization/locale_controller.dart';
import '../session/active_owner_session.dart';
import '../session/answer_language_guard.dart';
import '../session/capabilities.dart';
import '../settings/app_preferences.dart';
import '../settings/session_permissions.dart';
import '../theme/app_colors.dart';
import '../widgets/assist_controls.dart';
import '../widgets/screen_layout.dart';
import '../widgets/viewer_grant_dialog.dart';
import '../speech/answer_playback.dart';
import '../speech/answer_playback_port.dart';
import '../speech/voice_selection.dart';
import '../speech/proactive_alert_announcer.dart';
import '../speech/warning_sounds.dart';
import '../platform/warning_haptics.dart';

/// Must match `applicationId` in android/app/build.gradle.kts.
const String kAndroidApplicationId = 'com.viewsense.flutterdev';

/// Settings grouped into sections: Language, Display & accessibility,
/// Warnings, Privacy, Connection and Help.
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    super.key,
    this.capabilitiesClient,
    this.preferences,
    this.permissions,
    this.onOpenHelp,
    this.answerPlayback,
    this.warningAnnouncer,
    this.viewerGrantClient,
  });

  /// Injected in tests; defaults to the configured backend address.
  final CapabilitiesClient? capabilitiesClient;
  final AppPreferences? preferences;
  final SessionPermissions? permissions;
  final VoidCallback? onOpenHelp;
  final AnswerPlaybackPort? answerPlayback;
  final ProactiveAlertAnnouncer? warningAnnouncer;
  final ViewerGrantClient? viewerGrantClient;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final SessionPermissions _permissions =
      widget.permissions ?? SessionPermissions();

  @override
  void dispose() {
    if (widget.preferences == null) _preferences.dispose();
    if (widget.permissions == null) _permissions.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);

    return ScreenLayout(
      children: [
        Row(
          children: [
            Expanded(child: ScreenHeading(l10n.settingsTitle)),
            Tooltip(
              message: l10n.helpButtonHint,
              child: IconButton(
                key: const Key('settings-help'),
                onPressed: widget.onOpenHelp,
                tooltip: l10n.helpButton,
                icon: const Icon(Icons.help_outline),
              ),
            ),
          ],
        ),
        const SizedBox(height: AppSpace.l),
        const _LanguagePanel(),
        const SizedBox(height: AppSpace.m),
        _Panel(children: [
          _VoicePanel(preferences: _preferences, playback: widget.answerPlayback),
        ]),
        const SizedBox(height: AppSpace.m),
        _DisplaySection(preferences: _preferences),
        const SizedBox(height: AppSpace.m),
        _Section(
          title: l10n.settingsWarningsTitle,
          children: [
            _TestWarningButton(
              playback: widget.answerPlayback,
              announcer: widget.warningAnnouncer,
            ),
          ],
        ),
        const SizedBox(height: AppSpace.m),
        _Section(
          title: l10n.settingsHelpTitle,
          children: [
            WithHint(
              hint: l10n.helpButtonHint,
              child: ListTile(
                key: const Key('settings-help-row'),
                contentPadding: EdgeInsetsDirectional.zero,
                leading: const Icon(Icons.help_outline),
                title: Text(l10n.helpButton),
                trailing: const Icon(Icons.chevron_right),
                onTap: widget.onOpenHelp,
              ),
            ),
            Text(l10n.settingsKeptInMemory, style: theme.textTheme.bodySmall),
          ],
        ),
        const SizedBox(height: AppSpace.m),
        // Everything else, collapsed: fewer choices on the first screen.
        _Panel(
          children: [
            ExpansionTile(
              key: const Key('settings-more'),
              tilePadding: EdgeInsetsDirectional.zero,
              childrenPadding: const EdgeInsetsDirectional.only(top: AppSpace.s),
              title: Semantics(
                header: true,
                child: Text(l10n.settingsMoreTitle, style: theme.textTheme.titleLarge),
              ),
              onExpansionChanged: (_) => easyTick(),
              children: [
                _MoreDisplaySection(preferences: _preferences),
                const SizedBox(height: AppSpace.m),
                _WarningOptionsSection(preferences: _preferences),
                const SizedBox(height: AppSpace.m),
                _PrivacySection(permissions: _permissions),
                const SizedBox(height: AppSpace.m),
                _Section(
                  title: l10n.settingsConnectionSection,
                  children: [
                    _ShareDashboardTile(client: widget.viewerGrantClient),
                    const SizedBox(height: AppSpace.s),
                    ExpansionTile(
                      key: const Key('settings-advanced'),
                      tilePadding: EdgeInsetsDirectional.zero,
                      childrenPadding: const EdgeInsetsDirectional.only(top: 8),
                      title: Text(
                        l10n.settingsAdvancedTitle,
                        style: theme.textTheme.titleMedium,
                      ),
                      children: [
                        _ConnectionPanel(client: widget.capabilitiesClient),
                        const SizedBox(height: AppSpace.m),
                        _InfoRow(
                          label: l10n.settingsBuildLabel,
                          value: l10n.settingsBuildValue,
                        ),
                        const SizedBox(height: AppSpace.s),
                        _InfoRow(
                          label: l10n.settingsAppIdLabel,
                          value: kAndroidApplicationId,
                          valueIsLtr: true,
                        ),
                      ],
                    ),
                  ],
                ),
              ],
            ),
          ],
        ),
      ],
    );
  }
}

/// A titled card section. The title is announced as a heading.
class _Section extends StatelessWidget {
  const _Section({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return _Panel(
      children: [
        Semantics(
          header: true,
          child: Text(title, style: Theme.of(context).textTheme.titleLarge),
        ),
        const SizedBox(height: AppSpace.s),
        ...children,
      ],
    );
  }
}

Widget _switch({
  required Key key,
  required bool value,
  required ValueChanged<bool>? onChanged,
  required String title,
  String? hint,
}) {
  final tile = SwitchListTile(
    key: key,
    contentPadding: EdgeInsetsDirectional.zero,
    value: value,
    onChanged: withEasyTickValue(onChanged),
    title: Text(title),
    subtitle: hint == null ? null : Text(hint),
  );
  return tile;
}

class _DisplaySection extends StatelessWidget {
  const _DisplaySection({required this.preferences});

  final AppPreferences preferences;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final p = preferences;
    return ListenableBuilder(
      listenable: p,
      builder: (context, _) => _Section(
        title: l10n.settingsDisplayTitle,
        children: [
          _switch(
            key: const Key('settings-easy-mode'),
            value: p.easyMode,
            onChanged: p.setEasyMode,
            title: l10n.easyModeTitle,
            hint: l10n.startEasyModeHint,
          ),
          const Divider(),
          Semantics(
            header: true,
            child: Text(l10n.settingsThemeTitle, style: theme.textTheme.titleMedium),
          ),
          RadioGroup<AppThemeMode>(
            groupValue: p.themeMode,
            onChanged: (mode) {
              easyTick();
              if (mode != null) p.setThemeMode(mode);
            },
            child: Column(
              children: [
                for (final (mode, label) in [
                  (AppThemeMode.system, l10n.themeSystem),
                  (AppThemeMode.light, l10n.themeLight),
                  (AppThemeMode.dark, l10n.themeDark),
                ])
                  RadioListTile<AppThemeMode>(
                    key: Key('theme-${mode.name}'),
                    value: mode,
                    contentPadding: EdgeInsetsDirectional.zero,
                    title: Text(label),
                  ),
              ],
            ),
          ),
          const Divider(),
          Semantics(
            header: true,
            child: Text(l10n.settingsTextSize, style: theme.textTheme.titleMedium),
          ),
          RadioGroup<AppTextSize>(
            groupValue: p.textSize,
            onChanged: (size) {
              easyTick();
              if (size != null) p.setTextSize(size);
            },
            child: Column(
              children: [
                for (final (size, label) in [
                  (AppTextSize.normal, l10n.textSizeNormal),
                  (AppTextSize.large, l10n.textSizeLarge),
                  (AppTextSize.extraLarge, l10n.textSizeExtraLarge),
                ])
                  RadioListTile<AppTextSize>(
                    key: Key('text-size-${size.name}'),
                    value: size,
                    contentPadding: EdgeInsetsDirectional.zero,
                    title: Text(label),
                  ),
              ],
            ),
          ),
          // Live preview: the whole app is already drawn at the chosen size.
          Semantics(
            label: l10n.textSizePreviewLabel,
            container: true,
            child: Container(
              key: const Key('text-size-preview'),
              padding: const EdgeInsetsDirectional.all(AppSpace.m),
              decoration: BoxDecoration(
                color: theme.colorScheme.primaryContainer,
                borderRadius: BorderRadius.circular(kCardRadius),
              ),
              child: Text(
                l10n.textSizePreview,
                style: theme.textTheme.bodyLarge?.copyWith(
                  color: theme.colorScheme.onPrimaryContainer,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

/// High contrast, boxes and speech options (inside "More settings").
class _MoreDisplaySection extends StatelessWidget {
  const _MoreDisplaySection({required this.preferences});

  final AppPreferences preferences;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final p = preferences;
    return ListenableBuilder(
      listenable: p,
      builder: (context, _) => _Section(
        title: l10n.settingsMoreDisplayTitle,
        children: [
          _switch(
            key: const Key('settings-high-contrast'),
            value: p.highContrast,
            onChanged: p.setHighContrast,
            title: l10n.settingsHighContrast,
            hint: l10n.settingsHighContrastHint,
          ),
          _switch(
            key: const Key('settings-show-boxes'),
            value: p.showBoxes,
            onChanged: p.setShowBoxes,
            title: l10n.settingsShowBoxes,
            hint: l10n.settingsShowBoxesHint,
          ),
          _switch(
            key: const Key('settings-speak-answers'),
            value: p.speakAnswers,
            onChanged: p.setSpeakAnswers,
            title: l10n.settingsSpeakAnswers,
            hint: l10n.settingsSpeakAnswersHint,
          ),
          _switch(
            key: const Key('settings-announce-objects'),
            value: p.announceObjects,
            onChanged: p.setAnnounceObjects,
            title: l10n.cameraAnnounceObjects,
            hint: l10n.cameraAnnounceObjectsHint,
          ),
        ],
      ),
    );
  }
}

/// Warning on/off, vibration and sound (inside "More settings").
class _WarningOptionsSection extends StatelessWidget {
  const _WarningOptionsSection({required this.preferences});

  final AppPreferences preferences;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final p = preferences;
    return ListenableBuilder(
      listenable: p,
      builder: (context, _) => _Section(
        title: l10n.settingsWarningOptionsTitle,
        children: [
          _switch(
            key: const Key('settings-automatic-warnings'),
            value: p.automaticWarnings,
            onChanged: p.setAutomaticWarnings,
            title: l10n.settingsAutomaticWarnings,
            hint: l10n.settingsAutomaticWarningsHint,
          ),
          _switch(
            key: const Key('settings-vibrate-warnings'),
            value: p.vibrateOnWarnings,
            onChanged: p.setVibrateOnWarnings,
            title: l10n.settingsVibrateWarnings,
            hint: l10n.settingsVibrateWarningsHint,
          ),
          _switch(
            key: const Key('settings-warning-sounds'),
            value: p.warningSounds,
            onChanged: p.setWarningSounds,
            title: l10n.settingsWarningSounds,
            hint: l10n.settingsWarningSoundsHint,
          ),
        ],
      ),
    );
  }
}

/// Voice choice for the current app language, with a sample (round 2, A7).
class _VoicePanel extends StatefulWidget {
  const _VoicePanel({required this.preferences, this.playback});

  final AppPreferences preferences;
  final AnswerPlaybackPort? playback;

  @override
  State<_VoicePanel> createState() => _VoicePanelState();
}

class _VoicePanelState extends State<_VoicePanel> {
  List<TtsVoiceOption>? _voices;
  String? _loadedFor;
  bool _testing = false;

  VoiceCatalog? get _catalog {
    final playback = widget.playback;
    return playback is VoiceCatalog ? playback as VoiceCatalog : null;
  }

  // Default controls are visible immediately. Enumerate installed voices only
  // after interaction, so an offstage Settings tab never starts the TTS engine.
  bool _open = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final language = Localizations.localeOf(context).languageCode;
    if (_open && _loadedFor != language) _startLoad(language);
  }

  /// Voices are listed only when the Voice row is opened.
  void _startLoad(String language) {
    _loadedFor = language;
    _voices = null;
    unawaited(_load(language));
  }

  Future<void> _load(String language) async {
    final catalog = _catalog;
    List<TtsVoiceOption> voices = const [];
    if (catalog != null) {
      try {
        voices = await catalog.availableVoices(language);
      } on Object {
        voices = const [];
      }
    }
    if (mounted && _loadedFor == language) setState(() => _voices = voices.take(8).toList());
  }

  Future<void> _test(String language) async {
    final catalog = _catalog;
    if (catalog == null) return;
    setState(() => _testing = true);
    try {
      if (_loadedFor != language) {
        _loadedFor = language;
        await _load(language);
        if (!mounted) return;
      }
      await catalog.previewVoice(language, widget.preferences.voiceFor(language));
    } on Object {
      // The sample simply does not play; the choice is still saved.
    } finally {
      if (mounted) setState(() => _testing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final language = Localizations.localeOf(context).languageCode;
    final voices = _voices;
    return ListenableBuilder(
      listenable: widget.preferences,
      builder: (context, _) => ExpansionTile(
        key: const Key('settings-voice'),
        initiallyExpanded: true,
        tilePadding: EdgeInsetsDirectional.zero,
        title: Semantics(
          header: true,
          child: Text(l10n.settingsVoiceTitle, style: theme.textTheme.titleLarge),
        ),
        onExpansionChanged: (open) {
          easyTick();
          _open = open;
          if (open && _loadedFor != language) setState(() => _startLoad(language));
        },
        expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.settingsVoiceHint, style: theme.textTheme.bodyMedium),
          const SizedBox(height: AppSpace.s),
          OutlinedButton.icon(
            key: const Key('settings-voice-test'),
            onPressed: _catalog == null || _testing ? null : withEasyTick(() => unawaited(_test(language))),
            icon: const Icon(Icons.record_voice_over_outlined),
            label: Text(l10n.settingsVoiceTest),
          ),
          // "Automatic" is available at once; the phone's voices are added
          // when the TTS engine has listed them (no spinner to wait on).
          ...[
            RadioGroup<String>(
              groupValue: widget.preferences.voiceFor(language) ?? '',
              onChanged: (name) {
                easyTick();
                widget.preferences.setVoice(language, name == null || name.isEmpty ? null : name);
              },
              child: Column(
                children: [
                  RadioListTile<String>(
                    key: const Key('settings-voice-automatic'),
                    value: '',
                    contentPadding: EdgeInsetsDirectional.zero,
                    title: Text(l10n.settingsVoiceAutomatic),
                  ),
                  for (final voice in voices ?? const <TtsVoiceOption>[])
                    RadioListTile<String>(
                      key: Key('settings-voice-${voice.name}'),
                      value: voice.name,
                      contentPadding: EdgeInsetsDirectional.zero,
                      // Voice ids are Latin identifiers: keep them left-to-right.
                      title: Text(voice.label, textDirection: TextDirection.ltr),
                    ),
                ],
              ),
            ),
            if (voices != null && voices.isEmpty)
              Text(l10n.settingsVoiceNone, style: theme.textTheme.bodySmall),
          ],
        ],
      ),
    );
  }
}

class _PrivacySection extends StatelessWidget {
  const _PrivacySection({required this.permissions});

  final SessionPermissions permissions;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final p = permissions;
    return ListenableBuilder(
      listenable: p,
      builder: (context, _) {
        final streamAvailable = p.liveStreamAvailable != false;
        final storageAvailable = p.imageStorageAvailable;
        final status = switch (p.imageStorageStatus) {
          ImageStorageStatus.revoked => l10n.imageStorageRevoked,
          ImageStorageStatus.failed => l10n.imageStorageUpdateFailed,
          ImageStorageStatus.none => null,
        };
        return _Section(
          title: l10n.settingsPrivacyTitle,
          children: [
            Text(l10n.settingsSessionLabel, style: theme.textTheme.titleMedium),
            _switch(
              key: const Key('settings-microphone'),
              value: p.microphone,
              onChanged: p.setMicrophone,
              title: l10n.assistMicrophonePermission,
              hint: l10n.cameraConsentMicrophoneStreaming,
            ),
            _switch(
              key: const Key('settings-live-stream'),
              value: p.liveStream && streamAvailable,
              onChanged: streamAvailable ? p.setLiveStream : null,
              title: l10n.assistLiveStreamPermission,
              hint: streamAvailable
                  ? l10n.cameraConsentStreamingAvailable
                  : l10n.cameraConsentStreamingUnavailable,
            ),
            Text(l10n.settingsPrivacyApplyNext, style: theme.textTheme.bodySmall),
            const Divider(),
            _switch(
              key: const Key('settings-image-storage'),
              value: p.imageStorage,
              onChanged: p.imageStorageUpdating || (!storageAvailable && !p.imageStorage)
                  ? null
                  : (value) => unawaited(p.requestImageStorage(value)),
              title: l10n.imageStorageConsent,
              hint: l10n.imageStorageExplanation,
            ),
            if (!storageAvailable)
              Text(l10n.imageStorageUnavailable, style: theme.textTheme.bodySmall),
            if (status != null)
              Semantics(
                liveRegion: true,
                child: Text(
                  status,
                  key: const Key('settings-image-storage-status'),
                  style: theme.textTheme.bodyMedium,
                ),
              ),
            const Divider(),
            Text(l10n.cameraNoTransfer, style: theme.textTheme.bodyMedium),
            if (p.confirmed)
              WithHint(
                hint: l10n.settingsReviewPermissionsHint,
                child: TextButton.icon(
                  key: const Key('settings-review-permissions'),
                  onPressed: withEasyTick(p.reviewAgain),
                  icon: const Icon(Icons.fact_check_outlined),
                  label: Text(l10n.settingsReviewPermissions),
                ),
              ),
          ],
        );
      },
    );
  }
}

/// Share with dashboard (QR) from Settings; enabled while a session runs.
class _ShareDashboardTile extends StatefulWidget {
  const _ShareDashboardTile({this.client});

  final ViewerGrantClient? client;

  @override
  State<_ShareDashboardTile> createState() => _ShareDashboardTileState();
}

class _ShareDashboardTileState extends State<_ShareDashboardTile> {
  late final ViewerGrantClient _client = widget.client ?? ViewerGrantClient();
  bool _inFlight = false;
  bool _failed = false;

  Future<void> _share() async {
    final owner = ActiveOwnerSessionScope.read(context);
    if (owner == null || _inFlight) return;
    setState(() {
      _inFlight = true;
      _failed = false;
    });
    try {
      final grant = await _client.createViewerGrant(owner);
      if (!mounted) return;
      setState(() => _inFlight = false);
      await showViewerGrantDialog(context, grant);
    } on SessionDataException {
      if (mounted) {
        setState(() {
          _inFlight = false;
          _failed = true;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final active = ActiveOwnerSessionScope.read(context) != null;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        WithHint(
          hint: l10n.shareDashboardButtonHint,
          child: OutlinedButton.icon(
            key: const Key('settings-share-dashboard'),
            onPressed: active && !_inFlight ? withEasyTick(_share) : null,
            icon: const Icon(Icons.qr_code_2),
            label: Text(l10n.shareDashboardButton),
          ),
        ),
        const SizedBox(height: 4),
        if (!active)
          Text(l10n.shareNeedsSession, style: Theme.of(context).textTheme.bodySmall),
        if (_failed)
          Semantics(
            liveRegion: true,
            child: Text(l10n.shareErrorTitle),
          ),
      ],
    );
  }
}

class _TestWarningButton extends StatefulWidget {
  const _TestWarningButton({this.playback, this.announcer});
  final AnswerPlaybackPort? playback;
  final ProactiveAlertAnnouncer? announcer;
  @override
  State<_TestWarningButton> createState() => _TestWarningButtonState();
}

class _TestWarningButtonState extends State<_TestWarningButton> {
  late final AnswerPlaybackPort _playback = widget.playback ?? AnswerPlayback();
  final _sounds = SystemWarningSoundOutput();
  final _haptics = SystemWarningHaptics();
  late final _announcer = widget.announcer ?? ProactiveAlertAnnouncer(_playback,
    sounds: _sounds, haptics: _haptics);
  bool _running = false;
  bool _failed = false;

  Future<void> _test() async {
    setState(() { _running = true; _failed = false; });
    try {
      await _announcer.testWarning(Localizations.localeOf(context).languageCode);
    } on Object {
      if (mounted) setState(() => _failed = true);
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  @override
  void dispose() {
    if (widget.announcer == null) _announcer.cancel();
    _haptics.cancel();
    _sounds.dispose();
    if (widget.playback == null && widget.announcer == null) (_playback as AnswerPlayback).dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      FilledButton.icon(key: const Key('settings-test-warning'),
        onPressed: _running ? null : withEasyTick(_test),
        icon: const Icon(Icons.volume_up_outlined), label: Text(l10n.settingsTestWarning)),
      if (_failed) Semantics(liveRegion: true, child: Text(l10n.settingsTestWarningFailed)),
    ]);
  }
}

class _LanguagePanel extends StatelessWidget {
  const _LanguagePanel();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final controller = LocaleScope.of(context);
    final current = Localizations.localeOf(context).languageCode;

    return _Panel(
      children: [
        Semantics(
          header: true,
          child: Text(
            l10n.settingsLanguageTitle,
            style: theme.textTheme.titleLarge,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          l10n.settingsLanguageDescription,
          style: theme.textTheme.bodyMedium,
        ),
        const SizedBox(height: 8),
        RadioGroup<String>(
          groupValue: current,
          onChanged: (code) {
            easyTick();
            if (code != null) controller.select(Locale(code));
          },
          child: Column(
            children: [
              _LanguageOption(
                key: const Key('language-en'),
                code: 'en',
                label: l10n.settingsLanguageEnglish,
                semanticsLabel: l10n.settingsLanguageEnglishSemantics,
                hint: l10n.settingsLanguageEnglishHint,
              ),
              _LanguageOption(
                key: const Key('language-ar'),
                code: 'ar',
                label: l10n.settingsLanguageArabic,
                semanticsLabel: l10n.settingsLanguageArabicSemantics,
                hint: l10n.settingsLanguageArabicHint,
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _LanguageOption extends StatelessWidget {
  const _LanguageOption({
    super.key,
    required this.code,
    required this.label,
    required this.semanticsLabel,
    required this.hint,
  });

  final String code;
  final String label;
  final String semanticsLabel;
  final String hint;

  @override
  Widget build(BuildContext context) {
    return RadioListTile<String>(
      value: code,
      contentPadding: EdgeInsetsDirectional.zero,
      title: Tooltip(
        message: hint,
        excludeFromSemantics: true,
        child: Text(
          label,
          // Each language name is rendered in its own script/locale.
          locale: Locale(code),
          semanticsLabel: semanticsLabel,
          style: Theme.of(context).textTheme.bodyLarge
              ?.copyWith(fontWeight: FontWeight.w600),
        ),
      ),
    );
  }
}

class _Panel extends StatelessWidget {
  const _Panel({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    // A Material (not a decorated Container) so list tiles inside can paint
    // their ink splashes and focus highlights.
    final colors = Theme.of(context).colorScheme;
    return Material(
      color: colors.surfaceContainer,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(kCardRadius),
        side: BorderSide(color: colors.outline),
      ),
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: const EdgeInsetsDirectional.all(AppSpace.m),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: children,
        ),
      ),
    );
  }
}

class _InfoRow extends StatelessWidget {
  const _InfoRow({
    required this.label,
    required this.value,
    this.valueIsLtr = false,
  });

  final String label;
  final String value;
  final bool valueIsLtr;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return MergeSemantics(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: theme.textTheme.bodyMedium),
          Text(
            value,
            // Identifiers like the application ID stay left-to-right in Arabic.
            textDirection: valueIsLtr ? TextDirection.ltr : null,
            style: theme.textTheme.bodyLarge?.copyWith(
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

/// Explicit, user-started backend check (no network traffic until tapped).
/// Shows only what the backend reports; anything not "ready" is presented as
/// unavailable to the user. Contains no credentials.
class _ConnectionPanel extends StatefulWidget {
  const _ConnectionPanel({this.client});

  final CapabilitiesClient? client;

  @override
  State<_ConnectionPanel> createState() => _ConnectionPanelState();
}

class _ConnectionPanelState extends State<_ConnectionPanel> {
  late final CapabilitiesClient _client = widget.client ?? CapabilitiesClient();
  bool _checking = false;
  BackendCapabilities? _result;
  CapabilitiesFailure? _failure;

  Future<void> _check() async {
    if (_checking) return; // a second tap while checking is ignored
    setState(() {
      _checking = true;
      _failure = null;
    });
    try {
      final result = await _client.fetch();
      if (!mounted) return;
      setState(() {
        _result = result;
        _checking = false;
      });
    } on CapabilitiesException catch (e) {
      if (!mounted) return;
      setState(() {
        _result = null;
        _failure = e.failure;
        _checking = false;
      });
    }
  }

  String _state(AppLocalizations l10n, ComponentAvailability value) =>
      switch (value) {
        ComponentAvailability.ready => l10n.capabilityReady,
        ComponentAvailability.notLoaded => l10n.capabilityNotLoaded,
        ComponentAvailability.notConfigured => l10n.capabilityNotConfigured,
        ComponentAvailability.unavailable => l10n.capabilityUnavailable,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final result = _result;
    final status = _checking
        ? l10n.settingsConnectionChecking
        : switch (_failure) {
            CapabilitiesFailure.notConfigured =>
              l10n.settingsConnectionNotConfigured,
            CapabilitiesFailure.unavailable =>
              l10n.settingsConnectionUnavailable,
            CapabilitiesFailure.invalidResponse =>
              l10n.settingsConnectionInvalid,
            null => result != null ? l10n.settingsConnectionReachable : '',
          };
    return _Panel(
      children: [
        Semantics(
          header: true,
          child: Text(
            l10n.settingsConnectionTitle,
            style: theme.textTheme.titleLarge,
          ),
        ),
        const SizedBox(height: 4),
        Text(l10n.settingsConnectionBody, style: theme.textTheme.bodyMedium),
        const SizedBox(height: 12),
        SizedBox(
          width: double.infinity,
          child: FilledButton.icon(
            key: const Key('check-connection'),
            onPressed: _checking ? null : withEasyTick(_check),
            icon: const Icon(Icons.wifi_find_outlined),
            label: Text(l10n.settingsConnectionCheck),
          ),
        ),
        const SizedBox(height: 4),
        Text(
          l10n.settingsConnectionCheckHint,
          style: theme.textTheme.bodySmall,
        ),
        if (status.isNotEmpty) ...[
          const SizedBox(height: 12),
          Semantics(
            liveRegion: true,
            child: Text(
              status,
              key: const Key('connection-status'),
              style: theme.textTheme.bodyLarge,
            ),
          ),
        ],
        if (result != null) ...[
          const SizedBox(height: 12),
          _InfoRow(
            label: l10n.capabilityObjectDetection,
            value: _state(l10n, result.objectDetection),
          ),
          const SizedBox(height: 8),
          _InfoRow(
            label: l10n.capabilityTextReading,
            value: _state(l10n, result.textReading),
          ),
          const SizedBox(height: 8),
          _InfoRow(
            label: l10n.capabilityVoice,
            value: result.canAskByVoice
                ? l10n.capabilityReady
                : l10n.capabilityOff,
          ),
          const SizedBox(height: 8),
          _InfoRow(
            label: l10n.capabilityLiveStream,
            value: result.liveStreamingEnabled
                ? l10n.capabilityOn
                : l10n.capabilityOff,
          ),
          const SizedBox(height: 8),
          Text(l10n.capabilityNote, style: theme.textTheme.bodyMedium),
          const SizedBox(height: 16),
          Text(
            l10n.capabilityAnswerLanguagesTitle,
            style: theme.textTheme.titleSmall,
          ),
          const SizedBox(height: 4),
          Text(
            l10n.capabilityAnswerLanguagesBody,
            style: theme.textTheme.bodyMedium,
          ),
          const SizedBox(height: 4),
          Text(l10n.capabilityUiLanguageNote, style: theme.textTheme.bodySmall),
          const SizedBox(height: 8),
          ..._answerLanguageRows(l10n, result),
          if (result.textToSpeechArabic != null) ...[
            const SizedBox(height: 12),
            Text(
              l10n.capabilityPiperArabicTitle,
              style: theme.textTheme.titleSmall,
            ),
            Text(
              l10n.capabilityPiperArabicBody,
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 4),
            _InfoRow(
              label: l10n.capabilityPiperArabicTitle,
              value:
                  result.textToSpeechArabic!.demoStatus ??
                  l10n.capabilityAnswerCertificationUnknown,
            ),
          ],
        ],
      ],
    );
  }

  List<Widget> _answerLanguageRows(
    AppLocalizations l10n,
    BackendCapabilities result,
  ) {
    final codes = <String>{
      ...result.answerLanguages,
      ...result.answerLanguageCertification.keys,
    }.toList()..sort();
    if (codes.isEmpty) {
      return [
        Text(
          l10n.capabilityAnswerCertificationUnknown,
          style: Theme.of(context).textTheme.bodyMedium,
        ),
      ];
    }
    return codes.map((code) {
      final status = certificationDisplayLabel(
        result.certificationStatus(code),
        () => l10n.capabilityAnswerCertified,
        () => l10n.capabilityAnswerNotCertified,
        () => l10n.capabilityAnswerDraftNotBenchmarked,
        () => l10n.capabilityAnswerCertificationUnknown,
      );
      return Padding(
        padding: const EdgeInsets.only(bottom: 8),
        child: _InfoRow(label: code, value: status, valueIsLtr: true),
      );
    }).toList();
  }
}
