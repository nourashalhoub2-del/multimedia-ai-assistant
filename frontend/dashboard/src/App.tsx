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
          <span className="foundation-label">Dashboard foundation</span>
        </div>
      </header>

      <main className="main-content" id="main-content" tabIndex={-1}>
        <section className="empty-state" aria-labelledby="dashboard-title">
          <p className="eyebrow">Week 1 foundation</p>
          <h1 id="dashboard-title">Dashboard features are not connected yet</h1>
          <p className="empty-state-copy">
            This scaffold establishes the responsive ViewSense dashboard shell.
            Live sessions, frames, questions, and history will be added only
            after their planned APIs are implemented.
          </p>

          <div className="foundation-note">
            <span className="foundation-dot" aria-hidden="true" />
            <p>
              The page currently contains structure and styling only. It does
              not display camera data or assistant activity.
            </p>
          </div>
        </section>
      </main>
    </div>
  );
}
