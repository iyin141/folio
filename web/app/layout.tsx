import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import "./globals.css";
import NavigationProgress from "@/components/NavigationProgress";
import RouteFade from "@/components/RouteFade";
import Sidebar from "@/components/Sidebar";
import Providers from "./providers";

// Barlow Condensed (SIL OFL 1.1), vendored in public/fonts so the build never touches Google Fonts.
const display = localFont({
  src: [
    { path: "../public/fonts/BarlowCondensed-500.woff2", weight: "500" },
    { path: "../public/fonts/BarlowCondensed-600.woff2", weight: "600" },
    { path: "../public/fonts/BarlowCondensed-700.woff2", weight: "700" },
  ],
  variable: "--font-display",
  display: "swap",
});

export const metadata: Metadata = { title: "Folio: ask a library", description: "Library-scale book Q&A with the retrieval trace in plain sight." };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

// Dark is the default; this runs before paint so a saved light choice never flashes dark.
const themeScript = `try{if(localStorage.getItem("folio-theme")==="light"){var c=document.documentElement.classList;c.remove("dark");c.add("light")}}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`dark ${display.variable}`} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeScript }} /></head>
      <body>
        <a className="skip" href="#main">Skip to content</a>
        <NavigationProgress />
        <Sidebar />
        <div className="main">
          <div className="beta-banner" role="note"><span className="beta-tag">Beta</span>This is a beta version: answers, scores and the library are still being tested and may change.</div>
          <main id="main" className="page-shell">
            <Providers><RouteFade>{children}</RouteFade></Providers>
          </main>
        </div>
      </body>
    </html>
  );
}
