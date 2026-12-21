# Feature coverage

All 132 IDs remain assigned to their original owner ticket. No production release is approved.

- `implemented_local`: implemented behavior with local artifact/API/browser evidence.
- `provider_dependent`: implemented provider/authoring path; live task quality requires configuration and evaluation.
- `partial`: specific remaining behavior or acceptance limitation is recorded in the JSON report.
- `gated`: no implementation acceptance evidence recorded.
- `retired`: taken out of the product at the owner's decision; the ID keeps its ticket and nothing implements it.

| Feature ID | Ticket | Local status | Production |
|---|---|---|---|
| `pdf.compress` | R1A-05 | implemented_local | disabled |
| `pdf.compression_preview` | R1A-05 | implemented_local | disabled |
| `pdf.images_to_pdf` | R1A-04 | implemented_local | disabled |
| `pdf.image_layout` | R1A-04 | implemented_local | disabled |
| `pdf.to_images` | R1A-04 | implemented_local | disabled |
| `pdf.merge` | R1A-03 | implemented_local | disabled |
| `pdf.split` | R1A-03 | implemented_local | disabled |
| `pdf.extract_pages` | R1A-03 | implemented_local | disabled |
| `pdf.delete_pages` | R1A-03 | implemented_local | disabled |
| `pdf.reorder` | R1A-03 | implemented_local | disabled |
| `pdf.rotate` | R1A-03 | implemented_local | disabled |
| `convert.word_to_pdf` | R1A-06 | implemented_local | disabled |
| `convert.pptx_to_pdf` | R1A-06 | implemented_local | disabled |
| `convert.pdf_to_docx` | R1B-02 | implemented_local | disabled |
| `convert.pdf_to_xlsx` | R1B-02 | implemented_local | disabled |
| `ocr.extract_text` | R1B-01 | implemented_local | disabled |
| `ocr.searchable_pdf` | R1B-01 | implemented_local | disabled |
| `pdf.protect` | R1A-06 | implemented_local | disabled |
| `pdf.unlock_known` | R1A-06 | implemented_local | disabled |
| `batch.convert` | R1B-03 | implemented_local | disabled |
| `batch.compress` | R1B-03 | implemented_local | disabled |
| `batch.image_sets` | R1B-03 | implemented_local | disabled |
| `workflow.saved` | R1B-03 | implemented_local | disabled |
| `workflow.reuse` | R1B-03 | implemented_local | disabled |
| `capacity.file_size` | R1A-08 | implemented_local | disabled |
| `capacity.monthly` | R0-05 | implemented_local | disabled |
| `capacity.queue` | R1A-09 | implemented_local | disabled |
| `ai.pdf_topic` | R2A-02 | provider_dependent | disabled |
| `ai.pdf_text` | R2A-02 | provider_dependent | disabled |
| `ai.pdf_sources` | R2A-02 | provider_dependent | disabled |
| `ai.cv` | R2A-08 | provider_dependent | disabled |
| `ai.pptx` | R2A-03 | provider_dependent | disabled |
| `ai.source_to_slides` | R2A-03 | provider_dependent | disabled |
| `ai.speaker_notes` | R2A-03 | implemented_local | disabled |
| `ai.language` | R2A-01 | implemented_local | disabled |
| `ai.length_style` | R2A-01 | implemented_local | disabled |
| `ai.outline` | R2A-01 | implemented_local | disabled |
| `template.basic` | R2A-04 | implemented_local | disabled |
| `template.professional` | R2A-04 | implemented_local | disabled |
| `template.branding` | R2A-04 | implemented_local | disabled |
| `ai.images` | R2A-04 | provider_dependent | disabled |
| `ai.rewrite` | R2A-05 | provider_dependent | disabled |
| `ai.regenerate_slide` | R2A-05 | provider_dependent | disabled |
| `export.generated_pdf` | R2A-02 | implemented_local | disabled |
| `export.generated_pptx` | R2A-03 | implemented_local | disabled |
| `study.summary` | R2B-01 | provider_dependent | disabled |
| `study.definitions` | R2B-01 | provider_dependent | disabled |
| `study.flashcards` | R2B-01 | provider_dependent | disabled |
| `study.quiz` | R2B-01 | provider_dependent | disabled |
| `study.answer_key` | R2B-01 | provider_dependent | disabled |
| `study.exam_pack` | R2B-02 | provider_dependent | disabled |
| `study.pdf_qa` | R2B-01 | provider_dependent | disabled |
| `study.handwriting` | R2B-02 | provider_dependent | disabled |
| `study.report_format` | R2B-02 | provider_dependent | disabled |
| `study.references` | R2B-02 | provider_dependent | disabled |
| `study.writing_feedback` | R2B-02 | provider_dependent | disabled |
| `study.revision_plan` | R2B-02 | provider_dependent | disabled |
| `school.explain` | R2B-03 | provider_dependent | disabled |
| `school.examples` | R2B-03 | provider_dependent | disabled |
| `school.hints` | R2B-03 | provider_dependent | disabled |
| `school.check_attempt` | R2B-03 | provider_dependent | disabled |
| `school.similar_problems` | R2B-03 | provider_dependent | disabled |
| `school.worksheets` | R2B-03 | provider_dependent | disabled |
| `school.reading` | R2B-03 | provider_dependent | disabled |
| `school.vocabulary` | R2B-03 | provider_dependent | disabled |
| `school.weekly_pack` | R2B-04 | provider_dependent | disabled |
| `school.adaptive` | R2B-04 | provider_dependent | disabled |
| `school.results` | R2B-04 | implemented_local | disabled |
| `school.weak_topics` | R2B-04 | implemented_local | disabled |
| `school.project_outline` | R2B-05 | provider_dependent | disabled |
| `school.project_slides` | R2B-05 | provider_dependent | disabled |
| `school.poster` | R2B-05 | provider_dependent | disabled |
| `school.adult_mode` | R2B-03 | implemented_local | disabled |
| `teacher.lesson_plan` | R2B-06 | provider_dependent | disabled |
| `teacher.lesson_pack` | R2B-06 | provider_dependent | disabled |
| `teacher.worksheet` | R2B-06 | provider_dependent | disabled |
| `teacher.homework` | R2B-06 | provider_dependent | disabled |
| `teacher.mcq` | R2B-07 | provider_dependent | disabled |
| `teacher.written_test` | R2B-07 | provider_dependent | disabled |
| `teacher.answer_key` | R2B-07 | provider_dependent | disabled |
| `teacher.variants` | R2B-07 | provider_dependent | disabled |
| `teacher.differentiated` | R2B-07 | provider_dependent | disabled |
| `teacher.reading_level` | R2B-06 | provider_dependent | disabled |
| `teacher.syllabus` | R2B-06 | provider_dependent | disabled |
| `teacher.rubric` | R2B-07 | provider_dependent | disabled |
| `teacher.feedback` | R2B-07 | provider_dependent | disabled |
| `teacher.suggest_marks` | R2B-07 | provider_dependent | disabled |
| `teacher.saved_templates` | R2B-08 | implemented_local | disabled |
| `teacher.branding` | R2B-08 | implemented_local | disabled |
| `teacher.separate_exports` | R2B-08 | implemented_local | disabled |
| `teacher.share_materials` | R2B-08 | implemented_local | disabled |
| `ielts.writing_check` | R2B-10 | provider_dependent | disabled |
| `ielts.mock_exam` | R2B-10 | provider_dependent | disabled |
| `ielts.library` | R2B-10 | implemented_local | disabled |
| `editor.visual` | R3-01 | implemented_local | disabled |
| `editor.add_text` | R3-02 | implemented_local | disabled |
| `editor.highlight` | R3-02 | implemented_local | disabled |
| `editor.annotate` | R3-02 | implemented_local | disabled |
| `editor.fill_forms` | R3-02 | implemented_local | disabled |
| `editor.signature_image` | R3-02 | implemented_local | disabled |
| `editor.existing_text` | R3-03 | implemented_local | disabled |
| `editor.insert_images` | R3-03 | implemented_local | disabled |
| `editor.replace_images` | R3-03 | implemented_local | disabled |
| `editor.redact` | R3-04 | implemented_local | disabled |
| `editor.form_templates` | R3-05 | implemented_local | disabled |
| `editor.batch_forms` | R3-05 | implemented_local | disabled |
| `editor.export` | R3-02 | implemented_local | disabled |
| `bot.upload_forward` | R1A-07 | implemented_local | disabled |
| `auth.telegram` | R0-03 | partial | disabled |
| `bot.detect_actions` | R1A-07 | implemented_local | disabled |
| `profile.modes` | R0-02 | implemented_local | disabled |
| `profile.locale` | R0-02 | implemented_local | disabled |
| `profile.preferences` | R1A-08 | implemented_local | disabled |
| `files.previews` | R1A-01 | implemented_local | disabled |
| `jobs.progress` | R1A-02 | implemented_local | disabled |
| `jobs.errors_retry` | R1A-02 | implemented_local | disabled |
| `jobs.history` | R1A-02 | implemented_local | disabled |
| `files.no_watermark` | R1A-09 | implemented_local | disabled |
| `files.retention` | R1A-01 | implemented_local | disabled |
| `usage.balance` | R0-05 | implemented_local | disabled |
| `billing.quote` | R0-05 | implemented_local | disabled |
| `billing.failure_restore` | R0-05 | implemented_local | disabled |
| `billing.stars` | R1B-05 | retired | disabled |
| `billing.subscription` | R1B-05 | implemented_local | disabled |
| `billing.task_pack` | R1B-06 | implemented_local | disabled |
| `billing.ai_topup` | R2A-06 | implemented_local | disabled |
| `support.standard` | R0-07 | implemented_local | disabled |
| `support.priority` | R1B-07 | implemented_local | disabled |
| `billing.trial` | R1B-06 | implemented_local | disabled |
| `growth.referral` | R1B-08 | implemented_local | disabled |
| `growth.sponsor` | R1B-08 | implemented_local | disabled |
| `growth.ad_free` | R1B-08 | implemented_local | disabled |

Detailed evidence and limitations: [feature-status.json](feature-status.json).
