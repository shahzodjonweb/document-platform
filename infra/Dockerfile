FROM python:3.13-slim-bookworm@sha256:2325bb286ec344af3e5898cc224b5844e2707ac6e26b1632516fd3edc84a5e26
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
WORKDIR /app
# Document scanner weights (~126 MB), pinned by size and SHA-256 in
# models.json, in their own layer and outside /app: root-owned, read-only,
# never touched by the chown below. Runtime needs no network for them.
COPY processors/scanner/models.json /tmp/scanner/models.json
COPY scripts/fetch_scanner_models.py /tmp/scanner/fetch_scanner_models.py
RUN python -I /tmp/scanner/fetch_scanner_models.py --manifest /tmp/scanner/models.json \
        --dest /opt/docmaster/scanner-models \
    && chmod -R a=rX /opt/docmaster/scanner-models && rm -rf /tmp/scanner
ENV SCANNER_MODELS=/opt/docmaster/scanner-models
# The PdfCraft binary (~84 MB) and its licences, pinned by size and SHA-256 in
# manifest.json and fetched for this image's architecture: the same rules as
# the scanner weights. Nothing runs it until the editor's flags turn it on.
COPY processors/pdfcraft/manifest.json /tmp/pdfcraft/manifest.json
COPY scripts/fetch_pdfcraft.py /tmp/pdfcraft/fetch_pdfcraft.py
RUN python -I /tmp/pdfcraft/fetch_pdfcraft.py --manifest /tmp/pdfcraft/manifest.json \
        --dest /opt/docmaster/pdfcraft \
    && rm -rf /tmp/pdfcraft
ENV DOCMASTER_PDFCRAFT_BIN=/opt/docmaster/pdfcraft/pdfcraft-cli
COPY requirements.lock ./
# The scanner must run on the CPU build of onnxruntime and headless OpenCV;
# the GPU wheel or another OpenCV build arriving through a dependency (names
# compared after PEP 503 normalisation) fails the build.
# antiword reads an old Word .doc a category is made from (processors/
# source_text.py): a small package, milliseconds a file, no network. The build
# fails without it or its UTF-8 mapping, which every run of it names.
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr libreoffice-writer libreoffice-impress fonts-dejavu-core fonts-noto-core antiword \
    && rm -rf /var/lib/apt/lists/* \
    && command -v antiword && test -f /usr/share/antiword/UTF-8.txt \
    && pip install --no-cache-dir -r requirements.lock \
    && python -c "import importlib.metadata as m, re, sys; found = {re.sub(r'[-_.]+', '-', d.metadata['Name']).lower() for d in m.distributions()} & {'onnxruntime-gpu', 'opencv-python', 'opencv-contrib-python', 'opencv-contrib-python-headless'}; sys.exit(f'Forbidden packages installed: {sorted(found)}' if found else 0)" \
    && useradd --create-home --uid 10001 docmaster
COPY --chown=docmaster:docmaster . .
RUN mkdir -p /data/private /data/static && chown -R docmaster:docmaster /data /app
USER docmaster
# Every preview picture (the bot's design cards, the design and CV picker tiles),
# drawn here once so production only serves files: drawing on request cost the
# server seconds of CPU a picture (apps/studio/previews.py). The init container's
# collectstatic copies them to the gateway. A picture that cannot be drawn fails
# the build. The key only satisfies settings; nothing here signs anything.
RUN SECRET_KEY=image-build-previews-only python manage.py build_previews
EXPOSE 8000
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "2", "--timeout", "120", "--access-logfile", "-", "--access-logformat", "%(h)s %(t)s %(m)s %(U)s %(s)s %(b)s"]
