import { useEffect, useId, useState } from 'react';

import { ApiError, traceAttachments } from '../api/client';
import type { TraceAttachmentFile, TraceRowKey } from '../api/types';
import { formatInteger } from '../format';
import { AttachmentViewer } from './AttachmentViewer';

const OBJECT_LABELS: Record<TraceAttachmentFile['linked_to'], string> = {
  vendor: 'Vendor',
  material: 'Material',
  purchase_order: 'Purchase order',
};

type Load =
  | { kind: 'loading' }
  | { kind: 'error'; message: string }
  | { kind: 'ready'; files: TraceAttachmentFile[] };

export function TraceAttachments({
  tcodeKey,
  row,
}: {
  tcodeKey: string;
  row: TraceRowKey;
}): React.JSX.Element {
  const titleId = useId();
  const [load, setLoad] = useState<Load>({ kind: 'loading' });
  const [viewing, setViewing] = useState<TraceAttachmentFile | null>(null);
  const { tree_sequence_id, tree_line_number } = row;

  useEffect(() => {
    const request = new AbortController();
    traceAttachments(tcodeKey, { tree_sequence_id, tree_line_number }, request.signal)
      .then((files) => {
        if (!request.signal.aborted) setLoad({ kind: 'ready', files });
      })
      .catch((error: unknown) => {
        if (request.signal.aborted) return;
        setLoad({
          kind: 'error',
          message: error instanceof ApiError
            ? `${error.message} (${error.code})`
            : 'The attachments could not be read.',
        });
      });
    return () => request.abort();
  }, [tcodeKey, tree_sequence_id, tree_line_number]);

  return (
    <section className="row-detail__section" aria-labelledby={titleId}>
      <h3 id={titleId}>Related attachments</h3>
      {load.kind === 'loading' && <p className="loading row-detail__note" role="status">Reading attachments…</p>}
      {load.kind === 'error' && <p className="alert alert--error row-detail__note" role="alert">{load.message}</p>}
      {load.kind === 'ready' && (load.files.length > 0 ? (
        <div className="row-detail__files">
          <table className="row-detail__table">
            <caption className="visually-hidden">Archived attachments for this trace row</caption>
            <thead>
              <tr>
                <th scope="col">Related object</th>
                <th scope="col">File</th>
                <th scope="col" className="numeric">Size</th>
                <th scope="col"><span className="visually-hidden">Open</span></th>
              </tr>
            </thead>
            <tbody>
              {load.files.map((file) => (
                <tr key={file.attachment_id}>
                  <td>{OBJECT_LABELS[file.linked_to]} {file.object_key}</td>
                  <td>{file.title}</td>
                  <td className="numeric">{formatInteger(file.size_bytes)} bytes</td>
                  <td>
                    <button
                      type="button"
                      className="row-detail__open"
                      aria-label={`Open ${file.title}`}
                      onClick={() => setViewing(file)}
                    >Open</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="row-detail__note">The archive holds no matching attachments for this trace row.</p>
      ))}
      <AttachmentViewer tcodeKey={tcodeKey} traceRow={row} file={viewing} onClose={() => setViewing(null)} />
    </section>
  );
}
