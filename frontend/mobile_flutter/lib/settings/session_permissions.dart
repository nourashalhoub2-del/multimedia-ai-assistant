import 'package:flutter/foundation.dart';

/// Result of the last live image-storage consent change.
enum ImageStorageStatus { none, revoked, failed }

/// Session permission choices made once in the consent sheet and editable in
/// Settings > Privacy. Kept in memory only (never written to disk).
///
/// Each Start still creates a new protected session with exactly these
/// choices; Stop ends it. Microphone and live-stream changes apply at the next
/// Start. Image-storage changes during a session are sent to the backend
/// through [activeImageStorageHandler], registered by the Assist screen.
class SessionPermissions extends ChangeNotifier {
  bool _confirmed = false;
  bool _microphone = false;
  bool _liveStream = false;
  bool _imageStorage = false;
  bool? _liveStreamAvailable;
  bool _imageStorageAvailable = false;
  bool _imageStorageUpdating = false;
  ImageStorageStatus _imageStorageStatus = ImageStorageStatus.none;

  /// True once the user has completed the consent sheet (camera allowed).
  bool get confirmed => _confirmed;
  bool get microphone => _microphone;
  bool get liveStream => _liveStream;
  bool get imageStorage => _imageStorage;

  /// `null` until the backend capabilities have been read.
  bool? get liveStreamAvailable => _liveStreamAvailable;
  bool get imageStorageAvailable => _imageStorageAvailable;
  bool get imageStorageUpdating => _imageStorageUpdating;
  ImageStorageStatus get imageStorageStatus => _imageStorageStatus;

  /// Set while a session is running; applies image-storage consent live.
  Future<void> Function(bool value)? activeImageStorageHandler;

  void _notify() => notifyListeners();

  void confirm({
    required bool microphone,
    required bool liveStream,
    required bool imageStorage,
  }) {
    _confirmed = true;
    _microphone = microphone;
    _liveStream = liveStream;
    _imageStorage = imageStorage;
    _notify();
  }

  /// Ask again with the consent sheet at the next Start.
  void reviewAgain() {
    if (!_confirmed) return;
    _confirmed = false;
    _notify();
  }

  void setMicrophone(bool value) {
    if (_microphone == value) return;
    _microphone = value;
    _notify();
  }

  void setLiveStream(bool value) {
    if (_liveStream == value) return;
    _liveStream = value;
    _notify();
  }

  /// From Settings: applied live when a session is running.
  Future<void> requestImageStorage(bool value) async {
    final handler = activeImageStorageHandler;
    if (handler != null) {
      await handler(value);
      return;
    }
    setImageStorage(value);
  }

  void setImageStorage(bool value, {ImageStorageStatus? status}) {
    if (_imageStorage == value && status == null) return;
    _imageStorage = value;
    if (status != null) _imageStorageStatus = status;
    _notify();
  }

  void setImageStorageUpdating(bool value) {
    if (_imageStorageUpdating == value) return;
    _imageStorageUpdating = value;
    if (value) _imageStorageStatus = ImageStorageStatus.none;
    _notify();
  }

  void setImageStorageStatus(ImageStorageStatus value) {
    if (_imageStorageStatus == value) return;
    _imageStorageStatus = value;
    _notify();
  }

  void setAvailability({required bool liveStream, required bool imageStorage}) {
    if (_liveStreamAvailable == liveStream &&
        _imageStorageAvailable == imageStorage) {
      return;
    }
    _liveStreamAvailable = liveStream;
    _imageStorageAvailable = imageStorage;
    _notify();
  }
}
