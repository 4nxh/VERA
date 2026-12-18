<p align="center">
  <img src="frontend/public/vera-icon.jpg" alt="VERA logo" width="160">
</p>

# VERA

VERA is a small web app I built to screen Indian identity documents. You upload an Aadhaar, PAN, passport or driving licence, and it tells you whether the document looks consistent or whether something feels off and needs a closer look.

It is a screening tool, not a verdict. It cannot check any government database, so a clean result here does not prove a document is real.

## Screenshots

![VERA upload screen](docs/images/vera-upload.jpg)

![VERA analysis report](docs/images/vera-result.jpg)

![VERA history screen](docs/images/vera-history.jpg)

## What it checks

Every upload goes through four checks:

1. OCR reads the name, document number and other fields off the image.
2. The ID number is validated against its format. Aadhaar gets the Verhoeff checksum, passport gets the MRZ check digits, PAN and licence get format checks.
3. The photo region is scanned for editing using error level analysis, which is good at spotting pasted patches.
4. File metadata is inspected for traces of editing software.

The results are combined into a risk score and a case summary. Screenings from the same browser tab show up in the History view, where you can search past cases.

Uploads can be JPEG, PNG or a single page PDF, up to 4 MiB. There are fictional sample documents in the app, so you can try the whole flow without touching real personal data. The sample generator lives in `backend/sample_docs/` if you want to make your own.

## Running it

Frontend is React and Vite in `frontend/`, backend is Python and FastAPI in `backend/` with OpenCV, Pillow and NumPy doing the image work.

```bash
cd frontend && npm install && npm run dev
```

```bash
cd backend && pip install -r requirements.txt && uvicorn main:app --reload
```

Deployed on Vercel, with the API served through `api/vera.py`.

## Notes

- Case history is kept in the browser tab only. No accounts, nothing follows you across devices.
- OCR quality depends a lot on the photo. Blurry or tilted uploads will get flagged for low read confidence, which is the honest answer anyway.
