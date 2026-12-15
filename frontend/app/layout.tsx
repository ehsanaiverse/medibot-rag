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
    <html lang="en">
      <body className="bg-[#0b1220] font-sans text-slate-100 antialiased">
        {children}
      </body>
    </html>
  );
}
