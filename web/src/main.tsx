import "@fontsource-variable/atkinson-hyperlegible-next";
import { createRoot } from "react-dom/client";
import { Crash } from "./Crash";
import { Gate } from "./Gate";
import "./styles.css";

createRoot(document.getElementById("root")!).render(<Crash><Gate /></Crash>);
