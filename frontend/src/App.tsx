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
import { SourceCodeView } from "./pages/SourceCodeView";
import { RuntimeView } from "./pages/RuntimeView";
import { McpServersView } from "./pages/McpServersView";
import { AgentsView, AgentView } from "./pages/AgentsView";
import { SettingsPage } from "./pages/SettingsPage";
import { ProjectHome } from "./pages/ProjectHome";

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<ProjectsPage />} />
      <Route path="/settings" element={<SettingsPage />} />
      <Route path="/projects/:slug" element={<ProjectLayout />}>
        <Route index element={<ProjectHome />} />
        <Route path="dashboard" element={<DashboardView />} />
        <Route path="sources" element={<SourcesView />} />
        <Route path="code" element={<SourceCodeView />} />
        <Route path="runtime" element={<RuntimeView />} />
        <Route path="git" element={<GitSyncView />} />
        <Route path="page/*" element={<PageView />} />
        <Route path="mcp" element={<McpServersView />} />
        <Route path="audit" element={<AuditView />} />
        <Route path="agents" element={<AgentsView />} />
        <Route path="agents/:agentId" element={<AgentView />} />
        <Route path="diagrams/*" element={<DiagramsView />} />
        <Route path="search" element={<SearchView />} />
        {/* Phone screens, which the layout draws. A wide window opens the matching view instead. */}
        <Route path="agent/*" element={null} />
        <Route path="browse/:mode" element={null} />
        <Route path="more" element={null} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
