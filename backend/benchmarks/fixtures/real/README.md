# Real vision evaluation fixtures

This set contains 30 legally clean JPEG fixtures and `labels.json`:

- three object scenes generated specifically for ViewSense with OpenAI ImageGen;
- three signs rendered locally with Pillow (`EXIT`, `ROOM 204`, and Arabic
  `مخرج الطوارئ`);
- clean, blurred, dark, overexposed, and EXIF-rotated variants of every scene.

There are no people, faces, private photos, or recordings. The ImageGen source
PNGs are intentionally kept only in gitignored `backend/.models/fixture_sources`.
The committed files can be regenerated with:

```powershell
$env:PYTHONPATH=".fixture-tools"
python -m benchmarks.generate_real_fixtures
```

On Pillow builds without libraqm, regeneration needs the fixture-only
`arabic-reshaper==3.0.0` and `python-bidi==0.6.7` packages. They are not backend
runtime dependencies.
