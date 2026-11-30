import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import { loadCodes } from "./format";
import "./index.css";

loadCodes().finally(() => createRoot(document.getElementById("root")).render(<StrictMode><App /></StrictMode>));
