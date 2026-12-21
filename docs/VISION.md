# Vision input and cross-checking

Status: 2026-12-21. Qwen4 has a vision encoder; `mirai ask --image` and `--screenshot`
work, and `mirai chat` can queue images with `/image PATH`, `/clip` or Ctrl+V (Wayland clipboard).
The CLI checks `/v1/models` and refuses images when the server declares image input
unsupported.

## What is not trustworthy

- OCR-like reading by the model can be wrong (a clean “OK” was read as “ОК” / “Ŋ” in test
  runs). The model may also try to open an image from the sandbox instead of using the
  attached image; the prompt now says not to, but this is not a guarantee.
- The harness labels the answer as unverified when an image was attached. There is no
  deterministic verifier for arbitrary image content.
- `mmproj` only proves that the image was accepted; it says nothing about the reading.

## Cross-check options

1. **Prefer text to screenshots.** For IDA/decompiler/editor screenshots, copy the text or
   export the function. Text goes through the normal checks and references. This is the
   strongest fix.
2. **OCR as a second opinion.** [Tesseract](https://github.com/tesseract-ocr/tesseract)
   (with `tesseract-data-eng`/`tur`), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) or
   [DocTR](https://github.com/mindee/doctr) on a crop/upscale. Compare OCR text with the model's
   transcription; a mismatch is a warning, not a proof. OCR is weak on assembly/hex and dense UI text.
3. **Deterministic pixel checks** for simple questions (dominant color, dimensions, a
   region's bounds) with Pillow/ImageMagick or a small Python tool. This helps for diagrams
   and screenshots that ask about layout; it does not read prose.
4. **Second vision model for non-sensitive images.** The remote DeepSeek V4.1-Flash route
   supports image input and can act as a referee for public/benign screenshots. Do not send
   malware, personal data or NDA-covered screenshots to a remote API.
5. **Image eval set.** Store a handful of reference screenshots (synthetic or public)
   with expected transcriptions/colors, and run them before trusting a new vision model.

At the moment `tesseract` is not installed on Nyx. The next concrete step would be an
optional `--ocr` path: run OCR when available, append its text as a labelled second source,
and keep the final claim marked unverified unless the text can be checked against the
reference pack. This is a proposal, not implemented.
