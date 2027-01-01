import { Link, NavLink, Outlet, Route, Routes } from 'react-router-dom'

import JobsPage from './pages/JobsPage'
import JobDetailPage from './pages/JobDetailPage'
import ApplicationsPage from './pages/ApplicationsPage'
import ApplicationDetailPage from './pages/ApplicationDetailPage'
import DataPage from './pages/DataPage'
import ProfilePage from './pages/ProfilePage'
import SearchPage from './pages/SearchPage'
import HomePage from './pages/HomePage'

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
            Home
          </NavLink>
          <div className="nav-section-label">Getting started</div>
          <NavLink className="nav-link" to="/profile">
            Profile
          </NavLink>
          <NavLink className="nav-link" to="/search">
            Search
          </NavLink>
          <div className="nav-section-label">Review and apply</div>
          <NavLink className="nav-link" to="/jobs">
            Jobs
          </NavLink>
          <NavLink className="nav-link" to="/applications">
            Applications
          </NavLink>
          <div className="nav-section-label">Your data</div>
          <NavLink className="nav-link" to="/data">
            Data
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

function NotFound() {
  return (
    <div className="page">
      <div className="card empty-state">
        <h2>Page not found</h2>
        <p>The page you requested does not exist.</p>
        <p style={{ marginTop: 16 }}>
          <Link to="/jobs">Back to jobs</Link>
        </p>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<HomePage />} />
        <Route path="jobs" element={<JobsPage />} />
        <Route path="jobs/:jobId" element={<JobDetailPage />} />
        <Route path="applications" element={<ApplicationsPage />} />
        <Route
          path="applications/:applicationId"
          element={<ApplicationDetailPage />}
        />
        <Route path="data" element={<DataPage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  )
}
