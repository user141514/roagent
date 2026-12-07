import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import "@fontsource-variable/inter/wght.css";
import "@fontsource-variable/newsreader/wght.css";
import "@fontsource-variable/dm-sans/wght.css";
import "@fontsource-variable/fraunces/wght.css";
import "./styles.css";
import "./claude-theme.css";
import "./workbench.css";
import "./studio-shell.css";
import "./terminal-workspace.css";
import "./studio-chat.css";
import "./settings-center.css";
import "./watercolor-motion.css";
import "./worker-lifecycle.css";
import "./console-layout.css";
import "./console-overview.css";
import "./observation-console.css";

const root = document.getElementById("root");
if (!root) {
  throw new Error("root element missing");
}

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
