import 'dart:convert';

import 'package:flutter/material.dart';

/// The short-lived dashboard handoff payload. It is kept in memory only.
String viewerGrantQrPayload(String sessionId, String viewerCredential) =>
    '$sessionId $viewerCredential';

class ViewerGrantQr extends StatelessWidget {
  const ViewerGrantQr({
    super.key,
    required this.sessionId,
    required this.viewerCredential,
    this.size = 216,
  });

  final String sessionId;
  final String viewerCredential;
  final double size;

  @override
  Widget build(BuildContext context) {
    final code = _QrCode.encode(
      viewerGrantQrPayload(sessionId, viewerCredential),
    );
    return Semantics(
      label: 'QR code for dashboard viewer access',
      image: true,
      child: ExcludeSemantics(
        child: CustomPaint(
          key: const Key('viewer-grant-qr'),
          size: Size.square(size),
          painter: _QrPainter(code),
        ),
      ),
    );
  }
}

class _QrPainter extends CustomPainter {
  const _QrPainter(this.code);

  final _QrCode code;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(Offset.zero & size, Paint()..color = Colors.white);
    const quietZone = 4;
    final total = code.modules.length + quietZone * 2;
    final module = size.shortestSide / total;
    final ink = Paint()..color = Colors.black;
    for (var y = 0; y < code.modules.length; y++) {
      for (var x = 0; x < code.modules.length; x++) {
        if (!code.modules[y][x]) continue;
        canvas.drawRect(
          Rect.fromLTWH(
            (x + quietZone) * module,
            (y + quietZone) * module,
            module.ceilToDouble(),
            module.ceilToDouble(),
          ),
          ink,
        );
      }
    }
  }

  @override
  bool shouldRepaint(_QrPainter oldDelegate) => oldDelegate.code != code;
}

/// QR version 5, error-correction level L, byte mode. The issued handoff is
/// 83 ASCII bytes, comfortably below this version's 106-byte limit.
class _QrCode {
  _QrCode(this.modules);

  static const size = 37;
  static const _dataCodewords = 108;
  static const _eccCodewords = 26;
  final List<List<bool>> modules;

  static _QrCode encode(String value) {
    final bytes = utf8.encode(value);
    if (bytes.length > 106) {
      throw ArgumentError.value(
        value.length,
        'value',
        'QR payload is too long',
      );
    }
    final bits = <bool>[];
    void appendBits(int value, int count) {
      for (var i = count - 1; i >= 0; i--) {
        bits.add(((value >> i) & 1) != 0);
      }
    }

    appendBits(0x4, 4); // Byte mode.
    appendBits(bytes.length, 8);
    for (final byte in bytes) {
      appendBits(byte, 8);
    }
    final capacity = _dataCodewords * 8;
    final terminator = capacity - bits.length < 4 ? capacity - bits.length : 4;
    appendBits(0, terminator);
    while (bits.length % 8 != 0) {
      bits.add(false);
    }
    final data = <int>[];
    for (var i = 0; i < bits.length; i += 8) {
      var byte = 0;
      for (var j = 0; j < 8; j++) {
        byte = (byte << 1) | (bits[i + j] ? 1 : 0);
      }
      data.add(byte);
    }
    var pad = true;
    while (data.length < _dataCodewords) {
      data.add(pad ? 0xec : 0x11);
      pad = !pad;
    }
    final divisor = _reedSolomonDivisor(_eccCodewords);
    final codewords = [...data, ..._reedSolomonRemainder(data, divisor)];

    final modules = List.generate(size, (_) => List.filled(size, false));
    final function = List.generate(size, (_) => List.filled(size, false));
    void setFunction(int x, int y, bool dark) {
      modules[y][x] = dark;
      function[y][x] = true;
    }

    void finder(int centerX, int centerY) {
      for (var dy = -4; dy <= 4; dy++) {
        for (var dx = -4; dx <= 4; dx++) {
          final x = centerX + dx;
          final y = centerY + dy;
          if (x < 0 || y < 0 || x >= size || y >= size) continue;
          final radius = dx.abs() > dy.abs() ? dx.abs() : dy.abs();
          setFunction(x, y, radius != 2 && radius != 4);
        }
      }
    }

    finder(3, 3);
    finder(size - 4, 3);
    finder(3, size - 4);
    for (var i = 0; i < size; i++) {
      if (!function[6][i]) setFunction(i, 6, i.isEven);
      if (!function[i][6]) setFunction(6, i, i.isEven);
    }
    for (final centerY in const [6, 30]) {
      for (final centerX in const [6, 30]) {
        if (function[centerY][centerX]) continue;
        for (var dy = -2; dy <= 2; dy++) {
          for (var dx = -2; dx <= 2; dx++) {
            setFunction(
              centerX + dx,
              centerY + dy,
              (dx.abs() > dy.abs() ? dx.abs() : dy.abs()) != 1,
            );
          }
        }
      }
    }

    void drawFormat(int mask) {
      final data = (1 << 3) | mask; // Error-correction level L.
      var remainder = data;
      for (var i = 0; i < 10; i++) {
        remainder = (remainder << 1) ^ (((remainder >> 9) & 1) * 0x537);
      }
      final format = ((data << 10) | remainder) ^ 0x5412;
      bool bit(int index) => ((format >> index) & 1) != 0;
      for (var i = 0; i <= 5; i++) {
        setFunction(8, i, bit(i));
      }
      setFunction(8, 7, bit(6));
      setFunction(8, 8, bit(7));
      setFunction(7, 8, bit(8));
      for (var i = 9; i < 15; i++) {
        setFunction(14 - i, 8, bit(i));
      }
      for (var i = 0; i < 8; i++) {
        setFunction(size - 1 - i, 8, bit(i));
      }
      for (var i = 8; i < 15; i++) {
        setFunction(8, size - 15 + i, bit(i));
      }
      setFunction(8, size - 8, true);
    }

    drawFormat(0); // Reserves the format modules before data placement.
    var bitIndex = 0;
    for (var right = size - 1; right >= 1; right -= 2) {
      if (right == 6) right = 5;
      final upward = ((right + 1) & 2) == 0;
      for (var vertical = 0; vertical < size; vertical++) {
        final y = upward ? size - 1 - vertical : vertical;
        for (var offset = 0; offset < 2; offset++) {
          final x = right - offset;
          if (function[y][x]) continue;
          final raw =
              bitIndex < codewords.length * 8 &&
              ((codewords[bitIndex >> 3] >> (7 - (bitIndex & 7))) & 1) != 0;
          modules[y][x] = raw ^ ((x + y).isEven); // Mask pattern 0.
          bitIndex++;
        }
      }
    }
    drawFormat(0);
    return _QrCode(modules);
  }

  static List<int> _reedSolomonDivisor(int degree) {
    final result = List.filled(degree, 0)..[degree - 1] = 1;
    var root = 1;
    for (var i = 0; i < degree; i++) {
      for (var j = 0; j < degree; j++) {
        result[j] = _multiply(result[j], root);
        if (j + 1 < degree) result[j] ^= result[j + 1];
      }
      root = _multiply(root, 2);
    }
    return result;
  }

  static List<int> _reedSolomonRemainder(List<int> data, List<int> divisor) {
    final result = List.filled(divisor.length, 0);
    for (final byte in data) {
      final factor = byte ^ result[0];
      for (var i = 0; i < result.length - 1; i++) {
        result[i] = result[i + 1];
      }
      result[result.length - 1] = 0;
      for (var i = 0; i < result.length; i++) {
        result[i] ^= _multiply(divisor[i], factor);
      }
    }
    return result;
  }

  static int _multiply(int x, int y) {
    var z = 0;
    for (var i = 7; i >= 0; i--) {
      z = (z << 1) ^ ((z >> 7) * 0x11d);
      z ^= ((y >> i) & 1) * x;
    }
    return z;
  }
}
