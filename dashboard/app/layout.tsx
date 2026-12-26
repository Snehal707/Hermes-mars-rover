import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "HERMES Mars Rover - Mission Control",
  description: "Live Mars rover simulation dashboard",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="antialiased" suppressHydrationWarning>
        {children}
      </body>
    </html>
  );
}
