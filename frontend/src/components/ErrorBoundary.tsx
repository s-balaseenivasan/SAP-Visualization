/**
 * The last line of defence: a render error shows a message, not a blank page.
 *
 * Without it (frontend audit F13) one exception anywhere in the tree
 * unmounted the whole application and left an empty white screen, which
 * reads as "the archive is down" and gives the user nothing to report.
 * Nothing confidential is shown or logged: only the fact of the failure.
 */

import { Component, type ErrorInfo, type ReactNode } from 'react';

interface State {
  failed: boolean;
}

export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  override state: State = { failed: false };

  static getDerivedStateFromError(): State {
    return { failed: true };
  }

  override componentDidCatch(_error: Error, _info: ErrorInfo): void {
    // Deliberately no console output of the error or component stack: they
    // can carry archive values, and the console is screenshotted into
    // tickets (see client.ts logging policy).
  }

  override render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="boot-state" role="alert">
        <p className="boot-state__text">
          Something went wrong while displaying this page. Reload to continue; if it happens
          again, note the time and the screen you were on.
        </p>
        <button type="button" className="btn btn--primary" onClick={() => window.location.reload()}>
          Reload
        </button>
      </div>
    );
  }
}
