import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useEffect } from "react";
import { AppLayout, PublicLayout } from "./components/Layout";
import { AppProvider, RequireAuth } from "./context";
import Answers from "./pages/Answers";
import Dashboard from "./pages/Dashboard";
import Email from "./pages/Email";
import GoogleForms from "./pages/GoogleForms";
import Home from "./pages/Home";
import JobApply from "./pages/JobApply";
import Login from "./pages/Login";
import Profile from "./pages/Profile";
import ResumePage from "./pages/ResumePage";
import Templates from "./pages/Templates";
import MemoryPage from "./pages/MemoryPage";

function ScrollTop() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo(0, 0); }, [pathname]);
  return null;
}

export default function App() {
  return (
    <AppProvider>
      <ScrollTop />
      <Routes>
        <Route element={<PublicLayout />}>
          <Route path="/" element={<Home />} />
          <Route path="/login" element={<Login />} />
        </Route>
        <Route element={<RequireAuth><AppLayout /></RequireAuth>}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/jobs" element={<JobApply />} />
          <Route path="/forms" element={<GoogleForms />} />
          <Route path="/email" element={<Email />} />
          <Route path="/answers" element={<Answers />} />
          <Route path="/account/profile" element={<Profile />} />
          <Route path="/account/resume" element={<ResumePage />} />
          <Route path="/account/templates" element={<Templates />} />
          <Route path="/account/memory" element={<MemoryPage />} />
          <Route path="/account" element={<Navigate to="/account/profile" replace />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppProvider>
  );
}
