import { useEffect, useId, useRef, useState } from 'react';

import { ApiError, recordAttachments } from '../api/client';
import type { RecordAttachmentFile } from '../api/types';
import { formatInteger } from '../format';
import { AttachmentViewer } from './AttachmentViewer';

export function RecordAttachments({ tcodeKey, recordId }: {
  tcodeKey: string;
  recordId: string;
}): React.JSX.Element {
  const titleId = useId();
  const opener = useRef<HTMLButtonElement | null>(null);
  const [files, setFiles] = useState<RecordAttachmentFile[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [viewing, setViewing] = useState<RecordAttachmentFile | null>(null);

  useEffect(() => {
    const request = new AbortController();
    recordAttachments(tcodeKey, recordId, request.signal)
      .then((result) => { if (!request.signal.aborted) setFiles(result); })
      .catch((cause: unknown) => {
        if (!request.signal.aborted) setError(cause instanceof ApiError
          ? `${cause.message} (${cause.code})` : 'The attachments could not be read.');
      });
    return () => request.abort();
  }, [tcodeKey, recordId]);

  return (
    <section className="row-detail__section" aria-labelledby={titleId}>
      <h3 id={titleId}>Attachments</h3>
      {error ? <p className="alert alert--error row-detail__note" role="alert">{error}</p> : files === null ? (
        <p className="loading row-detail__note" role="status">Reading attachments…</p>
      ) : files.length === 0 ? (
        <p className="row-detail__note">No archived attachments are linked to this record.</p>
      ) : (
        <div className="row-detail__files">
          <table className="row-detail__table">
            <caption className="visually-hidden">Archived files linked to this record</caption>
            <thead>
              <tr><th scope="col">File</th><th scope="col">Archive reference</th><th scope="col" className="numeric">Size</th>
                <th scope="col"><span className="visually-hidden">Open or status</span></th></tr>
            </thead>
            <tbody>
              {files.map((file) => (
                <tr key={file.attachment_id}>
                  <td>{file.title}</td><td>{file.reference || '—'}</td>
                  <td className="numeric">{formatInteger(file.size_bytes)} bytes</td>
                  <td>{file.withheld ? 'Withheld' : (
                    <button
                      type="button" className="row-detail__open" aria-label={`Open ${file.title}`}
                      onClick={(event) => { opener.current = event.currentTarget; setViewing(file); }}
                    >Open</button>
                  )}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <AttachmentViewer tcodeKey={tcodeKey} recordId={recordId} file={viewing} returnFocus={opener} onClose={() => setViewing(null)} />
    </section>
  );
}
