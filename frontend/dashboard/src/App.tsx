import SessionViewer from "./components/SessionViewer";

export default function App() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <header className="site-header">
        <div className="header-inner">
          <div className="brand-lockup" aria-label="ViewSense dashboard">
            <span className="brand-accent" aria-hidden="true" />
            <div>
              <p className="brand-name">ViewSense</p>
              <p className="brand-subtitle">Visual voice assistant</p>
            </div>
          </div>
          <span className="foundation-label">Read-only viewer</span>
        </div>
      </header>

      <main className="main-content" id="main-content" tabIndex={-1}>
        <SessionViewer />
      </main>
    </div>
  );
}
