import type { Metadata } from 'next';
import './globals.css';

export const metadata: Metadata = {
  title: 'Orkest AI Enterprise Access Board',
  description: 'Enterprise licensing, access codes, and installation management.',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
