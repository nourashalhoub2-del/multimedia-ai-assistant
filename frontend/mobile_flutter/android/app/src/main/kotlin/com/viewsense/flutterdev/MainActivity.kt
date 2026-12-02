package com.viewsense.flutterdev

import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.android.RenderMode
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import android.content.Context
import android.media.AudioAttributes
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import android.os.VibrationEffect
import android.os.Vibrator

class MainActivity : FlutterActivity() {
    // Keep Flutter in Android's view composition during rotation. SurfaceView
    // cannot participate in view transforms and can expose a stretched old frame.
    override fun getRenderMode(): RenderMode = RenderMode.texture

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Rotation: crossfade to the new layout instead of rotating a snapshot
        // of the old portrait frame (which looks tilted and stretched).
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.JELLY_BEAN_MR2) {
            window.attributes = window.attributes.apply {
                rotationAnimation = WindowManager.LayoutParams.ROTATION_ANIMATION_CROSSFADE
            }
        }
    }

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "viewsense/warning_haptics")
            .setMethodCallHandler { call, result ->
                val vibrator = getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
                try {
                    when (call.method) {
                        "cancel" -> { vibrator?.cancel(); result.success(null) }
                        "vibrate" -> {
                            if (vibrator == null || !vibrator.hasVibrator()) {
                                result.error("no_vibrator", "Warning vibration unavailable", null)
                            } else {
                                val timings = when (call.argument<String>("pattern")) {
                                    "doorTwoShort" -> longArrayOf(0, 120, 120, 120)
                                    "signOneLong" -> longArrayOf(0, 300)
                                    "obstacleThreeShort" -> longArrayOf(0, 120, 120, 120, 120, 120)
                                    // Easy mode button tick: one short, reliable pulse.
                                    "tick" -> longArrayOf(0, 20)
                                    else -> null
                                }
                                if (timings == null) result.error("invalid_pattern", "Unknown warning pattern", null)
                                else {
                                    val attributes = AudioAttributes.Builder()
                                        .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
                                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
                                    if (Build.VERSION.SDK_INT >= 26) vibrator.vibrate(VibrationEffect.createWaveform(timings, -1), attributes)
                                    else vibrator.vibrate(timings, -1, attributes)
                                    result.success(null)
                                }
                            }
                        }
                        else -> result.notImplemented()
                    }
                } catch (error: Exception) {
                    result.error("vibration_failed", error.javaClass.simpleName, null)
                }
            }
    }
}
