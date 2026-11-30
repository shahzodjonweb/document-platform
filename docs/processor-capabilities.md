# Processor capability contract

The real engine implementations below have local artifact tests. This is engine evidence, not an R1A/R1B release declaration. API policy and release flags are authoritative, including the optional Office runtime and production containment gates. All 128 catalog IDs remain tracked by the platform catalog; capabilities not listed here do not have a processor.

`inspect_file_sandbox(path, password=None)` verifies private input and returns MIME, bytes, kind, pages, encryption state, displayed page_sizes, safe form_fields and image_counts. Password-protected PDFs without a supplied password return `page_count=null` and `password_required=true`; do not quote unknown pages. `normalize_parameters(feature_id, parameters, input_metadata)` validates only metadata/settings and never opens files. `execute_sandbox(feature_id, input_paths, parameters, output_dir, secret=None)` returns a plain JSON-compatible manifest:

```json
{"artifacts":[{"path":"/private/attempt/result.pdf","name":"result.pdf","mime_type":"application/pdf","page_count":3,"size_bytes":2048}],"actual_page_units":3,"no_op":false,"metadata":{"engine_versions":{}}}
```

Paths are internal trusted worker values, never client parameters or public API output. Each execution requires a new empty private directory. Files and archives are reopened before success. `ProcessorError.code` is safe to translate; raw parser exceptions, document data and secrets are suppressed.

| Catalog ID | Parameters (additional keys rejected) | Local behavior |
| --- | --- | --- |
| `pdf.merge` | `{}`; at least two ordered PDFs | One merged PDF, input order preserved. |
| `pdf.compress` | `{}` | Lossless structural compression; savings metadata, original bytes/no charge if <1% reduction. |
| `pdf.split` | `ranges?: ["1-2","3"]` | One PDF per range; defaults to individual pages. |
| `pdf.extract_pages` | `pages: "3,1-2"` | Selected pages in specified order. |
| `pdf.delete_pages` | `pages: "2,4-5"` | Remaining pages; deleting every page rejected. |
| `pdf.reorder` | `order: [3,1,2]` | Exactly one instance of every input page required. |
| `pdf.rotate` | `pages: "all"`, `angle: 90` | Angle 90/180/270 degrees; selected page rotations preserved otherwise. |
| `pdf.images_to_pdf` | `paper_size: "fit"`, `orientation: "auto"`, `margin: 0`, `ai_scan: false` | PNG/JPEG/WebP in input order. With `ai_scan` off (the default) every photo goes in as it was sent and the scanner never runs. With `ai_scan: true` every photo goes through the document scanner; only a written page is changed (the retired `auto_crop`/`enhance_text` keys are rejected like any unknown setting; only `create_quote` still drops them, with a warning in the log, for web tabs opened before they were retired). Fit gives a scanned page its matched sheet (A4, Letter or Legal) and other images an 842 pt long edge with no added border; explicit margins are added around it. Paper fit/A4/Letter/original; orientation auto/portrait/landscape; margin 0..72 pt. Original means 72 dpi/pixel size plus margins, except that a scanned page uses its matched sheet. EXIF orientation and alpha handling. |
| `pdf.to_images` | `format: "png"`, `dpi: 96`, `pages: "all"` | PNG/JPG; 72..200 dpi. Safe ZIP in selected page order, each page decoded after rendering. |
| `pdf.protect` | `{}` plus separate ephemeral secret | AES-256 using owner-scoped encrypted ten-minute handles; deletion on settlement/expiry is tested. |
| `pdf.unlock_known` | `{}` plus separate ephemeral secret | Uses the supplied password through an encrypted short-lived handle; wrong password fails without disclosure. |
| `convert.word_to_pdf` | `{}` | DOCX through detected LibreOffice; bounded PDF preflight supplies actual page count. Qualified local alpha runtime only. |
| `convert.pptx_to_pdf` | `{}` | PPTX through detected LibreOffice; actual PDF pages are checked. Qualified local alpha runtime only. |

Page selections are one-based `1,3-5` strings or `all`; duplicates, descending/out-of-bound ranges and empty results are rejected. Split output page totals cannot exceed 1,000. Input/output page units equal `max(total input pages, total output pages)`. For no-op compression, the manifest still records processed pages for diagnostics but the domain MUST settle zero user units.

`pdf.compression_preview` and `pdf.image_layout` are support/UI catalog IDs backed by the compress metadata and image-layout parameter schema, not independently billable processing endpoints. `files.no_watermark` is an output policy: no platform watermark is introduced. No overlay is represented as true editing or redaction.

Images-to-PDF scanning runs locally in the sandbox child with ONNX Runtime and
OpenCV (`processors/scanner/`, the code published as open-doc-scanner), without
an AI provider or OCR call. One fixed chain runs on every photo:

1. Page detection: DocAligner's corner heatmap model, with tuned rules for
   padded, cut-off, small and folded pages and a zoomed second look.
2. Document check (`evidence.py`): only a written page is taken. A photo with
   no writing inside the outline, an appliance or panel, the inner table of a
   larger sheet (writing lost outside) or two sheets merged into one is
   returned untouched.
3. Dewarping with UVDoc; the page is snapped to A4, Letter or Legal when its
   measured shape is within 7% (explicit A4/Letter forces that sheet). Corners
   outside the photo are filled white; missing writing is never reconstructed.
4. AI text upscaling (Intel text-image-super-resolution-0001) to about 2200 px
   on the long side, at most 2x.
5. Shadow removal with GC-Net, then the paper made neutral white, and a final
   look (folds, thumbs, clarity, bold text, tone).

Photos longer than 3000 px are reduced to 3000 px (area resampling) before the
scan; smaller ones are scanned as uploaded, and images under 96 px are never
scanned. A photo that is not a written page gets no effect at all: an upright
plain JPEG upload is embedded as its own DCT stream with every APP/COM segment
removed, however well it would deflate, and other uploads keep their pixels.
A scanned page is always embedded as a metadata-free JPEG (quality 88, full
chroma); other pages that deflate well stay lossless Flate and pages with
camera grain become JPEG. Original inputs keep the 40 MP limit. If the scan of
a photo fails at run time (OpenCV, ONNX Runtime, a bad value or memory), that
photo is kept as uploaded, the job still succeeds and the worker logs the
count (`image_processing.scan_failures`); a missing model file fails the job.

Under the default `fit` layout a scanned page is placed on its matched sheet in
its own orientation with uniform fitting; a scanned page without a matched sheet
and every other image keep the 842 pt fit. Explicit A4, Letter, orientation and
margin choices remain honored. A runtime error inside the scan leaves that photo
untouched and is logged; a missing model file fails the job as
`processing_failed`, a deployment fault the container smoke check catches. The
weights are pinned by size and SHA-256 in `processors/scanner/models.json`,
fetched into the image at build time (`scripts/fetch_scanner_models.py`) and read
from `SCANNER_MODELS`; nothing is downloaded at runtime. The child runs the
networks and OpenCV on two threads (`SCANNER_THREADS`), with byte-identical
pages to one thread; models load once per child, on the first photo. The
worker's wall-clock and CPU budget scale with the number of photographs (60 s
plus 10 s per image, capped at 450 s). Internal `image_processing` metadata holds
per-page `document_detected` and matched `sheet`, the number of document pages,
effective paper sizes and placement coordinates, without document text.

`tests/test_document_scanner.py`, `tests/test_image_scanning.py`,
`tests/test_image_scanning_a4_layout.py`, `tests/test_image_scanning_api.py` and
`tests/test_bot_image_scanning.py` cover the scanner, artifacts, layouts, quotes,
jobs and the bot. Service verification sends a generated document photo, an
ordinary photo and anonymized curved gray, tinted and held dense paper through
the actual HTTP/queue/worker/download path and checks the resulting PDF pixels:
a uniformly fitted A4, Letter or Legal canvas, a sheet-shaped page rebuilt
larger than photographed on white paper, all corner and side writing, the blue
stamp, pen stroke and barcode, and the ordinary photo's pixels unchanged.
Previously generated PDFs are
immutable; scanning changes apply to new image conversions.

## Evidence and open qualification

Run `DEBUG=1 .venv/bin/python -m pytest tests/test_processors.py tests/test_office_processors.py tests/test_advanced_processors.py -q` from document-platform. Last local result: 58 passed (2026-09-23). Fixtures test actual page text/order, dimensions/rotation, selected ranges, compression/no-op exact bytes, pixel colors after image PDF rendering, reopened PNG/JPG ZIP members, corrupt/active documents, traversal/macros/archive bombs/pixel limits, secret non-disclosure and AES roundtrip, and child-process execution. Generated examples can be rendered with PDFium; tests assert pixels as well as PDF structure.

A two-page [merge fixture](../processors/evidence/sample-merged.pdf) and its [first-page render](../processors/evidence/sample-merged.png) are retained as evidence. The Poppler render was visually inspected for complete text, spacing and absence of clipping. It contains only synthetic application test copy.

Production containment and supported stable Office qualification remain gated. OCR, editable text/table conversion and visual editor operations now have local artifact evidence and truthful quality limits below; API policy remains authoritative.

## Office preflight and local qualification

The trusted `DOCMASTER_SOFFICE_BIN` environment setting (formerly `PDFMASTER_SOFFICE_BIN`, still read as a fallback by `processors/env.py`) optionally selects a deployment executable; otherwise detection uses `libreoffice`/`soffice` on PATH and a bounded `--version` probe. No client parameter can select an executable. On this host, the bundled runtime is `LibreOfficeDev 26.8.0.0.alpha0` (build `2c87e51eeaa2b413ff4ae097b2705eea1995d8e5`), explicitly marked `development_only=true`. This alpha build is not qualified for production.

Inspection converts accepted DOCX/PPTX into a temporary private PDF, validates it, records `preflight_kind=libreoffice_pdf` and exact output `page_count`, and deletes all preflight/profile files. Inspection uses a 90-second outer limit; each Office invocation has a 60-second limit. Execution converts the unchanged original again; domain settlement cannot exceed the confirmed maximum. Other Office types, macros, external relationships and embedded objects remain unsupported.

Synthetic sources are retained at `processors/fixtures/office-multilingual.docx` and `.pptx`; each has three pages/slides for English, Uzbek Latin and Russian. Native editable PPTX text/shapes and DOCX paragraphs/table/page breaks were used, with bundled Noto Sans fonts. Actual converted PDFs and all six inspected page renders are under `processors/evidence/office/`. Independent concurrent conversions with separate profiles and real text/page-count checks pass. Password handle confidentiality, ownership, deletion and expiry restoration are additionally verified by the platform/adversarial suites.

The committed DOCX/PPTX files are self-contained synthetic fixtures. The optional `processors/fixtures/build/create-slides.mjs` source used the Codex workspace's artifact-tool package to author editable slide objects; it is not a runtime dependency or a production generation adapter. Normal processor tests consume the committed fixture bytes and need only the locked Python packages plus an available Office binary for the optional conversion tests.

## Category sources: text and old Word files

`inspect_file(..., sources=True)` (`inspect_file_sandbox(..., sources=True)`) is used only for a file uploaded with the bot-internal purpose `ai_source`: a source an AI PDF or AI Slides of a chosen category is made from. The public upload endpoint refuses that purpose, and every other upload, including the `notes.txt` refusal, is unchanged. An `ai_source` upload is a PDF, `.docx`, `.doc` or `.txt` and nothing else: any other name, or bytes of any other kind (a picture named `.pdf`), is `unsupported_file`. Only then:

- a `.txt` whose bytes decode is kind `text`, `text/plain`. Decoding is a byte-order mark (UTF-8, UTF-16 LE/BE), then strict UTF-8, then UTF-8 with a few broken bytes (well-formed multibyte characters at least ten times the breaks; at most one break per 1,000 characters, or a single one, is taken with U+FFFD there, more is refused, never read as Windows-1251; a file whose only break is its cut-short last character is UTF-8 however short), then Windows-1251 (its one undefined byte, 0x98, taken as U+FFFD) when at least 95% of the high bytes that differ between Windows-1251 and Windows-1252 are Cyrillic letters and most of them are not inside Latin words. A NUL, control characters in more than 1% of the text, or bytes that fit none of these is `unsupported_type`. A file over 12,000,000 bytes (1,000 parts of 3,000 characters at four bytes a character) is `page_limit` without being decoded;
- a `.doc` that is a compound file with a `WordDocument` stream starting with Word's identifier is kind `doc`, `application/msword`. A Visual Basic storage anywhere in it (`Macros`, `VBA`, `_VBA_PROJECT_CUR`) is `active_content_unsupported`; any other compound file, RTF or damaged structure is `unsupported_type`. Its text is read by antiword (`DOCMASTER_ANTIWORD_BIN`, else `antiword` on PATH) inside the inspection child, with `-m UTF-8.txt -w 0`, a throw-away `HOME` and a 30-second limit. Without antiword the page count is null and the upload is refused as `conversion_preflight_unavailable`, as a `.docx` is without LibreOffice. A failed run is `invalid_file`; a timeout `processor_timeout`;
- a `.docx` or `.pptx` may carry hyperlinks, as for `cv_source`; such a file is still refused by every file tool.

The page count of a text or `.doc` file is the number of parts `processors/source_text.pages` cuts its text into: at most 3,000 characters each, cut at paragraph ends, a longer paragraph at sentence ends. The same function cuts the excerpts the model is shown, so the two source-page checks of a draft agree. Cutting walks the text and keeps only the part being filled, as it runs in the bot's 384 MiB container; the count refuses a text with more than 3,000,000 characters other than spaces before cutting it, and stops at part 1,001. A file with no words is one page; the draft made from it says nothing could be read. antiword is installed in `infra/Dockerfile` and in CI, both of which fail without it; tests that need the real binary skip where it is absent.

## OCR and editable conversions

The following engines are implemented locally. OCR uses installed Tesseract 5.5.2 and vendored official Apache-2.0 tessdata_fast English, Russian and Uzbek models at commit `87416418657359cb625c412a48b6e1d6d41c29bd`. Source URLs, full SHA-256 checksums and byte sizes are in `processors/assets/tessdata/manifest.json`; only trusted deployment configuration may choose the executable. Printed text is qualified; handwriting and arbitrary source quality are not promised.

| Catalog ID | Parameters | Output and limitations |
| --- | --- | --- |
| `ocr.extract_text` | `language="eng"`, `pages="all"`, `dpi=200` | Actual recognized UTF-8 text. Languages eng/rus/uzb/eng+rus/eng+uzb/eng+rus+uzb; 150..300 dpi. Empty recognition fails without success settlement. |
| `ocr.searchable_pdf` | same | Actual raster PDF with Tesseract searchable text layer; reopens and validates every generated page. |
| `convert.pdf_to_docx` | `mode="text"`, `language="eng"`, `pages="all"` | Native text becomes editable paragraphs; explicit `mode="ocr"` for scans. Reflowed layout, no claim of source layout reproduction. Cyrillic paragraph roundtrip is tested. |
| `convert.pdf_to_xlsx` | `strategy="lines"`, `pages="all"` | Native PDF tables via pdfplumber; `strategy="text"` also supported. Each table gets a worksheet, cells are literal strings to prevent spreadsheet formula injection. Scan/table-structure recognition is not implied. No detected tables fails explicitly. |

Local tests check English, Russian and Uzbek OCR phrases, real searchable text plus page image, editable Cyrillic DOCX without screenshot substitution, and XLSX cells including formula-looking values reopened as strings. The long-term quality dataset and handwriting remain open qualification work.

## Editor command contract

All editor requests use `{commands:[...], accept_rasterization:false}` with at most 100 commands; a saved draft measures at most 100,000 bytes of compact UTF-8 JSON (`payload_bytes`, `apps/core/policy.py`), and the document's `limits` says so to the client. Coordinates are PDF points from the **displayed top-left**; page indices start at 1. `page_sizes` metadata supplies displayed width/height. Cropped/nonzero-origin page geometry currently fails explicitly; ordinary rotations are normalized. Additional input images are ordered after the source PDF at `input_index` 1 and higher; existing page `image_index` starts at 0. There are no client filesystem paths or executable settings.

| Catalog ID | Command types and main fields |
| --- | --- |
| `editor.visual` | Composes the supported commands below. Domain must authorize each `COMMAND_FEATURES` mapping, not just the visual-editor shell. |
| `editor.add_text` | `add_text`: page,x,y,text,font_size=16,color="#000000". Unicode Noto Sans embedded. |
| `editor.highlight` | `highlight`: page,x,y,width,height,color="#FFFF00". Native PDF highlight annotation. |
| `editor.annotate` | `note`: page,x,y,text; `draw`: page,points=[[x,y],...],color,stroke_width=2. |
| `editor.fill_forms` | `fill_form`: field,value. Keeps canonical editable AcroForm values with embedded Unicode text appearances; signed/XFA/password fields rejected. |
| `editor.signature_image` | `signature`: page,x,y,width,height,input_index. Visible image placement, no cryptographic signature claim. |
| `editor.insert_images` | `insert_image`: page,x,y,width,height,input_index. |
| `editor.existing_text` | `replace_text`: page,find,replacement. Actually mutates text operators; current support is ASCII text using standard Type1 Helvetica/Times/Courier. Complex subset encodings and Unicode replacement fail explicitly. |
| `editor.replace_images` | `replace_image`: page,image_index,input_index; `remove_image`: page,image_index. Mutates/removes real image XObjects; unsupported nested removals fail explicitly. |
| `editor.redact` | `redact`: page,x,y,width,height. Requires `accept_rasterization=true`, cannot be mixed with other edits in one export. |

A stored draft's send (`/editor/documents/{id}/quote` with `deliver`) blacks out page by page instead (`processors/blackout.py`). PdfCraft takes out the text, pictures, drawing, notes and fields under each box (`redact_mark` on the words a box was made for, found again inside it, else on the box; then `redact_apply`), after the notes and fields a box meets are drawn into the page and taken out. A page keeps that, and its other words stay text, only when no letter stands in a box, the page's text, its other notes and fields no longer say the words, nothing outside the boxes changed in a 150 dpi render and every box is black; a box over a picture, a page with words out of sight over a scan (OCR) and a box under another change of the send go straight to the raster path below, for that page alone. A check (`/editor/documents/{id}/blackout-check`, a free `text_check` task) runs the same stage beforehand, so the quote asks consent for exactly the pages that become pictures (`raster_pages`), and the send makes no other page a picture (`rasterization_consent_required`, nothing counted). Bookmarks go when a title says what went; tags, thumbnails and page metadata always. Behind the `vector_blackout` and `pdfcraft` switches; with either off every page with a box takes the raster path. Fixtures, residue and outside-the-box checks: `tests/test_blackout.py`.

Redaction from a command list sent whole rasterizes **every page** at 144 dpi, blacks out rectangles with a one-pixel edge expansion and creates a new PDF exclusively from the masked pixels. It copies no original content streams, forms, annotations, metadata trees or attachments. Reopened validation proves no recoverable PDF text/form tree; the fixture also reruns OCR and verifies the removed secret is absent while public text remains. This permanently sanitizes the exported PDF, while source uploads and earlier versions may still exist until explicitly deleted or retention expires. Every output reports that distinction. Rasterization loses editable text and forms; it is not hidden behind an overlay.

Visually inspected synthetic examples are in `docs/verification/advanced/`: `edited.png` shows real NEW text, English/Uzbek/Russian addition, highlight, note, filled Unicode form and drawn path; `redacted.png` shows the removed secret and visible remaining field content; output PDFs and a searchable OCR example are retained alongside the source. Reproduce with `.venv/bin/python processors/fixtures/build/advanced-evidence.py`.

## Handwritten-note provider boundary and generated layouts

`study.handwriting` now takes exactly one owned PNG/JPEG or one-page unencrypted
PDF. A bounded child produces a JPEG no larger than 1536 × 1536. The configured
vision-capable Responses model receives the image only after a confirmed quote;
local authoring does not claim handwriting recognition. Recognized model families
use conservative image-token bounds from the [official vision documentation](https://developers.openai.com/api/docs/guides/images-vision)
(checked 2026-09-23), added to the complete text/schema byte bound. Unknown model
families require explicit qualification instead of guessing their image cost.
The response must be a bounded transcription with explicit `[unclear]` markers
where uncertainty is declared; the resulting draft is editable and always carries
a human-review warning. Protocol tests use mocked provider responses with actual
rasterized inputs. Handwriting accuracy, language quality and provider cost have
not been evaluated against a live model.

Published paid presets `executive_report`, `compact_brief`, and `study_notes`
change real margins, typography, line spacing and page/slide decoration. The
server enforces `template.professional` eligibility. Generated PPTX removes the
unused binary printer-settings part inherited from python-pptx's template, so
reupload and Office conversion preserve the strict binary/active-content policy.
A real generated-PPTX → upload → PDF conversion test verifies multilingual text.

Synthetic multilingual lesson-pack evidence is in `docs/verification/packs/`:
English, Uzbek and Russian worksheet, private answer key, lesson plan, native
editable PPTX, LibreOffice-rendered slide PDF and inspected page PNGs. These show
provided text and questions; they are not provider-generated teaching material.
The five composite pack operations enforce named material slots and private
teacher-key roles. Local variants shuffle supplied items/options, differentiated
materials apply explicit scaffolding to supplied questions, and weekly packs
partition supplied questions; local mode does not invent a curriculum or infer
question difficulty. Live pack content still requires teacher review.


After a successful handwriting job, the server records encrypted source provenance.
Saving reviewed content/outline for that unchanged source marks the draft reviewed.
The next ordinary quote becomes a zero-AI-credit export of the saved text and never
calls the provider; changing the source clears this state. Public read-only booleans
`transcription_ready` and `transcription_reviewed` describe the state, and clients
cannot set the private provenance marker. Vision rasters are padded to a square
without cropping so extreme aspect ratios stay within the image-token bound.

Study flashcards render paired questions/answers and explanations; study answer
keys render answers, explanations and marks with a private user-document role.
Teacher answer keys retain a private teacher-key role. Teacher feedback, suggested
marks, rubrics, lesson plans and syllabi remain private, including when older
artifacts were mislabeled or already shared. Quote and settlement use one metering
helper: flashcards cost the configured per-started-ten-card tariff, and PDF Q&A
includes the configured base credit charge. Source/page labels are localized.
