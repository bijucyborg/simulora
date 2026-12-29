import { Component, type ReactNode } from "react";

/** Keeps a mistake in one screen from blanking the whole app. */
export class Crash extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <section className="settings">
        <h1>This screen could not be shown</h1>
        <p className="alert" role="alert">Something in the app went wrong. Your plans and connections are not affected.</p>
        <div className="actions"><button className="primary" onClick={() => location.reload()}>Reload the page</button></div>
      </section>
    );
  }
}
