import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "MediBot — AI Medical Assistant",
  description:
    "Ask questions about loaded medical documents. Answers are grounded in the documents with page-level citations.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    // suppressHydrationWarning guards against browser extensions (antivirus/security
    // tools) that inject attributes like bis_register / __processed_*__ into <html>
    // and <body> before React hydrates. It only affects these two elements' own
    // attributes; our components are not exempted from mismatch checks.
    <html lang="en" suppressHydrationWarning>
      <body
        suppressHydrationWarning
        className="bg-[#0b1220] font-sans text-slate-100 antialiased"
      >
        {children}
      </body>
    </html>
  );
}
