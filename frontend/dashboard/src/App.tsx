import SessionViewer from "./components/SessionViewer";

export default function App() {
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>
      <SessionViewer />
    </div>
  );
}
