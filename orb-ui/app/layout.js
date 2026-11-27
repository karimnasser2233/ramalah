import './globals.css';

export const metadata = {
  title: 'Ramalah — رمالة | مساعدك الشخصي',
  description:
    'Ramalah — رمالة: personal AI assistant. Glowing orb, voice waveform, bilingual chat (Arabic first). Runs locally, free and open source.',
  icons: { icon: '/ramalah-logo.svg' },
};

export default function RootLayout({ children }) {
  return (
    <html lang="ar" dir="rtl">
      <body>{children}</body>
    </html>
  );
}
