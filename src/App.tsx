import { useLayoutEffect } from "react";
import { Link, Route, Routes, Outlet, useLocation, useNavigationType } from "react-router-dom";
import Navbar from "./components/Navbar";
import { PorcelainModelManagerProvider } from "./stores/PorcelainModelManager";
import Reconstruction from "./pages/Reconstruction";
import Multiview from "./pages/Multiview";
import TimelinePage from "./pages/Timeline";
import Comparison from "./pages/Comparison";
import Fingerprint from "./pages/Fingerprint";
import Quality from "./pages/Quality";
import EngineCompare from "./pages/EngineCompare";
import AIExplain from "./pages/AIExplain";
import Library from "./pages/Library";
import Artifact from "./pages/Artifact";
import Auth from "./pages/Auth";
import Learning from "./pages/Learning";
import { AuthProvider, CatalogProvider } from "./stores/Platform";
import ShapeReconstruction from "./pages/Profiles/Reconstruct";
import { ProfileHome, ShapeEvolution, ShapeSpace } from "./pages/Profiles/Explore";
import { ShapeLab, ShapeLearning } from "./pages/Profiles/Learning";
import ShapeStudy from "./pages/Profiles/Study";
import { ProfileProvider } from "./pages/Profiles/shared";

function Layout() {
  const { pathname } = useLocation();
  const navigation = useNavigationType();
  useLayoutEffect(() => {
    if (navigation === "PUSH") window.scrollTo(0, 0);
  }, [pathname, navigation]);
  return (
    <div className="flex min-h-full flex-col">
      <Navbar />
      <main className="flex-1 pb-20 lg:pb-0">
        <Outlet />
      </main>
      <footer className="border-t border-ink/10 py-8 text-center lg:py-10">
        <p className="font-display text-sm tracking-[0.3em] text-ink">
          器见千年
        </p>
        <p className="mt-2 flex items-center justify-center gap-4 text-xs text-ink-soft">
          <span>中国古瓷三维重建与器型学习平台</span>
          <Link to="/shape-lab" className="underline underline-offset-4 hover:text-ink">
            精度评测数据
          </Link>
        </p>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <CatalogProvider>
        <PorcelainModelManagerProvider>
          <ProfileProvider>
          <Routes>
            <Route element={<Layout />}>
              <Route path="/" element={<ProfileHome />} />
              <Route path="/shape-reconstruction" element={<ShapeReconstruction />} />
              <Route path="/shape-space" element={<ShapeSpace />} />
              <Route path="/shape-evolution" element={<ShapeEvolution />} />
              <Route path="/shape-learning" element={<ShapeLearning />} />
              <Route path="/shape-lab" element={<ShapeLab />} />
              <Route path="/shape-study" element={<ShapeStudy />} />
              <Route path="/reconstruction" element={<Reconstruction />} />
              <Route path="/multiview" element={<Multiview />} />
              <Route path="/timeline" element={<TimelinePage />} />
              <Route path="/comparison" element={<Comparison />} />
              <Route path="/fingerprint" element={<Fingerprint />} />
              <Route path="/quality" element={<Quality />} />
              <Route path="/engine-compare" element={<EngineCompare />} />
              <Route path="/ai-explain" element={<AIExplain />} />
              <Route path="/library" element={<Library />} />
              <Route path="/library/:id" element={<Artifact />} />
              <Route path="/learning" element={<Learning />} />
              <Route path="/auth" element={<Auth />} />
            </Route>
          </Routes>
          </ProfileProvider>
        </PorcelainModelManagerProvider>
      </CatalogProvider>
    </AuthProvider>
  );
}
