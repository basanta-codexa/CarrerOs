import { Link, NavLink, Outlet, Route, Routes } from 'react-router-dom'

function Layout() {
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link className="brand" to="/">
          <span className="brand-mark" aria-hidden="true">
            C
          </span>
          <span className="brand-name">CareerOS</span>
        </Link>
        <nav className="nav" aria-label="Primary">
          <NavLink className="nav-link" to="/" end>
            Jobs
          </NavLink>
        </nav>
        <div className="sidebar-footer">Human-supervised job search</div>
      </aside>
      <div className="main">
        <Outlet />
      </div>
    </div>
  )
}

function JobsPlaceholder() {
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Jobs</h1>
          <p className="page-subtitle">
            Roles discovered across startup, MNC, and service-based company boards.
          </p>
        </div>
      </div>
      <div className="card empty-state">
        <h2>Job browser coming next</h2>
        <p>
          The app shell and design system are in place. The searchable jobs table
          lands in the next step.
        </p>
      </div>
    </div>
  )
}

function JobDetailPlaceholder() {
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Job detail</h1>
          <p className="page-subtitle">
            Match score, eligibility, and evidence will appear here.
          </p>
        </div>
      </div>
      <div className="card empty-state">
        <h2>Detail view coming next</h2>
        <p>This placeholder is replaced by the real job detail in the following step.</p>
      </div>
    </div>
  )
}

function NotFound() {
  return (
    <div className="page">
      <div className="card empty-state">
        <h2>Page not found</h2>
        <p>The page you requested does not exist.</p>
        <p style={{ marginTop: 16 }}>
          <Link to="/">Back to jobs</Link>
        </p>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<JobsPlaceholder />} />
        <Route path="jobs/:jobId" element={<JobDetailPlaceholder />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
