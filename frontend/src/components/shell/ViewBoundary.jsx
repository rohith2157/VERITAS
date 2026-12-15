import React, { Component } from 'react';
import { RotateCw, TriangleAlert } from 'lucide-react';
import { Button, EmptyState, Skeleton } from '../ui';

/** Contains a failed view so that the header stays usable. Use `key` to reset it per view. */
export class ViewBoundary extends Component {
  state = { error: null };

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    const notLoaded = /dynamically imported module|module script|Loading chunk|preload/i.test(error.message || '');
    return (
      <div className="vx-card" role="alert">
        <EmptyState
          icon={TriangleAlert}
          title={notLoaded ? 'This view did not load' : 'This view stopped working'}
          action={<Button icon={RotateCw} onClick={() => window.location.reload()}>Reload the page</Button>}
        >
          {notLoaded
            ? 'The browser could not download a part of the app. Check your connection, then reload.'
            : 'An error in this view stopped it. Your saved work is not affected. Reload to open it again.'}
        </EmptyState>
      </div>
    );
  }
}

export function ViewSkeleton() {
  return (
    <div className="vx-page" aria-busy="true">
      <Skeleton rows={1} height={42} />
      <div className="vx-card"><Skeleton rows={3} height={22} /></div>
      <div className="vx-grid">
        <div className="vx-card"><Skeleton rows={5} /></div>
        <div className="vx-card"><Skeleton rows={5} /></div>
      </div>
    </div>
  );
}
