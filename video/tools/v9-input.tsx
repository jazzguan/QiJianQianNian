import React from "react";
import { createRoot } from "react-dom/client";
import { UploadPanel } from "../../src/components/UploadPanel";
import "../../src/index.css";
createRoot(document.getElementById("panel")!).render(
  <UploadPanel onReconstruct={() => {}} />,
);
