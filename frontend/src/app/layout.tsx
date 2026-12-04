import type { Metadata } from "next";
import localFont from "next/font/local";
import React from "react";
import "./globals.css";
import { AuthProvider } from "../lib/auth-context";
import { I18nProvider } from "../lib/i18n/provider";
import { QueryProvider } from "../lib/query/query-provider";
import { AppShell } from "../components/features/navigation/app-shell";

// Self-hosted (OFL, see fonts/OFL-IBM-Plex.txt) so builds work offline and pages make no
// third-party font requests. Latin subset only, matching the previous Google Fonts setup.
const ibmPlexSans = localFont({
  src: [
    { path: "./fonts/ibm-plex-sans-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-sans-latin-500-normal.woff2", weight: "500", style: "normal" },
    { path: "./fonts/ibm-plex-sans-latin-600-normal.woff2", weight: "600", style: "normal" },
    { path: "./fonts/ibm-plex-sans-latin-700-normal.woff2", weight: "700", style: "normal" },
  ],
  variable: "--font-plex-sans",
  display: "swap",
});

const ibmPlexMono = localFont({
  src: [
    { path: "./fonts/ibm-plex-mono-latin-400-normal.woff2", weight: "400", style: "normal" },
    { path: "./fonts/ibm-plex-mono-latin-500-normal.woff2", weight: "500", style: "normal" },
    { path: "./fonts/ibm-plex-mono-latin-600-normal.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Enterprise CRM — Pipeline y Operaciones B2B",
  description:
    "CRM operativo para equipos comerciales B2B: pipeline multidivisa, cuentas, contactos, seguimiento de tareas y revisión asistida de notas.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es" className={`h-full ${ibmPlexSans.variable} ${ibmPlexMono.variable}`}>
      <body className="h-full bg-background text-foreground font-sans antialiased">
        <QueryProvider>
          <AuthProvider>
            <I18nProvider>
              <AppShell>{children}</AppShell>
            </I18nProvider>
          </AuthProvider>
        </QueryProvider>
      </body>
    </html>
  );
}
