import { Navigate, Route, Routes } from "react-router-dom";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ProjectLayout } from "./pages/ProjectLayout";
import { DashboardView } from "./pages/DashboardView";
import { PageView } from "./pages/PageView";
import { AuditView } from "./pages/AuditView";
import { DiagramsView } from "./pages/DiagramsView";
import { SearchView } from "./pages/SearchView";
import { SourcesView } from "./pages/SourcesView";
import { GitSyncView } from "./pages/GitSyncView";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<ProjectsPage />} />
      <Route path="/projects/:slug" element={<ProjectLayout />}>
        <Route index element={<Navigate to="page/systems/overview.md" replace />} />
        <Route path="dashboard" element={<DashboardView />} />
        <Route path="sources" element={<SourcesView />} />
        <Route path="git" element={<GitSyncView />} />
        <Route path="page/*" element={<PageView />} />
        <Route path="audit" element={<AuditView />} />
        <Route path="diagrams" element={<DiagramsView />} />
        <Route path="search" element={<SearchView />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
