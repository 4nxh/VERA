<p align="center">
  <img src="frontend/public/vera-icon.jpg" alt="VERA logo" width="160">
</p>

# VERA

**Live app:** https://vera-sigma-seven.vercel.app/

VERA is a web based identity document screening prototype. It helps a reviewer decide whether an Indian identity document looks consistent enough to pass a first check, or whether it should be flagged for a closer look.

You upload one document, run the screening, and get a case summary with the extracted details, a risk category, and a score. Past screenings from the same browser tab stay available in the History view, so a reviewer can search and revisit earlier cases.

## Screenshots

**Upload a document and run screening**

![VERA upload screen](docs/images/vera-upload.jpg)

**Screening result with risk score and checks**

![VERA analysis report](docs/images/vera-result.jpg)

**Case history for the current browser tab**

![VERA history screen](docs/images/vera-history.jpg)

## Supported documents

- **Aadhaar Card**, with Verhoeff checksum validation
- **PAN Card**, with format validation
- **Passport**, with ICAO 9303 machine readable zone validation
- **Driving Licence**, with format scanning

## What VERA checks

Four checks run on every screening:

1. **Text reading** reads the name, document number, and other key fields from the document image.
2. **ID number check** verifies that the document number follows its official format, including checksum and machine readable zone rules where they apply.
3. **Photo tampering scan** looks for edited or pasted regions using error level analysis.
4. **Hidden file details** inspects file metadata for fingerprints left by editing software.

The findings are combined into a risk result, so documents with inconsistencies stand out as flagged for review instead of blending in with clean ones.

## How it works

1. Open the Upload view and add a document. VERA accepts JPEG, PNG, or a single page PDF, up to 4 MiB.
2. Select **Run Screening** and wait for the checks to finish.
3. Review the case summary, including the document type, extracted subject and ID number, risk category, and score.
4. Open the History view to see total screenings, flagged cases, low risk share, and average scan time for the current browser tab, or search past cases by name or document number.

## Try it with sample documents

The app includes fictional sample documents, so you can try the full flow without using real personal data. Samples cover genuine and tampered variants across the supported document types.

## Privacy and limitations

- Uploads are processed on the VERA server. Only the case summary is saved in the current browser tab.
- Case history is kept per browser tab. There are no accounts, and history does not follow you across devices or browsers.
- VERA is a preliminary screening tool for review. Its findings do not establish whether a document is authentic, and it does not check any live government database.

## Tech stack

- **Frontend:** React and Vite, in `frontend/`
- **Backend:** Python and FastAPI, in `backend/`, with OCR, OpenCV, Pillow, and NumPy for document analysis
- **Deployment:** Vercel, serving the built frontend and the API through `api/vera.py`
