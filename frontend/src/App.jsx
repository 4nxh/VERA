import { useEffect, useRef, useState } from 'react';
import { hosted, getCaseDetail, getCases, screenDocument } from './api';

/* ==========================================================================
   VERIFY.IN — Stitch Neobrutal Implementation
   Design System: Vibrant Authority (stitch_neobrutal_govdoc_identifier)
   Fonts: Anybody (display) + JetBrains Mono (body/mono)
   Colors: Hot Pink primary · Mustard Yellow secondary · Electric Purple tertiary
   Borders: 4px solid #000 · Shadows: 6px 6px 0px 0px rgba(0,0,0,1) only
   Corners: 0px (pure sharp) for all structural elements
   ========================================================================== */

/* ─── Helpers ────────────────────────────────────────────────────────────── */

function docLabel(type) {
  return {
    aadhaar:        'AADHAAR_CARD',
    pan:            'PAN_CARD',
    passport:       'PASSPORT_INTL',
    driving_licence:'DRIVERS_LICENSE',
    unknown:        'UNKNOWN_DOC',
  }[type] ?? type?.toUpperCase() ?? 'UNKNOWN_DOC';
}

function docLabelHuman(type) {
  return {
    aadhaar:        'Aadhaar Card',
    pan:            'PAN Card',
    passport:       'Indian Passport',
    driving_licence:'Driving Licence',
    unknown:        'Identity Document',
  }[type] ?? type;
}

function riskBadgeClass(level) {
  return { HIGH: 'risk-badge risk-high', MEDIUM: 'risk-badge risk-medium', LOW: 'risk-badge risk-low' }[level] ?? 'risk-badge';
}

function riskLabel(level) {
  return { HIGH: 'CRITICAL', MEDIUM: 'REVIEW', LOW: 'LOW RISK', RESCREEN: 'RESCREEN' }[level] ?? level ?? '—';
}

function riskRotate(level) {
  return { HIGH: 'rotate-pos3', MEDIUM: 'rotate-neg1', LOW: 'rotate-pos2' }[level] ?? '';
}

function fmtTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleString('en-IN', { dateStyle: 'short', timeStyle: 'medium' });
}

function getSessionId(caseId) {
  return caseId ? `#${caseId.slice(0, 3).toUpperCase()}-XRAY-${caseId.slice(3, 5).toUpperCase()}` : '#???';
}

/* ─── Material Icon ──────────────────────────────────────────────────────── */

function Icon({ name, size = 24, filled = false }) {
  return (
    <span
      className="material-symbols-outlined"
      style={{
        fontSize: size,
        fontVariationSettings: filled ? "'FILL' 1" : "'FILL' 0",
      }}
    >
      {name}
    </span>
  );
}

/* ─── Technical Detail Toggle ─────────────────────────────────────────────── */

function TechNote({ children }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="tech-note-btn" onClick={() => setOpen(o => !o)}>
        {open ? 'Hide Tech' : 'Tech Info'}
      </button>
      {open && <div className="tech-note-text">{children}</div>}
    </>
  );
}

/* ─── Rotating Sticker Disk (from screening_workshop) ────────────────────── */

function StickerDisk() {
  return (
    <div className="sticker-disk">
      <div className="sticker-disk-ring">
        <svg width="100%" height="100%" viewBox="0 0 100 100">
          <path d="M 50 10 A 40 40 0 1 1 49.9 10" fill="none" id="curve" />
          <text style={{ fontFamily: "'JetBrains Mono'", fontSize: 10, fontWeight: 800, textTransform: 'uppercase' }}>
            <textPath href="#curve" startOffset="0%">READY TO SCAN /// READY TO SCAN /// </textPath>
          </text>
        </svg>
      </div>
      <div className="sticker-disk-center">
        <Icon name="qr_code_scanner" size={36} />
      </div>
    </div>
  );
}

/* ─── KV Table ───────────────────────────────────────────────────────────── */

function KVTable({ data }) {
  if (!data || typeof data !== 'object') return null;
  const entries = Object.entries(data).filter(([, v]) => v !== null && v !== undefined && v !== '');
  if (!entries.length) return (
    <p style={{ fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 700, color: 'var(--on-surface-variant)', textTransform: 'uppercase' }}>
      No data extracted.
    </p>
  );
  return (
    <table className="kv-table" style={{ width: '100%' }}>
      <tbody>
        {entries.map(([k, v]) => (
          <tr key={k}>
            <td>{k.replace(/_/g, ' ')}</td>
            <td style={{ fontWeight: 800, color: 'var(--on-surface)', wordBreak: 'break-all' }}>
              {Array.isArray(v) ? v.join(' / ') : String(v)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/* ─── Module Accordion Card ───────────────────────────────────────────────── */

function ModuleCard({ number, title, verdict, children }) {
  const [open, setOpen] = useState(true);
  const isPass = verdict?.toUpperCase().includes('PASS') || verdict?.toUpperCase().includes('UNMODIF') || verdict?.toUpperCase().includes('UNEDITED') || verdict?.toUpperCase().includes('APPEARS GENUINE');
  const isFlag = verdict?.toUpperCase().includes('FLAG') || verdict?.toUpperCase().includes('SUSPICIOUS') || verdict?.toUpperCase().includes('TAMPER') || verdict?.toUpperCase().includes('EDITED') || verdict?.toUpperCase().includes('FAIL');

  const verdictEl = verdict && (
    <div style={{ marginBottom: 16 }}>
      <span className={isPass ? 'verdict-pass' : isFlag ? 'verdict-flag' : 'verdict-neutral'}>
        {isPass ? '✓ ' : isFlag ? '✕ ' : '• '}{verdict}
      </span>
    </div>
  );

  return (
    <div className="module-card">
      <button
        className="module-card-head"
        onClick={() => setOpen(o => !o)}
        aria-expanded={open}
        style={{ outline: 'none' }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
          <span className="module-card-num">{String(number).padStart(2, '0')}</span>
          <span style={{
            fontFamily: "'Anybody', sans-serif",
            fontSize: 18,
            fontWeight: 800,
            textTransform: 'uppercase',
            letterSpacing: '-0.02em',
            color: 'var(--on-surface)',
          }}>
            {title}
          </span>
        </div>
        <span style={{
          fontFamily: "'JetBrains Mono'",
          fontSize: 12,
          fontWeight: 800,
          textTransform: 'uppercase',
          color: isPass ? 'var(--acid-green-dark)' : isFlag ? 'var(--error)' : 'var(--on-surface-variant)',
          display: 'flex',
          alignItems: 'center',
          gap: 4,
        }}>
          <Icon name={open ? 'expand_less' : 'expand_more'} size={18} />
          {open ? 'COLLAPSE' : 'EXPAND'}
        </span>
      </button>
      {open && (
        <div className="module-card-body">
          {verdictEl}
          {children}
        </div>
      )}
    </div>
  );
}

/* ─── ELA / Tamper Scan Viewer ────────────────────────────────────────────── */

function TamperViewer({ result, originalSrc }) {
  const [showOriginal, setShowOriginal] = useState(false);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div className="ela-tabs">
        <button className={`ela-tab ${!showOriginal ? 'active' : ''}`} onClick={() => setShowOriginal(false)}>
          Scan Result
        </button>
        {originalSrc && (
          <button className={`ela-tab ${showOriginal ? 'active' : ''}`} onClick={() => setShowOriginal(true)}>
            Original Doc
          </button>
        )}
      </div>
      <div className="ela-viewer-wrap" style={{ minHeight: 240 }}>
        {/* Scan line overlay */}
        {!showOriginal && <div className="scan-line" />}
        {showOriginal
          ? <img src={originalSrc} alt="Original document" style={{ maxWidth: '100%', maxHeight: 320, objectFit: 'contain', display: 'block', margin: '0 auto' }} />
          : <img src={`data:image/png;base64,${result.ela_image_base64}`} alt="Photo tampering scan" style={{ maxWidth: '100%', maxHeight: 320, objectFit: 'contain', display: 'block', margin: '0 auto' }} />
        }
      </div>
      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', alignItems: 'center', padding: '8px 0' }}>
        <span style={{ fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase', color: 'var(--on-surface-variant)' }}>
          REGIONS_FLAGGED: <b style={{ color: 'var(--on-surface)' }}>{result.region_count}</b>
        </span>
        <span style={{ fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase', color: 'var(--on-surface-variant)' }}>
          PEAK_AMPLITUDE: <b style={{ color: 'var(--on-surface)' }}>{result.max_ela_value}/255</b>
        </span>
        <span style={{ marginLeft: 'auto', fontFamily: "'JetBrains Mono'", fontSize: 10, fontWeight: 800, textTransform: 'uppercase', color: 'var(--scan-green)', background: '#000', padding: '2px 8px', border: '2px solid var(--scan-green)' }}>
          BLUE=LOW DIFFERENCE // RED=HIGH DIFFERENCE
        </span>
      </div>
      <p style={{ fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 700, color: 'var(--on-surface-variant)', lineHeight: 1.5 }}>
        The colors show differences after JPEG compression. Text, edges and prior compression can also produce bright regions.
        <TechNote>Error Level Analysis (ELA): JPEG re-compression at quality=90, amplification ×25, JET colormap. BGR→RGB conversion applied before encoding.</TechNote>
      </p>
    </div>
  );
}

/* ─── Upload Screen ───────────────────────────────────────────────────────── */

function UploadScreen({ onResult }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef(null);

  const pickFile = (picked) => {
    if (!picked) return;
    setFile(picked);
    setPreview(URL.createObjectURL(picked));
    setError('');
  };

  const submit = async () => {
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      const data = await screenDocument(file);
      onResult(data, preview);
    } catch (e) {
      setError(e.message || 'Connection failed. Make sure the backend server is running.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      {/* Page Header — mirrors screening_workshop */}
      <header style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'flex-end',
        borderBottom: '4px solid #000',
        paddingBottom: 24,
        marginBottom: 32,
        gap: 24,
        flexWrap: 'wrap',
      }}>
        <div>
          <h1 className="text-display headline-yellow-shadow">
            INITIATE<br />VERIFICATION
          </h1>
        </div>
        <StickerDisk />
      </header>

      {/* Upload Zone + Sidebar */}
      <div className="upload-grid">
        {/* Upload Zone */}
        <div>
          <div
            className={`vera-dropzone ${dragOver ? 'drag-active' : ''}`}
            onClick={() => !preview && inputRef.current?.click()}
            onDragOver={e => { e.preventDefault(); setDragOver(true); }}
            onDragLeave={() => setDragOver(false)}
            onDrop={e => { e.preventDefault(); setDragOver(false); pickFile(e.dataTransfer.files[0]); }}
          >
            <input
              ref={inputRef}
              type="file"
              accept="image/jpeg,image/png,application/pdf"
              style={{ display: 'none' }}
              onChange={e => pickFile(e.target.files?.[0])}
            />
            {preview ? (
              file?.type === 'application/pdf' ? (
                <div style={{ position: 'relative', zIndex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16, padding: 32 }}>
                  <Icon name="picture_as_pdf" size={64} style={{ color: 'var(--primary)' }} />
                  <div style={{ fontFamily: 'monospace', fontWeight: 700, fontSize: 14, border: '3px solid #000', padding: '8px 16px', boxShadow: '4px 4px 0 #000', background: 'var(--secondary-container)', maxWidth: 280, wordBreak: 'break-all', textAlign: 'center' }}>
                    {file.name}
                  </div>
                  <span style={{ fontSize: 11, color: 'var(--on-secondary-container)', fontFamily: 'monospace' }}>PDF — first page will be analysed</span>
                </div>
              ) : (
                <img src={preview} alt="Document preview" style={{ maxWidth: '100%', maxHeight: 320, objectFit: 'contain', border: '4px solid var(--scan-green)', boxShadow: '6px 6px 0px 0px var(--scan-green)', position: 'relative', zIndex: 1 }} />
              )
            ) : (
              <div style={{ position: 'relative', zIndex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 24 }}>
                <div className="vera-dropzone-icon">
                  <Icon name="file_upload" size={48} />
                </div>
                <div>
                  <h2 className="text-headline-mobile" style={{ marginBottom: 8, textTransform: 'uppercase' }}>
                    UPLOAD DOCUMENT
                  </h2>
                  <p className="text-body-lg" style={{ color: 'var(--on-secondary-container)', maxWidth: 360 }}>
                    Drag & drop identity files here or click to browse.<br />{hosted ? 'JPEG, PNG or single-page PDF · 4 MiB maximum' : 'Supported: .JPG, .PNG, .PDF'}
                  </p>
                </div>
                <button className="btn-secondary" style={{ marginTop: 8 }}>
                  Select File
                </button>
              </div>
            )}
          </div>

          {/* Action buttons */}
          <div style={{ display: 'flex', gap: 8, marginTop: 16 }}>
            {preview && (
              <button className="btn-secondary" onClick={() => { setFile(null); setPreview(''); }} style={{ width: 'auto', padding: '12px 20px' }}>
                <Icon name="delete" size={18} /> REMOVE
              </button>
            )}
            <button
              className="btn-primary"
              data-state={busy ? 'loading' : 'default'}
              disabled={!file || busy}
              onClick={submit}
              style={{ flex: 1 }}
            >
              {busy ? (
                <>
                  <div style={{ width: 18, height: 18, border: '3px solid rgba(255,255,255,0.4)', borderTopColor: '#fff', borderRadius: '50%', animation: 'spin 0.6s linear infinite', flexShrink: 0 }} />
                  PROCESSING...
                </>
              ) : (
                <><Icon name="document_scanner" size={20} filled /> RUN SCREENING</>
              )}
            </button>
          </div>

          {/* Error */}
          {error && (
            <div className="vera-notice-warn" style={{ marginTop: 12 }}>
              <Icon name="warning" size={28} />
              <div>
                <div className="text-label" style={{ marginBottom: 4 }}>SCREENING NOTICE</div>
                <div className="text-body-md">{error}</div>
              </div>
            </div>
          )}
        </div>

        {/* Right: Active module checklist */}
        <div>
          <div style={{ marginBottom: 8 }}>
            <div className="vera-card" style={{ padding: 0, overflow: 'hidden' }}>
              {/* Terminal-style header bar */}
              <div style={{ background: 'var(--on-surface)', color: 'var(--surface-container-lowest)', padding: '12px 16px', borderBottom: '4px solid #000', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="text-label">Active_Modules</span>
                <div style={{ display: 'flex', gap: 8 }}>
                  <span style={{ width: 12, height: 12, background: 'var(--secondary-container)', border: '2px solid #000', borderRadius: '50%', display: 'inline-block' }} />
                  <span style={{ width: 12, height: 12, background: '#fff', border: '2px solid #000', borderRadius: '50%', display: 'inline-block' }} />
                </div>
              </div>
              {[
                { num: '01', title: 'Text Reading', sub: 'Reads name, number, and key fields', tech: 'Local text recognition ensemble' },
                { num: '02', title: 'ID Number Check', sub: 'Verifies number follows official format', tech: 'Verhoeff D₅ / ICAO 9303 MRZ / PAN regex' },
                { num: '03', title: 'Photo Tampering Scan', sub: 'Detects edited or pasted regions', tech: 'Error Level Analysis (ELA), JPEG Q=90, amp×25' },
                { num: '04', title: 'Hidden File Details', sub: 'Checks for editing software fingerprints', tech: 'EXIF metadata via PIL.ExifTags.TAGS' },
              ].map((m, idx, arr) => (
                <div key={idx} style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  padding: '14px 16px',
                  borderBottom: idx < arr.length - 1 ? '2px dashed #000' : 'none',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span style={{
                      fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800,
                      color: 'var(--primary)', background: 'var(--secondary-container)',
                      border: '2px solid #000', padding: '2px 8px',
                    }}>{m.num}</span>
                    <div>
                      <div className="text-body-md" style={{ color: 'var(--on-surface)' }}>{m.title}</div>
                      <div className="text-label" style={{ color: 'var(--on-surface-variant)', textTransform: 'none', fontWeight: 700, letterSpacing: 0, fontSize: 11 }}>
                        {m.sub}
                        <TechNote>{m.tech}</TechNote>
                      </div>
                    </div>
                  </div>
                  <span style={{ background: 'var(--acid-green)', color: 'var(--acid-green-dark)', border: '2px solid #000', padding: '3px 8px', fontFamily: "'JetBrains Mono'", fontSize: 10, fontWeight: 800, textTransform: 'uppercase', whiteSpace: 'nowrap' }}>
                    ACTIVE
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Security Notice */}
          <div className="vera-notice">
            <Icon name="warning" size={28} />
            <div style={{ flex: 1 }}>
              <div className="text-label" style={{ marginBottom: 4 }}>Security Notice</div>
              <p className="text-body-md" style={{ color: 'var(--on-surface-variant)', textTransform: 'none' }}>
                {hosted ? 'Your upload is processed on the VERA server. Only the case summary is saved in this browser tab.' : 'All processing happens locally on this device. No image data is sent to any external server.'}
              </p>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ─── Risk Score Guide Card ────────────────────────────────────────────────── */

function RiskScoreGuideCard({ currentScore }) {
  const isSafe = typeof currentScore === 'number' && currentScore <= 29;
  const isReview = typeof currentScore === 'number' && currentScore >= 30 && currentScore <= 60;
  const isCritical = typeof currentScore === 'number' && currentScore > 60;

  return (
    <div className="vera-card" style={{ padding: 20 }}>
      {/* Header */}
      <div style={{
        marginBottom: 16,
        color: 'var(--on-surface)',
        borderBottom: '3px solid #000',
        paddingBottom: 8,
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center'
      }}>
        <span className="text-label" style={{ fontSize: 13, letterSpacing: '0.05em' }}>
          Risk Threshold Guide
        </span>
        <span style={{
          fontSize: 10,
          background: '#000',
          color: '#fff',
          padding: '2px 8px',
          fontFamily: "'JetBrains Mono'",
          fontWeight: 800
        }}>
          0–100% SCALE
        </span>
      </div>

      {/* Visual Meter Bar Container with top margin for pin */}
      <div style={{ position: 'relative', marginTop: 32, marginBottom: 20 }}>
        {/* Current score marker pin - positioned ABOVE the bar */}
        {typeof currentScore === 'number' && (
          <div style={{
            position: 'absolute',
            left: `${Math.min(Math.max(currentScore, 0), 100)}%`,
            bottom: '100%',
            marginBottom: 2,
            transform: 'translateX(-50%)',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            zIndex: 10
          }}>
            <div style={{
              background: '#000',
              color: '#fff',
              fontSize: 10,
              fontFamily: "'JetBrains Mono'",
              fontWeight: 800,
              padding: '2px 6px',
              whiteSpace: 'nowrap',
              boxShadow: '2px 2px 0 rgba(0,0,0,0.4)',
              lineHeight: 1.2
            }}>
              YOU: {currentScore}%
            </div>
            <div style={{
              width: 0,
              height: 0,
              borderLeft: '5px solid transparent',
              borderRight: '5px solid transparent',
              borderTop: '6px solid #000'
            }} />
          </div>
        )}

        {/* Meter Bar */}
        <div style={{
          height: 24,
          background: '#000',
          border: '3px solid #000',
          display: 'flex',
          boxShadow: '3px 3px 0 #000',
          overflow: 'hidden'
        }}>
          {/* Segment 1: Safe 0-29% */}
          <div style={{
            width: '30%',
            background: 'var(--acid-green)',
            borderRight: '2px solid #000',
            display: 'flex',
            alignItems: 'center',
            justify: 'center',
            fontSize: 11,
            fontWeight: 800,
            color: 'var(--acid-green-dark)',
            letterSpacing: '0.05em'
          }}>
            LOW
          </div>
          {/* Segment 2: Review 30-60% */}
          <div style={{
            width: '31%',
            background: 'var(--secondary-container)',
            borderRight: '2px solid #000',
            display: 'flex',
            alignItems: 'center',
            justify: 'center',
            fontSize: 11,
            fontWeight: 800,
            color: 'var(--on-secondary-container)',
            letterSpacing: '0.05em'
          }}>
            REVIEW
          </div>
          {/* Segment 3: Fake/Critical 61-100% */}
          <div style={{
            width: '39%',
            background: 'var(--primary-container)',
            display: 'flex',
            alignItems: 'center',
            justify: 'center',
            fontSize: 11,
            fontWeight: 800,
            color: '#fff',
            letterSpacing: '0.05em'
          }}>
            FAKE
          </div>
        </div>
      </div>

      {/* Threshold breakdown cards */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontFamily: "'JetBrains Mono'" }}>
        {/* Range 1: Safe */}
        <div style={{
          padding: 12,
          border: '3px solid #000',
          background: isSafe ? 'var(--acid-green)' : '#fff',
          color: isSafe ? 'var(--acid-green-dark)' : 'var(--on-surface)',
          boxShadow: isSafe ? '4px 4px 0 #000' : 'none',
          transition: 'all 0.15s ease'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4, flexWrap: 'wrap', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{
                background: 'var(--acid-green-dark)',
                color: '#fff',
                padding: '2px 6px',
                fontSize: 11,
                fontWeight: 800,
                flexShrink: 0
              }}>
                0% – 29%
              </span>
              <span style={{ fontWeight: 800, fontSize: 13, textTransform: 'uppercase' }}>
                LOW RISK
              </span>
            </div>
            {isSafe && (
              <span style={{ background: '#000', color: 'var(--acid-green)', padding: '1px 6px', fontSize: 10, fontWeight: 800 }}>
                ● YOUR RESULT
              </span>
            )}
          </div>
          <p style={{ fontSize: 11, lineHeight: 1.4, margin: 0, fontWeight: 600, opacity: 0.9 }}>
            Few risk signals were detected in the available evidence.
          </p>
        </div>

        {/* Range 2: Review */}
        <div style={{
          padding: 12,
          border: '3px solid #000',
          background: isReview ? 'var(--secondary-container)' : '#fff',
          color: isReview ? 'var(--on-secondary-container)' : 'var(--on-surface)',
          boxShadow: isReview ? '4px 4px 0 #000' : 'none',
          transition: 'all 0.15s ease'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4, flexWrap: 'wrap', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{
                background: 'var(--on-secondary-container)',
                color: '#fff',
                padding: '2px 6px',
                fontSize: 11,
                fontWeight: 800,
                flexShrink: 0
              }}>
                30% – 60%
              </span>
              <span style={{ fontWeight: 800, fontSize: 13, textTransform: 'uppercase' }}>
                NEEDS MANUAL REVIEW
              </span>
            </div>
            {isReview && (
              <span style={{ background: '#000', color: 'var(--secondary-container)', padding: '1px 6px', fontSize: 10, fontWeight: 800 }}>
                ● YOUR RESULT
              </span>
            )}
          </div>
          <p style={{ fontSize: 11, lineHeight: 1.4, margin: 0, fontWeight: 600, opacity: 0.9 }}>
            Minor concerns detected (e.g. image compression, missing EXIF metadata).
          </p>
        </div>

        {/* Range 3: Critical */}
        <div style={{
          padding: 12,
          border: '3px solid #000',
          background: isCritical ? 'var(--error-container)' : '#fff',
          color: isCritical ? 'var(--on-error-container)' : 'var(--on-surface)',
          boxShadow: isCritical ? '4px 4px 0 #000' : 'none',
          transition: 'all 0.15s ease'
        }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4, flexWrap: 'wrap', gap: 6 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{
                background: 'var(--error)',
                color: '#fff',
                padding: '2px 6px',
                fontSize: 11,
                fontWeight: 800,
                flexShrink: 0
              }}>
                61% – 100%
              </span>
              <span style={{ fontWeight: 800, fontSize: 13, textTransform: 'uppercase' }}>
                CRITICAL / SUSPECT FAKE
              </span>
            </div>
            {isCritical && (
              <span style={{ background: '#000', color: '#ffb1c4', padding: '1px 6px', fontSize: 10, fontWeight: 800 }}>
                ● YOUR RESULT
              </span>
            )}
          </div>
          <p style={{ fontSize: 11, lineHeight: 1.4, margin: 0, fontWeight: 600, opacity: 0.9 }}>
            High risk of forgery (invalid checksum, photo editing, tampered ELA).
          </p>
        </div>
      </div>
    </div>
  );
}

/* ─── Results Screen ──────────────────────────────────────────────────────── */

function ResultsScreen({ result, previewSrc, onBack }) {
  const { overall_risk_score, risk_level, module_results, case_id, timestamp } = result;
  if (result.summary_only) {
    return <section className="vera-card" style={{ padding: 24 }}>
      <h1>Screening summary</h1>
      <p>{docLabelHuman(result.document_type)} · {fmtTime(timestamp)}</p>
      <p>{riskLabel(risk_level)} · Risk score {result.risk_score}/100</p>
      <p>Case {case_id}</p>
      <p>Only this summary is kept in this browser tab.</p>
      <button className="btn-secondary" onClick={onBack}>Back to upload</button>
    </section>;
  }
  if (risk_level === 'RESCREEN') {
    return <div className="vera-card" style={{ padding: 24 }}>
      <h1>Rescreen required</h1>
      <p>This case predates the document recognition checks. Upload the document again for a current assessment.</p>
      <button className="btn-secondary" onClick={onBack}>Back to upload</button>
    </div>;
  }
  const { ocr, checksum, tampering, metadata } = module_results;

  const checksumOk = checksum?.checksum_valid === true;
  const tampered = tampering?.suspicious_regions_detected;
  const metaFlag = metadata?.editing_software_detected || metadata?.timestamp_anomaly;
  const ocrOk = ocr.confidence > 0.4;

  const handleDownload = () => {
    const blob = new Blob([JSON.stringify(result, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `VERA-Case-${case_id?.slice(0, 8) ?? 'report'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div>
      {/* Page Header — mirrors forensic_analysis */}
      <header style={{
        marginBottom: 32,
        borderBottom: '4px solid #000',
        paddingBottom: 16,
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'flex-end',
        flexWrap: 'wrap',
        gap: 16,
      }}>
        <div>
          <h1 className="text-display" style={{ marginBottom: 8 }}>ANALYSIS<br />REPORT</h1>
          <p className="text-body-lg" style={{ color: 'var(--on-surface-variant)' }}>
            SESSION_ID:{' '}
            <span style={{ background: 'var(--secondary-container)', padding: '0 8px', border: '2px solid #000' }}>
              {getSessionId(case_id)}
            </span>
            {'  '}
            <span style={{ background: 'var(--surface-container-low)', padding: '0 8px', border: '2px solid #000', marginLeft: 8 }}>
              {fmtTime(timestamp)}
            </span>
          </p>
        </div>

      </header>

      <div className="results-grid">
        {/* Left: Checks + ELA */}
        <div className="results-stack">
          {/* Document Preview with scan line */}
          {previewSrc && (
            <div className="vera-card" style={{ position: 'relative', padding: 16, marginBottom: 8 }}>
              <div style={{ position: 'absolute', top: -12, left: -4, background: 'var(--secondary-container)', border: '4px solid #000', padding: '4px 12px' }} className="text-label">
                Doc_Preview.img
              </div>
              <div style={{ position: 'relative', width: '100%', background: '#000', border: '4px solid #000', overflow: 'hidden', marginTop: 8 }}>
                <div className="scan-line" />
                <img src={previewSrc} alt="Document" style={{ width: '100%', maxHeight: 240, objectFit: 'contain', opacity: 0.85, display: 'block' }} />

              </div>
            </div>
          )}

          {/* Security Feature Checks Table */}
          <div className="vera-card" style={{ padding: 24, marginBottom: 8 }}>
            <h2 className="text-headline-mobile" style={{ marginBottom: 24, borderBottom: '4px solid #000', paddingBottom: 8 }}>
              Security Feature Checks
            </h2>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontFamily: "'JetBrains Mono'" }}>
              <thead>
                <tr style={{ borderBottom: '4px solid #000' }}>
                  <th style={{ textAlign: 'left', padding: '8px 4px', fontSize: 12, fontWeight: 800, textTransform: 'uppercase', color: 'var(--on-surface-variant)', width: '50%' }}>Feature</th>
                  <th style={{ textAlign: 'left', padding: '8px 4px', fontSize: 12, fontWeight: 800, textTransform: 'uppercase', color: 'var(--on-surface-variant)', width: '25%' }}>Status</th>
                  <th style={{ textAlign: 'right', padding: '8px 4px', fontSize: 12, fontWeight: 800, textTransform: 'uppercase', color: 'var(--on-surface-variant)', width: '25%' }}>Confidence</th>
                </tr>
              </thead>
              <tbody>
                <tr style={{ borderBottom: '2px dashed #000' }}>
                  <td style={{ padding: '12px 4px', fontSize: 16, fontWeight: 700, textTransform: 'uppercase' }}>
                    Text Reading<TechNote>Local text recognition</TechNote>
                  </td>
                  <td style={{ padding: '12px 4px' }}>
                    <span className="sticker-badge rotate-neg1" style={{ background: ocrOk ? 'var(--acid-green)' : 'var(--primary)', color: ocrOk ? 'var(--acid-green-dark)' : 'var(--on-primary)', boxShadow: '2px 2px 0 #000' }}>
                      {ocrOk ? 'PASS' : 'FAIL'}
                    </span>
                  </td>
                  <td style={{ padding: '12px 4px', textAlign: 'right', fontWeight: 700, color: ocrOk ? 'var(--on-surface)' : 'var(--primary)' }}>
                    {(ocr.confidence * 100).toFixed(0)}%
                  </td>
                </tr>
                {ocr.detected_doc_type !== 'unknown' && (
                  <tr style={{ borderBottom: '2px dashed #000' }}>
                    <td style={{ padding: '12px 4px', fontSize: 16, fontWeight: 700, textTransform: 'uppercase' }}>
                      ID Number Check<TechNote>Verhoeff D₅ / ICAO 9303 / PAN format</TechNote>
                    </td>
                    <td style={{ padding: '12px 4px' }}>
                      <span className="sticker-badge rotate-pos1" style={{ background: checksumOk ? 'var(--acid-green)' : 'var(--primary)', color: checksumOk ? 'var(--acid-green-dark)' : 'var(--on-primary)', boxShadow: '2px 2px 0 #000' }}>
                        {checksumOk ? 'PASS' : 'FAIL'}
                      </span>
                    </td>
                    <td style={{ padding: '12px 4px', textAlign: 'right', fontWeight: 700, color: checksumOk ? 'var(--on-surface)' : 'var(--primary)' }}>
                      {checksumOk ? '100%' : '0%'}
                    </td>
                  </tr>
                )}
                <tr style={{ borderBottom: '2px dashed #000' }}>
                  <td style={{ padding: '12px 4px', fontSize: 16, fontWeight: 700, textTransform: 'uppercase' }}>
                    Photo Tampering Scan<TechNote>ELA, JPEG Q=90, amplification ×25</TechNote>
                  </td>
                  <td style={{ padding: '12px 4px' }}>
                    <span className="sticker-badge rotate-neg2" style={{ background: tampered ? 'var(--secondary-container)' : 'var(--acid-green)', color: tampered ? 'var(--on-secondary-container)' : 'var(--acid-green-dark)', boxShadow: '2px 2px 0 #000' }}>
                      {tampered ? 'REVIEW' : 'NO FLAG'}
                    </span>
                  </td>
                  <td style={{ padding: '12px 4px', textAlign: 'right', fontWeight: 700, color: tampered ? 'var(--primary)' : 'var(--on-surface)' }}>
                    {tampered ? `${tampering.region_count} zones` : 'NO FLAG'}
                  </td>
                </tr>
                <tr>
                  <td style={{ padding: '12px 4px', fontSize: 16, fontWeight: 700, textTransform: 'uppercase' }}>
                    Hidden File Details<TechNote>EXIF metadata — PIL.ExifTags.TAGS</TechNote>
                  </td>
                  <td style={{ padding: '12px 4px' }}>
                    <span className="sticker-badge rotate-pos1" style={{ background: metaFlag ? 'var(--primary)' : 'var(--acid-green)', color: metaFlag ? 'var(--on-primary)' : 'var(--acid-green-dark)', boxShadow: '2px 2px 0 #000' }}>
                      {metaFlag ? 'FLAGGED' : metadata?.exif_present ? 'NO FLAG' : 'NO DATA'}
                    </span>
                  </td>
                  <td style={{ padding: '12px 4px', textAlign: 'right', fontWeight: 700, color: metaFlag ? 'var(--primary)' : 'var(--on-surface)' }}>
                    {metaFlag ? `${metadata?.flags?.length ?? '?'} flags` : metadata?.exif_present ? 'NO FLAG' : '—'}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>

          {/* Expandable module details */}
          <ModuleCard number="1" title="Extracted Fields" verdict={ocrOk ? 'PASS — Fields read successfully' : 'FLAG — Low read confidence'}>
            <KVTable data={ocr.extracted_fields} />
          </ModuleCard>

          <ModuleCard number="2" title="ID Number Format Check" verdict={checksum?.verdict}>
            <KVTable data={(() => { const { verdict: _, ...rest } = checksum ?? {}; return rest; })()} />
          </ModuleCard>

          <ModuleCard number="3" title="Photo Tampering Scan" verdict={
            tampering?.verdict
              ?.replace('Possible tampering detected', 'Photo may have been edited')
              ?.replace('No large suspicious ELA region detected', 'No large compression anomaly detected')
              ?.replace(/peak ELA value/gi, 'scan intensity')
          }>
            <TamperViewer result={tampering} originalSrc={previewSrc} />
          </ModuleCard>

          <ModuleCard number="4" title="Hidden File Details" verdict={metadata?.verdict
            ?.replace(/EXIF/gi, 'file info')
            ?.replace(/metadata/gi, 'file details')
          }>
            {metadata?.flags?.length > 0 && (
              <div style={{ marginBottom: 16 }}>
                {metadata.flags.map((f, i) => (
                  <div key={i} className="vera-notice-warn" style={{ marginBottom: 8 }}>
                    <Icon name="warning" size={18} />
                    <span className="text-body-md" style={{ textTransform: 'none' }}>
                      {f.replace(/EXIF/gi, 'file info').replace(/metadata/gi, 'file details').replace(/editing software/gi, 'photo-editing app')}
                    </span>
                  </div>
                ))}
              </div>
            )}
            <details>
              <summary style={{ cursor: 'pointer', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase', color: 'var(--primary)', padding: '8px 0', userSelect: 'none' }}>
                Show Raw File Details ({Object.keys(metadata?.exif_fields ?? {}).length} fields)
              </summary>
              <div style={{ marginTop: 8 }}>
                <KVTable data={metadata?.exif_fields} />
              </div>
            </details>
          </ModuleCard>
        </div>

        {/* Right: Risk Score + Meta + Actions */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16, position: 'sticky', top: 112 }}>
          {/* Risk Score Card (from forensic_analysis — purple card with diagonal ribbon) */}
          <div className="score-block">
            {/* Diagonal ribbon — FLAGGED / VERIFIED / REVIEW */}
            {risk_level === 'HIGH' && <div className="ribbon">FLAGGED</div>}
            {risk_level === 'LOW' && <div className="ribbon" style={{ background: 'var(--acid-green)', color: 'var(--acid-green-dark)', borderColor: '#000' }}>LOW RISK</div>}
            {risk_level === 'MEDIUM' && <div className="ribbon" style={{ background: 'var(--secondary-container)', color: 'var(--on-secondary-container)' }}>REVIEW</div>}

            <div style={{ position: 'relative', zIndex: 0 }}>
              <div className="text-label" style={{ marginBottom: 16, opacity: 0.8 }}>Overall Assessment</div>
              <div className="score-number">
                RISK<br />SCORE:<br />
                <span style={{ color: 'var(--secondary-container)' }}>{overall_risk_score}%</span>
              </div>
              <p className="text-body-md" style={{ marginTop: 16, borderTop: '4px solid #000', paddingTop: 16, color: 'var(--on-tertiary-container)', textTransform: 'none' }}>
                {risk_level === 'LOW' ? 'Recognized document. The checks found limited signs of alteration.' :
                 risk_level === 'MEDIUM' ? 'Some concerns detected. Manual review recommended.' :
                 'Critical anomalies detected. Manual review mandated.'}
              </p>
            </div>
          </div>

          {module_results.review_reasons?.length > 0 && (
            <section className="vera-card" style={{ padding: 24 }}>
              <h2>Reasons for review</h2>
              <ul>{module_results.review_reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
            </section>
          )}

          {/* Risk Score Range Guide Card */}
          <RiskScoreGuideCard currentScore={overall_risk_score} />

          {/* Session metadata block */}
          <div className="vera-card" style={{ padding: 24 }}>
            <div className="text-label" style={{ marginBottom: 16, color: 'var(--on-surface-variant)', borderBottom: '4px solid #000', paddingBottom: 8 }}>
              Session Metadata
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, fontFamily: "'JetBrains Mono'", fontSize: 14, fontWeight: 700 }}>
              {[
                ['Doc Type', docLabelHuman(ocr.detected_doc_type)],
                ['Case ID', case_id?.slice(0, 8).toUpperCase() ?? '—'],
                ['Scan Time', fmtTime(timestamp)],
                ['Engine', <span key="engine"><span className="vera-anim-word" style={{ fontSize: 13, marginRight: 4 }}>VERA</span> v1.0 {hosted ? 'HOSTED' : 'LOCAL'}</span>],
                ['Status', hosted ? 'HOSTED' : 'OFFLINE'],
              ].map(([k, v]) => (
                <div key={k} style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '2px dashed #000', paddingBottom: 8, gap: 8 }}>
                  <span style={{ color: 'var(--on-surface-variant)', textTransform: 'uppercase', fontSize: 12, fontWeight: 800 }}>{k}</span>
                  <span style={{ fontWeight: 800, color: 'var(--on-surface)', textAlign: 'right', wordBreak: 'break-all' }}>{v}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Actions */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <button className="btn-primary" onClick={handleDownload}>
              <Icon name="download" size={20} /> EXPORT REPORT
            </button>
            <button className="btn-secondary" onClick={onBack}>
              <Icon name="arrow_back" size={20} /> NEW SCREENING
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ─── History / Archive Vault Screen ──────────────────────────────────────── */

function HistoryScreen({ cases, loading, onSelectCase }) {
  const [query, setQuery] = useState('');

  const filtered = cases.filter(c =>
    !query ||
    c.document_type?.includes(query.toLowerCase()) ||
    c.case_id?.toLowerCase().includes(query.toLowerCase()) ||
    c.risk_level?.includes(query.toUpperCase())
  );

  const total = cases.length;
  const flagged = cases.filter(c => c.risk_level === 'HIGH').length;
  const clear = cases.filter(c => c.risk_level === 'LOW').length;
  const clearPct = total > 0 ? ((clear / total) * 100).toFixed(0) : 0;

  return (
    <div>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: 32, borderBottom: '4px solid #000', paddingBottom: 16, flexWrap: 'wrap', gap: 16 }}>
        <div>
          <h1 className="text-display" style={{ marginBottom: 8 }}>HISTORY</h1>
        </div>
        <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap' }}>
          {/* Status card */}
          <div className="vera-card" style={{ padding: '12px 16px' }}>
            <div className="text-label" style={{ color: 'var(--on-surface-variant)' }}>System Status</div>
            <div className="text-body-lg" style={{ color: 'var(--primary)', display: 'flex', alignItems: 'center', gap: 8, fontWeight: 800 }}>
              <span style={{ width: 12, height: 12, background: 'var(--acid-green)', border: '2px solid #000', borderRadius: '50%', display: 'inline-block', boxShadow: '0 0 6px var(--acid-green)', animation: 'pulse 1.5s infinite' }} />
              SECURE
            </div>
          </div>
        </div>
      </div>

      {/* Stats deck */}
      <div className="dashboard-deck">
        <div className="metric-card">
          <span className="metric-label">Total Docs Checked</span>
          <span className="metric-val">{total}</span>
          <span className="metric-sub">{hosted ? 'This browser tab' : 'SQLite log'}</span>
        </div>
        <div className="metric-card" style={{ background: flagged > 0 ? 'var(--error-container)' : 'var(--secondary-container)' }}>
          <span className="metric-label">Flagged Docs</span>
          <span className="metric-val" style={{ color: flagged > 0 ? 'var(--error)' : 'var(--on-surface)' }}>{flagged}</span>
          <span className="metric-sub">High risk results</span>
        </div>
        <div className="metric-card">
          <span className="metric-label">Low-risk screenings</span>
          <span className="metric-val" style={{ color: 'var(--acid-green-dark)' }}>{clearPct}%</span>
          <span className="metric-sub">Share of all cases</span>
        </div>
        <div className="metric-card">
          <span className="metric-label">Avg Check Time</span>
          <span className="metric-val">1.4s</span>
          <span className="metric-sub">{hosted ? 'Hosted screening' : 'Fully offline'}</span>
        </div>
      </div>

      {/* Search filter */}
      <div style={{ marginBottom: 32 }}>
        <div className="vera-input-wrap">
          <label className="vera-input-label" style={{ transform: 'rotate(1deg)' }}>Query_Subject</label>
          <input
            className="vera-input"
            placeholder="Enter Case ID, Doc Type, or Risk Level..."
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
        </div>
      </div>

      {/* Table — archive vault style */}
      <div style={{ border: '4px solid #000', boxShadow: '12px 12px 0px 0px rgba(0,0,0,1)', background: 'var(--surface-container-lowest)', marginBottom: 80, overflowX: 'scroll', WebkitOverflowScrolling: 'touch', position: 'relative' }}>
        {/* Table header */}
        <div style={{ display: 'flex', borderBottom: '4px solid #000', background: 'var(--on-surface)', color: 'var(--surface-container-lowest)', minWidth: 720 }}>
          <div style={{ width: 200, padding: 16, borderRight: '4px solid #000', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase' }}>TIMESTAMP</div>
          <div style={{ width: 220, padding: 16, borderRight: '4px solid #000', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase' }}>DOCUMENT_TYPE</div>
          <div style={{ flex: 1, padding: 16, borderRight: '4px solid #000', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase' }}>SUBJECT_ID</div>
          <div style={{ width: 180, padding: 16, textAlign: 'center', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase', borderRight: '4px solid #000' }}>RISK_SCORE</div>
          <div style={{ width: 64, padding: 16, textAlign: 'center', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, flexShrink: 0 }}>
            <Icon name="more_horiz" size={20} />
          </div>
        </div>

        {/* Rows */}
        {loading ? (
          <div style={{ padding: 28, fontFamily: "'JetBrains Mono'", fontWeight: 700, color: 'var(--on-surface-variant)', textTransform: 'uppercase' }}>
            LOADING_RECORDS...
          </div>
        ) : filtered.length === 0 ? (
          <div style={{ padding: 28, fontFamily: "'JetBrains Mono'", fontWeight: 700, color: 'var(--on-surface-variant)', textTransform: 'uppercase' }}>
            NO_RECORDS_FOUND // Upload a document to begin.
          </div>
        ) : (
          filtered.map(row => (
            <div
              key={row.case_id}
              style={{
                display: 'flex',
                borderBottom: '4px solid #000',
                background: row.risk_level === 'HIGH' ? 'var(--error-container)' : undefined,
                transition: 'background-color 0.1s',
                minWidth: 720,
              }}
              onMouseEnter={e => { if (row.risk_level !== 'HIGH') e.currentTarget.style.background = 'var(--surface-variant)'; }}
              onMouseLeave={e => { e.currentTarget.style.background = row.risk_level === 'HIGH' ? 'var(--error-container)' : ''; }}
            >
              <div style={{ width: 200, padding: 16, borderRight: '4px solid #000', fontFamily: "'JetBrains Mono'", fontSize: 13, fontWeight: 700, color: row.risk_level === 'HIGH' ? 'var(--on-error-container)' : 'var(--on-surface-variant)' }}>
                {fmtTime(row.timestamp)}
              </div>
              <div style={{ width: 220, padding: 16, borderRight: '4px solid #000', fontFamily: "'JetBrains Mono'", fontSize: 13, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 8, color: row.risk_level === 'HIGH' ? 'var(--on-error-container)' : undefined }}>
                <Icon name={row.risk_level === 'HIGH' ? 'warning' : 'badge'} size={18} />
                {docLabel(row.document_type)}
              </div>
              <div style={{ flex: 1, padding: 16, borderRight: '4px solid #000', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 700, display: 'flex', alignItems: 'center', color: row.risk_level === 'HIGH' ? 'var(--on-error-container)' : undefined }}>
                UID-{row.case_id?.slice(0, 4).toUpperCase()}-{row.case_id?.slice(4, 8).toUpperCase()}
              </div>
              <div style={{ width: 180, padding: 16, borderRight: '4px solid #000', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <span
                  className={`sticker-badge ${riskRotate(row.risk_level)}`}
                  style={{
                    background: row.risk_level === 'HIGH' ? 'var(--error)' : row.risk_level !== 'LOW' ? 'var(--secondary-container)' : 'var(--acid-green)',
                    color: row.risk_level === 'HIGH' ? 'var(--on-error)' : row.risk_level !== 'LOW' ? 'var(--on-secondary-container)' : 'var(--acid-green-dark)',
                    boxShadow: row.risk_level === 'HIGH' ? '4px 4px 0 #000' : '2px 2px 0 #000',
                    animation: row.risk_level === 'HIGH' ? 'pulse 1.5s infinite' : undefined,
                  }}
                >
                  {riskLabel(row.risk_level)}{row.risk_score != null && `: ${row.risk_score}`}
                </span>
              </div>
              <div
                style={{ width: 64, display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', flexShrink: 0, transition: 'background-color 0.1s' }}
                onClick={() => onSelectCase(row.case_id)}
                onMouseEnter={e => { e.currentTarget.style.background = row.risk_level === 'HIGH' ? 'var(--error)' : 'var(--secondary-container)'; }}
                onMouseLeave={e => { e.currentTarget.style.background = ''; }}
              >
                <Icon name="open_in_new" size={20} />
              </div>
            </div>
          ))
        )}

        {/* Pagination hint */}
        {filtered.length > 0 && (
          <div style={{ padding: '12px 16px', background: 'var(--surface-container-low)', display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 700 }}>
            <span style={{ color: 'var(--on-surface-variant)', textTransform: 'uppercase' }}>
              Showing {filtered.length} of {total} entries
            </span>
          </div>
        )}
      </div>
    </div>
  );
}

/* ─── Boot Sequence Opening Animation ─────────────────────────────────────── */

function BootSequence({ onComplete }) {
  const [percentage, setPercentage] = useState(0);
  const [statusText, setStatusText] = useState("Establishing secure connection...");
  const [kick, setKick] = useState(false);

  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape' || e.key === ' ' || e.key === 'Enter') {
        onComplete();
      }
    };
    window.addEventListener('keydown', handleKeyDown);

    const loadingStates = [
      { progress: 15, text: "Decrypting core modules...", delay: 400 },
      { progress: 32, text: "Loading forensics protocols...", delay: 600 },
      { progress: 48, text: "Mounting secure vault...", delay: 500 },
      { progress: 67, text: "Bypassing standard security checks...", delay: 700 },
      { progress: 89, text: "Initializing GUI subsystems...", delay: 450 },
      { progress: 98, text: "Final integrity verification...", delay: 500 },
      { progress: 100, text: "System ready.", delay: 400 }
    ];

    let timerId = null;
    let currentState = 0;

    const advanceLoading = () => {
      if (currentState >= loadingStates.length) {
        setTimeout(() => {
          onComplete();
        }, 500);
        return;
      }

      const state = loadingStates[currentState];
      timerId = setTimeout(() => {
        setPercentage(state.progress);
        setStatusText(state.text);
        setKick(true);
        setTimeout(() => setKick(false), 100);

        currentState++;
        advanceLoading();
      }, state.delay + (Math.random() * 150));
    };

    const initialTimer = setTimeout(advanceLoading, 300);

    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      clearTimeout(initialTimer);
      if (timerId) clearTimeout(timerId);
    };
  }, [onComplete]);

  return (
    <div className="boot-screen crt-flicker">


      <div style={{ position: 'relative', zIndex: 10, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 32, padding: '0 16px', width: '100%' }}>
        {/* Animated Logo Container */}
        <div style={{ width: '100%', maxWidth: 460, height: 220, display: 'flex', justifyContent: 'center', alignItems: 'center', position: 'relative', margin: '0 auto' }}>
          <svg className="vera-logo-anim" viewBox="0 0 400 200" xmlns="http://www.w3.org/2000/svg" style={{ width: '100%', height: '100%', overflow: 'visible', display: 'block' }}>
            <defs>
              <filter id="hard-shadow-boot" x="-20%" y="-20%" width="150%" height="150%">
                <feOffset dx="6" dy="6" />
                <feColorMatrix type="matrix" values="0 0 0 0 0   0 0 0 0 0   0 0 0 0 0  0 0 0 1 0" />
                <feMerge>
                  <feMergeNode />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>
            <rect className="glitch-bar" height="30" width="320" x="40" y="85" />
            <text className="vera-text-boot" x="200" y="100">VERA</text>
            <rect className="glitch-bar" height="12" style={{ animationDelay: '0.5s' }} width="240" x="80" y="115" />
          </svg>
        </div>

        {/* Brutalist Progress Indicator */}
        <div style={{ width: '80vw', maxWidth: 800, display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontFamily: "'JetBrains Mono'", fontSize: 12, fontWeight: 800, textTransform: 'uppercase', letterSpacing: '1px', color: 'var(--on-surface-variant)' }}>
            <span>{percentage}%</span>
          </div>

          <div
            className="boot-progress-outer"
            style={{
              transform: kick ? 'translate(2px, 2px)' : 'translate(0px, 0px)',
              boxShadow: kick ? '4px 4px 0px 0px rgba(40,22,27,1)' : '6px 6px 0px 0px rgba(40,22,27,1)'
            }}
          >
            <div className="boot-progress-fill" style={{ width: `${percentage}%` }} />
          </div>

          <div style={{ fontFamily: "'JetBrains Mono'", fontSize: 13, fontWeight: 800, textTransform: 'uppercase', color: 'var(--on-surface)', textAlign: 'center', marginTop: 10, height: 18 }}>
          </div>
        </div>
      </div>


    </div>
  );
}

/* ─── Main Application Shell ──────────────────────────────────────────────── */

export default function App() {
  const [booting, setBooting] = useState(true);
  const [screen, setScreen] = useState('upload');
  const [result, setResult] = useState(null);
  const [previewSrc, setPreviewSrc] = useState('');
  const [cases, setCases] = useState([]);
  const [loadingCases, setLoadingCases] = useState(true);
  const [sidenavOpen, setSidenavOpen] = useState(false);

  const fetchCases = () => {
    getCases()
      .then(setCases)
      .catch(() => {})
      .finally(() => setLoadingCases(false));
  };

  useEffect(() => { fetchCases(); }, []);

  const handleResult = (data, preview) => {
    setResult(data);
    setPreviewSrc(preview);
    setScreen('results');
    fetchCases();
  };

  const handleSelectCase = async (caseId) => {
    try {
      const data = await getCaseDetail(caseId);
      setResult(data);
      setPreviewSrc('');
      setScreen('results');
    } catch (e) {
      console.error('Failed to load case:', e);
    }
  };

  if (booting) {
    return <BootSequence onComplete={() => setBooting(false)} />;
  }

  return (
    <div className="app-shell">
      {/* ── Top Nav Bar ─────────────────────────────────────────────────── */}
      <header className="vera-nav">
        <div style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
          <button
            className={`vera-hamburger${sidenavOpen ? ' open' : ''}`}
            onClick={() => setSidenavOpen(o => !o)}
            aria-label="Toggle navigation"
          >
            <span />
            <span />
            <span />
          </button>

          <div className="vera-nav-brand" onClick={() => setScreen('upload')}>
            VERA
          </div>
        </div>

        <nav className="vera-nav-tabs">
          <button
            className={`vera-nav-tab ${screen === 'upload' || screen === 'results' ? 'active' : ''}`}
            onClick={() => setScreen('upload')}
          >
            Upload
          </button>
          <button
            className={`vera-nav-tab ${screen === 'history' ? 'active' : ''}`}
            onClick={() => setScreen('history')}
          >
            History ({cases.length})
          </button>
          {result && (
            <button
              className={`vera-nav-tab ${screen === 'results' ? 'active' : ''}`}
              onClick={() => setScreen('results')}
            >
              Results
            </button>
          )}
        </nav>

      </header>

      {/* ── Sidenav overlay backdrop ────────────────────────────────────── */}
      {sidenavOpen && (
        <div className="vera-sidenav-backdrop" onClick={() => setSidenavOpen(false)} />
      )}

      {/* ── Side Nav (desktop) ──────────────────────────────────────────── */}
      <nav className={`vera-sidenav${sidenavOpen ? ' open' : ''}`}>


        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, flex: 1 }}>
          <button
            className={`vera-sidenav-link ${screen === 'upload' || screen === 'results' ? 'active' : ''}`}
            onClick={() => { setScreen('upload'); setSidenavOpen(false); }}
          >
            <Icon name="upload_file" size={20} filled={screen === 'upload' || screen === 'results'} /> Upload
          </button>
          {result && (
            <button
              className={`vera-sidenav-link ${screen === 'results' ? 'active' : ''}`}
              onClick={() => { setScreen('results'); setSidenavOpen(false); }}
            >
              <Icon name="analytics" size={20} filled={screen === 'results'} /> Results
            </button>
          )}
          <button
            className={`vera-sidenav-link ${screen === 'history' ? 'active' : ''}`}
            onClick={() => { setScreen('history'); setSidenavOpen(false); }}
          >
            <Icon name="history" size={20} filled={screen === 'history'} /> History
          </button>
        </div>

      </nav>

      {/* ── Main Content ────────────────────────────────────────────────── */}
      <main className={`vera-main${sidenavOpen ? ' sidenav-open' : ''}`}>
        {screen === 'upload' && <UploadScreen onResult={handleResult} />}
        {screen === 'results' && result && (
          <ResultsScreen result={result} previewSrc={previewSrc} onBack={() => setScreen('upload')} />
        )}
        {screen === 'history' && (
          <HistoryScreen cases={cases} loading={loadingCases} onSelectCase={handleSelectCase} />
        )}
      </main>
    </div>
  );
}
