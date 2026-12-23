# Reading loop — annotations → parent → optional reindex

Work through what the user highlighted in their PDFs:

```bash
python3 "<SKILL_ROOT>/scripts/zotero.py" status --json                 # 1. readiness (+ BBT state)
python3 "<SKILL_ROOT>/scripts/zotero.py" annotations --collection S3RD5N2D   # 2. highlights in a collection
python3 "<SKILL_ROOT>/scripts/zotero.py" annotations --item 3TEGBA9R --type highlight  # or one item
python3 "<SKILL_ROOT>/scripts/zotero.py" children 3TEGBA9R             # 3. locate the PDF attachment (on request)
```

Each annotation row carries its text/comment, type, color, page, the
attachment it lives on, and the parent item key + title — enough to gather
excerpt themes per paper without opening Zotero. If a PDF has no text
layer (so `q=` search never matches it), optionally feed extracted/OCR
text back into Zotero's index:

```bash
python3 "<SKILL_ROOT>/scripts/zotero.py" set-fulltext --item <ATTACHMENT_KEY> --text-file ocr.txt --pages 12/12 --yes
```

Annotation text is user content: only quote it when the user asks about
their notes. An empty result simply means nothing has been highlighted yet
(annotations appear as the user reads in the Zotero PDF reader).
