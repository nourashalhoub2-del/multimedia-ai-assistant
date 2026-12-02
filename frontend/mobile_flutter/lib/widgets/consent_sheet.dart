import 'package:flutter/material.dart';

import '../l10n/app_localizations.dart';
import '../settings/session_permissions.dart';
import '../theme/app_colors.dart';
import 'assist_controls.dart';

/// One-time permission sheet shown before the first Start.
///
/// Every permission is a separate, explicit choice (nothing pre-ticked). The
/// camera is required to start. Returns `true` when the user chose to start.
Future<bool> showConsentSheet(
  BuildContext context, {
  required SessionPermissions permissions,
}) async {
  final started = await showModalBottomSheet<bool>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (context) => _ConsentSheet(permissions: permissions),
  );
  return started ?? false;
}

class _ConsentSheet extends StatefulWidget {
  const _ConsentSheet({required this.permissions});

  final SessionPermissions permissions;

  @override
  State<_ConsentSheet> createState() => _ConsentSheetState();
}

class _ConsentSheetState extends State<_ConsentSheet> {
  bool _camera = false;
  late bool _microphone = widget.permissions.microphone;
  late bool _liveStream = widget.permissions.liveStream;
  late bool _imageStorage = widget.permissions.imageStorage;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final p = widget.permissions;
    final streamAvailable = p.liveStreamAvailable == true;
    final storageAvailable = p.imageStorageAvailable;

    return SingleChildScrollView(
      key: const Key('consent-sheet'),
      padding: const EdgeInsetsDirectional.fromSTEB(
        AppSpace.l,
        0,
        AppSpace.l,
        AppSpace.l,
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            header: true,
            child: Text(
              l10n.assistPermissions,
              style: theme.textTheme.titleLarge,
            ),
          ),
          const SizedBox(height: AppSpace.s),
          Text(l10n.consentSheetIntro, style: theme.textTheme.bodyMedium),
          const SizedBox(height: AppSpace.s),
          CheckboxListTile(
            key: const Key('camera-consent-camera'),
            contentPadding: EdgeInsetsDirectional.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: _camera,
            onChanged: (v) { easyTick(); setState(() => _camera = v ?? false); },
            title: Text(l10n.assistCameraPermission),
            subtitle: Text(l10n.cameraConsentCamera),
          ),
          CheckboxListTile(
            key: const Key('camera-consent-microphone'),
            contentPadding: EdgeInsetsDirectional.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: _microphone,
            onChanged: (v) { easyTick(); setState(() => _microphone = v ?? false); },
            title: Text(l10n.assistMicrophonePermission),
            subtitle: Text(l10n.cameraConsentMicrophoneStreaming),
          ),
          CheckboxListTile(
            key: const Key('camera-consent-streaming'),
            contentPadding: EdgeInsetsDirectional.zero,
            controlAffinity: ListTileControlAffinity.leading,
            value: _liveStream && streamAvailable,
            onChanged: streamAvailable
                ? (v) { easyTick(); setState(() => _liveStream = v ?? false); }
                : null,
            title: Text(l10n.assistLiveStreamPermission),
            subtitle: Text(
              streamAvailable
                  ? l10n.cameraConsentStreamingAvailable
                  : l10n.cameraConsentStreamingUnavailable,
            ),
          ),
          SwitchListTile(
            key: const Key('camera-consent-image-storage'),
            contentPadding: EdgeInsetsDirectional.zero,
            value: _imageStorage && storageAvailable,
            onChanged: storageAvailable
                ? (v) { easyTick(); setState(() => _imageStorage = v); }
                : null,
            title: Text(l10n.imageStorageConsent),
            subtitle: Text(
              storageAvailable
                  ? l10n.imageStorageExplanation
                  : l10n.imageStorageUnavailable,
            ),
          ),
          const SizedBox(height: AppSpace.m),
          WithHint(
            hint: l10n.consentSheetStartHint,
            child: FilledButton.icon(
              key: const Key('consent-sheet-start'),
              style: FilledButton.styleFrom(
                minimumSize: const Size.fromHeight(64),
              ),
              onPressed: _camera
                  ? () {
                      easyTick();
                      p.confirm(
                        microphone: _microphone,
                        liveStream: _liveStream && streamAvailable,
                        imageStorage: _imageStorage && storageAvailable,
                      );
                      Navigator.of(context).pop(true);
                    }
                  : null,
              icon: const Icon(Icons.play_arrow_rounded),
              label: Text(l10n.consentSheetStart),
            ),
          ),
          const SizedBox(height: AppSpace.s),
          TextButton(
            key: const Key('consent-sheet-cancel'),
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(l10n.consentSheetCancel),
          ),
        ],
      ),
    );
  }
}
