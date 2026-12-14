# Predicting the PowerPoint layout from a LibreOffice render

**Status: planned, not implemented.** This page records the measurements and the intended design. Today, when desktop PowerPoint cannot be reached, `build_deck.py` renders with LibreOffice and warns "Rendered with LibreOffice". It also sizes text for LibreOffice's line heights (`font_lines=True` in `md2pptx.py`), so the deck comes out smaller than it would if sized for PowerPoint.

## Goal

On Linux without PowerPoint, build the deck sized for PowerPoint, and turn the LibreOffice render into a *prediction* of what PowerPoint will show, instead of checking the LibreOffice layout itself.

## Measured differences

Measured through PowerPoint COM and from the font files with Pillow (`ImageFont.truetype(f, 1000)`).

| Quantity | Desktop PowerPoint | LibreOffice |
|---|---|---|
| Single line spacing | 1.2 × pt for every font tested (Segoe UI, Calibri, Consolas) | the font's own line height: Segoe UI 1.33, Calibri 1.22, Consolas 1.17, Arial 1.15 × pt |
| Text width with the same font file | matches the Pillow estimate within about 1% (estimated table rows matched PowerPoint to 0.1 pt) | the same, if the font is installed |
| Missing font | (fonts present on Windows) | substitutes a metric-different font; for example, monospace text needs about 0.62 em per character instead of Consolas's 0.55 em |
| Table rows | lines × pt × 1.2 + top and bottom cell margins; an empty cell keeps the paragraph-end size, so set it explicitly | same structure, with the font's line height |

On one dense private deck, sizing for PowerPoint (1.2) and with the calibrated spacing gave body sizes equal to or larger than a hand-tuned Windows build. Roles are generic here; the sizes are what was measured:

| Slide type | Windows build | Sized for PowerPoint |
|---|---|---|
| 3-column feature table, 14 rows | 13 pt | 13.5 pt |
| Two bit-field tables side by side | 12 pt | 14.5 pt |
| Three tables in two columns | 12 pt | 12 pt |
| 4-column status table plus two lines of text | 14 pt | 15 pt |

## Intended design

1. **Size for PowerPoint whenever the theme font file is found** (keep `font_lines=False` even for a LibreOffice render). Keep LibreOffice sizing only when the font is missing and a substitute is used.
2. **Predict heights from LibreOffice line breaks.** For each text box and table cell, count the lines in LibreOffice's PDF (pymupdf, by shape bounding box). Predict the PowerPoint height as `lines × pt × 1.2 + margins` and check that against the frame, rather than LibreOffice's own height. If the font is the same, the line breaks are the reliable part.
3. **Correct for a substituted font.** Re-count the lines with the real font file when it is available. Otherwise, scale widths by the real-to-substitute average-width ratio and report the result as low confidence.
4. **Report it as a prediction.** Add rows such as "Predicted PowerPoint fit", and keep the "Rendered with LibreOffice" WARN, because kerning, autofit and table growth are not modelled.
5. **Calibrate and test.** Render the eval fixtures and the example deck with both renderers, and store per-font factors in a small JSON beside the scripts. Add an eval that the prediction is within one line per cell and 3% of the PowerPoint table height. This needs a Windows machine once per font or template change.

## Open questions

- Whether LibreOffice line *breaks* match PowerPoint for the same font, or only the heights differ (check hyphenation and break opportunities at `_`, `/`, `-`).
- Whether template table styles add spacing that LibreOffice ignores.
- How to get line counts per table cell from the PDF when cells are narrow and text runs close to the borders.
