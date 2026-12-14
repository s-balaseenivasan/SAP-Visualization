/**
 * One attachment, shown in a popup over the row detail.
 *
 * OWNER REQUEST 2026-12-07: "first show popup if user i waant full
 * screen then that option show it" - so an attachment opens in a MODAL
 * first, and full screen is an option the user chooses, never the
 * default. Before this, `RowDetail` drew a plain `target="_blank"` link:
 * the file left the application entirely and the user lost their place
 * in the grid.
 *
 * The server marks which files have previews. The popup displays PDFs,
 * images and text notes directly. The archive can also supply a plain-text
 * preview of Outlook messages while keeping the original file downloadable.
 * For other files the popup offers a download without fetching the bytes
 * until the user chooses it.
 *
 * ⚠ THE BYTES ARE FETCHED, NOT FRAMED FROM A URL. `<iframe src=api/...>`
 * would issue a request this code cannot observe: a 403, a 404 or a
 * FILE_002 "recorded, not delivered" would render as the browser's own
 * error page inside the dialog, and the user would read an authorization
 * refusal as a corrupt file. Fetching first means an error is shown as
 * this application's own message, and the object URL is revoked on
 * close so the bytes do not linger.
 *
 * ⚠ FULL SCREEN IS THE NATIVE FULLSCREEN API, NOT A CSS CLASS. A
 * maximised div still sits inside the browser chrome; `requestFullscreen`
 * is what the owner asked for. It can be refused (permissions policy,
 * an unsupported browser), so the button is only rendered when the API
 * is present, and a refusal falls back to an expanded dialog rather
 * than leaving the user with a button that silently does nothing.
 */
import { useCallback, useEffect, useId, useRef, useState } from 'react';

import {
  ACCEPT_ANY, ApiError, attachmentPath, downloadAttachment, recordAttachmentPath, recordMessagePreview, send,
} from '../api/client';
import type { DocumentAttachmentFile, OutlookMessagePreview, TraceRowKey } from '../api/types';
import { formatInteger } from '../format';
import { Icon } from './Icons';

interface AttachmentViewerProps {
  /** The T-Code key the file belongs to, for the download URL. */
  tcodeKey: string;
  /** The file to show. `null` closes the popup. */
  file: (Pick<DocumentAttachmentFile, 'attachment_id' | 'title' | 'size_bytes' | 'inline'> &
    Partial<Pick<DocumentAttachmentFile, 'type' | 'line_items'>>) | null;
  traceRow?: TraceRowKey;
  recordId?: string;
  onClose: () => void;
  /** Focus returns here on close - WebKit does not focus a clicked button. */
  returnFocus?: React.RefObject<HTMLElement | null>;
}

type Load =
  | { kind: 'idle' }
  | { kind: 'loading' }
  | { kind: 'ready'; url: string; mediaType: string }
  | { kind: 'text'; text: string }
  | { kind: 'message'; message: OutlookMessagePreview }
  | { kind: 'download-only' }
  | { kind: 'failed'; message: string; code: string | null };

/** Bytes, in the units a user reads. */
function readableSize(bytes: number | null): string {
  if (bytes === null) return 'size not recorded';
  if (bytes < 1024) return `${formatInteger(bytes)} bytes`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function MessagePreview({ message }: { message: OutlookMessagePreview }): React.JSX.Element {
  const details = [
    ['Subject', message.subject], ['From', message.sender], ['To', message.recipients],
    ['Cc', message.cc], ['Sent', message.sent_at ? new Date(message.sent_at).toLocaleString() : null],
  ];
  return (
    <div className="attachment-viewer__text">
      <dl>
        {details.map(([label, value]) => value && (
          <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
        ))}
      </dl>
      {message.body ? <pre>{message.body}</pre> : <p>Download the message for its formatted body.</p>}
      {message.body_truncated && <p>Download the message to read the full body.</p>}
      {message.attachments.length > 0 && (
        <>
          <h3>Files included in the message</h3>
          <ul>{message.attachments.map(({ filename }) => <li key={filename}>{filename}</li>)}</ul>
        </>
      )}
    </div>
  );
}

export function AttachmentViewer({
  tcodeKey,
  file,
  traceRow,
  recordId,
  onClose,
  returnFocus,
}: AttachmentViewerProps): React.JSX.Element | null {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const [load, setLoad] = useState<Load>({ kind: 'idle' });
  const [isFull, setIsFull] = useState(false);
  // A download's own outcome, separate from the preview's: a refused
  // download must be shown, not saved to disk as an error document.
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const open = file !== null;
  const path = file ? (recordId
    ? recordAttachmentPath(tcodeKey, recordId, file.attachment_id)
    : attachmentPath(tcodeKey, file.attachment_id, traceRow)) : '';

  useEffect(() => {
    setDownloadError(null);
  }, [file]);

  /* The native dialog gives focus trapping, Escape, and inertness for
     the rest of the page - the same reasons `SidePanel` uses it. */
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  useEffect(() => {
    if (!open) returnFocus?.current?.focus();
  }, [open, returnFocus]);

  /* Fetch the bytes for a previewable file. Not for a download-only one:
     requesting those here would pull megabytes nobody asked to see. */
  useEffect(() => {
    if (!file || !file.inline) {
      setLoad({ kind: 'idle' });
      return;
    }
    const request = new AbortController();
    let url: string | null = null;
    setLoad({ kind: 'loading' });
    (async () => {
      try {
        if (recordId && file.type === 'MSG') {
          const message = await recordMessagePreview(path, request.signal);
          if (!request.signal.aborted) setLoad(message ? { kind: 'message', message } : { kind: 'download-only' });
          return;
        }
        /* Through the client's single HTTP path, so a refusal arrives as an
           ApiError carrying the server's RFC 7807 `code` and `detail` and an
           expired session returns to sign-in. This used to be a raw
           `fetch` whose error parsing read `body.error.code` - a field this
           API never sends - and whose catch tested `instanceof ApiError`,
           which could never be true (frontend audit F4). */
        const response = await send(
          'GET',
          path,
          {
            accept: ACCEPT_ANY,
            failureMessage: 'The archive refused this file.',
            signal: request.signal,
          },
        );
        const blob = await response.blob();
        if (request.signal.aborted) return;
        const mediaType = response.headers.get('Content-Type') ?? blob.type;
        if (mediaType.startsWith('text/plain')) {
          const buffer = new Uint8Array(await blob.arrayBuffer());
          // SAP note files may be UTF-8 or an OEM export with a UTF-16 BOM.
          const encoding = buffer[0] === 0xff && buffer[1] === 0xfe ? 'utf-16le'
            : buffer[0] === 0xfe && buffer[1] === 0xff ? 'utf-16be' : 'utf-8';
          if (!request.signal.aborted) setLoad({ kind: 'text', text: new TextDecoder(encoding).decode(buffer) });
          return;
        }
        url = URL.createObjectURL(blob);
        setLoad({
          kind: 'ready',
          url,
          mediaType,
        });
      } catch (error) {
        if (request.signal.aborted) return;
        setLoad({
          kind: 'failed',
          message:
            error instanceof ApiError
              ? error.message
              : 'The file could not be loaded. The archive may be unreachable.',
          code: error instanceof ApiError ? error.code : null,
        });
      }
    })();
    return () => {
      request.abort();
      // Revoke on close, so the bytes are not held after the popup goes.
      if (url) URL.revokeObjectURL(url);
    };
  }, [recordId, file, path]);

  /* Track full screen from the EVENT, not from the click: the browser
     can refuse the request, and Escape exits full screen without any
     click at all. Reading the event keeps the button's label honest. */
  useEffect(() => {
    function onChange(): void {
      setIsFull(document.fullscreenElement !== null);
    }
    document.addEventListener('fullscreenchange', onChange);
    return () => document.removeEventListener('fullscreenchange', onChange);
  }, []);

  const toggleFull = useCallback(async () => {
    const target = frameRef.current;
    if (!target) return;
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await target.requestFullscreen();
    } catch {
      /* Refused (permissions policy, unsupported). The dialog stays as
         it is rather than leaving a button that does nothing visible. */
      setIsFull(false);
    }
  }, []);

  if (!file) return null;

  const supportsFullscreen =
    typeof document !== 'undefined' &&
    'fullscreenEnabled' in document &&
    document.fullscreenEnabled;
  const name = file.title ?? 'Attachment';

  const download = (): void => {
    setDownloading(true);
    setDownloadError(null);
    downloadAttachment(path, name)
      .catch((error: unknown) => {
        setDownloadError(
          error instanceof ApiError
            ? `${error.message} (${error.code})`
            : 'The file could not be downloaded. The archive may be unreachable.',
        );
      })
      .finally(() => setDownloading(false));
  };

  return (
    <dialog
      ref={dialogRef}
      className="attachment-viewer"
      aria-labelledby={titleId}
      onClose={onClose}
      onCancel={onClose}
    >
      <div className="attachment-viewer__body">
        <header className="attachment-viewer__head">
          <div className="attachment-viewer__titles">
            <h2 id={titleId} className="attachment-viewer__title">
              {name}
            </h2>
            <p className="attachment-viewer__meta">
              {file.type ?? 'Attachment'} · {readableSize(file.size_bytes)}
              {file.line_items ? ` · line items ${file.line_items}` : ''}
            </p>
          </div>
          <div className="attachment-viewer__actions">
            {/* Full screen is OFFERED, never the default (owner, 2026-12-07).
                Only for a file actually being previewed: full-screening a
                download card would show a maximised button. */}
            {supportsFullscreen && (load.kind === 'ready' || load.kind === 'text' || load.kind === 'message') && (
              <button
                type="button"
                className="attachment-viewer__btn"
                onClick={toggleFull}
                aria-pressed={isFull}
              >
                <Icon name={isFull ? 'chevron-down' : 'chevron-up'} />
                {isFull ? 'Exit full screen' : 'Full screen'}
              </button>
            )}
            <button
              type="button"
              className="attachment-viewer__btn"
              onClick={download}
              disabled={downloading}
            >
              <Icon name="download" /> {downloading ? 'Downloading…' : 'Download'}
            </button>
            <button
              type="button"
              className="attachment-viewer__close"
              aria-label="Close"
              onClick={onClose}
            >
              <Icon name="close" />
            </button>
          </div>
        </header>

        {downloadError && (
          <p className="alert alert--error" role="alert">
            Download failed: {downloadError}
          </p>
        )}

        <div className="attachment-viewer__frame" ref={frameRef}>
          {!file.inline ? (
            /* THE MAJORITY CASE - 5,578 of 8,805 files. Stated as a
               property of the TYPE, not as a failure: a user who reads
               "could not be displayed" looks for a fault that is not
               there. */
            <div className="attachment-viewer__notice">
              <Icon name="attachment" />
              <p className="attachment-viewer__notice-head">
                This file type opens outside the browser
              </p>
              <p>
                {file.type ? `${file.type} files` : 'Files of this type'} cannot be
                displayed in a web page. Download it to open it in the
                application it belongs to.
              </p>
              <button
                type="button"
                className="attachment-viewer__btn attachment-viewer__btn--primary"
                onClick={download}
                disabled={downloading}
              >
                <Icon name="download" />{' '}
                {downloading ? 'Downloading…' : `Download ${readableSize(file.size_bytes)}`}
              </button>
            </div>
          ) : load.kind === 'loading' || load.kind === 'idle' ? (
            <p className="attachment-viewer__notice">Loading the file…</p>
          ) : load.kind === 'failed' ? (
            <div className="attachment-viewer__notice attachment-viewer__notice--error">
              <p className="attachment-viewer__notice-head">
                The file could not be shown
              </p>
              <p>{load.message}</p>
              {load.code && <p className="attachment-viewer__code">{load.code}</p>}
            </div>
          ) : load.kind === 'text' ? (
            <div className="attachment-viewer__text"><pre>{load.text}</pre></div>
          ) : load.kind === 'message' ? (
            <MessagePreview message={load.message} />
          ) : load.kind === 'download-only' ? (
            <p className="attachment-viewer__notice">Preview unavailable. Download the original message to open it.</p>
          ) : load.mediaType.startsWith('image/') ? (
            <img
              className="attachment-viewer__image"
              src={load.url}
              alt={name}
            />
          ) : load.mediaType.split(';')[0]?.trim().toLowerCase() !== 'application/pdf' ? (
            /* Only a PDF is ever framed. The server marks PDFs and images
               inline (`serving.INLINE_MEDIA_TYPES`) and sends `nosniff`, so
               nothing else should arrive here - but framing whatever type
               does arrive would render an HTML or SVG blob as a document in
               this origin. A `sandbox` attribute was considered instead and
               rejected: Chromium refuses to run its PDF viewer in a
               sandboxed frame, which would break every legitimate preview
               (frontend audit S2, 2026-12-08). */
            <p className="attachment-viewer__notice">
              This file type cannot be previewed. Use Download to open it.
            </p>
          ) : (
            /* A PDF, in an <iframe>.

               ⚠ IT WAS AN `<object>`, AND THE PAGE'S OWN CSP BLOCKED IT.
               Measured 2026-12-07 in Chromium, from the browser's console:
               *"Loading plugin data from 'blob:...' violates the following
               Content Security Policy directive: \"object-src 'none'\".
               The action has been blocked."* The user then saw the
               element's FALLBACK content - "This browser cannot display
               the file inline" - which blames the browser for what was
               really this application's own policy, and is the worst kind
               of wrong message: it sends someone looking for a fault that
               does not exist.

               `object-src 'none'` is deliberate hardening and is KEPT. An
               <iframe> is governed by `frame-src`, which `index.html` now
               grants as `'self' blob:` - narrower than re-admitting plugin
               content application-wide to fix one screen.

               A download link sits in the header for every file, so losing
               <object>'s fallback child costs the user nothing. */
            <iframe
              className="attachment-viewer__object"
              src={load.url}
              title={name}
            />
          )}
        </div>
      </div>
    </dialog>
  );
}
