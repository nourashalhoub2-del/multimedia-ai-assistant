import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../localization/locale_controller.dart';
import '../session/answer_language_guard.dart';
import '../session/capabilities.dart';
import '../settings/app_preferences.dart';
import '../theme/app_colors.dart';
import '../widgets/screen_layout.dart';
import '../speech/answer_playback.dart';
import '../speech/answer_playback_port.dart';
import '../speech/proactive_alert_announcer.dart';
import '../speech/warning_sounds.dart';
import '../platform/warning_haptics.dart';

/// Must match `applicationId` in android/app/build.gradle.kts.
const String kAndroidApplicationId = 'com.viewsense.flutterdev';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({
    super.key,
    this.capabilitiesClient,
    this.preferences,
    this.onOpenHelp,
    this.answerPlayback,
    this.warningAnnouncer,
  });

  /// Injected in tests; defaults to the configured backend address.
  final CapabilitiesClient? capabilitiesClient;
  final AppPreferences? preferences;
  final VoidCallback? onOpenHelp;
  final AnswerPlaybackPort? answerPlayback;
  final ProactiveAlertAnnouncer? warningAnnouncer;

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
                onPressed: onOpenHelp,
                tooltip: l10n.helpButton,
                icon: const Icon(Icons.help_outline),
              ),
            ),
          ],
        ),
        const SizedBox(height: 24),
        const _LanguagePanel(),
        const SizedBox(height: 20),
        _PreferencesPanel(preferences: preferences),
        const SizedBox(height: 16),
        _TestWarningButton(playback: answerPlayback, announcer: warningAnnouncer),
        const SizedBox(height: 20),
        _Panel(
          children: [
            ExpansionTile(
              key: const Key('settings-advanced'),
              tilePadding: EdgeInsetsDirectional.zero,
              childrenPadding: const EdgeInsetsDirectional.only(top: 8),
              title: Text(
                l10n.settingsAdvancedTitle,
                style: theme.textTheme.titleLarge,
              ),
              children: [
                _ConnectionPanel(client: capabilitiesClient),
                const SizedBox(height: 16),
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: Text(
                    l10n.settingsPrivacyTitle,
                    style: theme.textTheme.titleMedium,
                  ),
                ),
                const SizedBox(height: 8),
                Text(l10n.cameraNoCapture),
                Text(l10n.cameraNoTransfer),
                const SizedBox(height: 16),
                _InfoRow(
                  label: l10n.settingsBuildLabel,
                  value: l10n.settingsBuildValue,
                ),
                const SizedBox(height: 8),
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
    return Column(children: [
      FilledButton.icon(key: const Key('settings-test-warning'),
        onPressed: _running ? null : _test,
        icon: const Icon(Icons.volume_up_outlined), label: Text(l10n.settingsTestWarning)),
      if (_failed) Semantics(liveRegion: true, child: Text(l10n.settingsTestWarningFailed)),
    ]);
  }
}

class _PreferencesPanel extends StatefulWidget {
  const _PreferencesPanel({this.preferences});

  final AppPreferences? preferences;

  @override
  State<_PreferencesPanel> createState() => _PreferencesPanelState();
}

class _PreferencesPanelState extends State<_PreferencesPanel> {
  late final AppPreferences _preferences =
      widget.preferences ?? AppPreferences();
  late final bool _ownsPreferences = widget.preferences == null;

  @override
  void dispose() {
    if (_ownsPreferences) _preferences.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    return AnimatedBuilder(
      animation: _preferences,
      builder: (context, _) => _Panel(
        children: [
          Tooltip(
            message: l10n.cameraAnnounceObjectsHint,
            child: SwitchListTile(
              key: const Key('settings-announce-objects'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _preferences.announceObjects,
              onChanged: _preferences.setAnnounceObjects,
              title: Text(l10n.cameraAnnounceObjects),
            ),
          ),
          Tooltip(
            message: l10n.settingsSpeakAnswersHint,
            child: SwitchListTile(
              key: const Key('settings-speak-answers'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _preferences.speakAnswers,
              onChanged: _preferences.setSpeakAnswers,
              title: Text(l10n.settingsSpeakAnswers),
            ),
          ),
          Tooltip(
            message: l10n.settingsAutomaticWarningsHint,
            child: SwitchListTile(
              key: const Key('settings-automatic-warnings'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _preferences.automaticWarnings,
              onChanged: _preferences.setAutomaticWarnings,
              title: Text(l10n.settingsAutomaticWarnings),
            ),
          ),
          Tooltip(
            message: l10n.settingsVibrateWarningsHint,
            child: SwitchListTile(
              key: const Key('settings-vibrate-warnings'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _preferences.vibrateOnWarnings,
              onChanged: _preferences.setVibrateOnWarnings,
              title: Text(l10n.settingsVibrateWarnings),
            ),
          ),
          Tooltip(
            message: l10n.settingsWarningSoundsHint,
            child: SwitchListTile(
              key: const Key('settings-warning-sounds'),
              contentPadding: EdgeInsetsDirectional.zero,
              value: _preferences.warningSounds,
              onChanged: _preferences.setWarningSounds,
              title: Text(l10n.settingsWarningSounds),
            ),
          ),
        ],
      ),
    );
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
    return Material(
      color: AppColors.raised,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(24),
        side: const BorderSide(color: AppColors.border),
      ),
      clipBehavior: Clip.antiAlias,
      child: Padding(
        padding: const EdgeInsetsDirectional.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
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
            onPressed: _checking ? null : _check,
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
