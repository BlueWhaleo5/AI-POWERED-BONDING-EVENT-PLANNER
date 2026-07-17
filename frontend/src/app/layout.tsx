import type { Metadata } from "next";
import { Open_Sans, Montserrat } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/lib/auth-context";
import { QueryProvider } from "@/lib/query-provider";
import { Toaster } from "@/components/ui/toaster";
import AppShell from "@/components/app-shell";
import { ThemeProvider } from "@/components/theme-provider";
import { I18nProvider } from "@/lib/i18n/I18nProvider";

const openSans = Open_Sans({
  variable: "--font-sans",
  subsets: ["latin", "latin-ext", "vietnamese"],
});

const MontserratHeading = Montserrat({
  variable: "--font-heading",
  subsets: ["latin", "latin-ext", "vietnamese"],
});

export const metadata: Metadata = {
  title: "Bonding – Lên kế hoạch chuyến đi hoàn hảo",
  description: "Bonding tạo kế hoạch chuyến đi, teambuilding, hoặc du lịch gia đình",
  icons: {
    icon: "/logoBonding.png",
    apple: "/logoBonding.png",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" className={`${openSans.variable} ${MontserratHeading.variable} h-full antialiased`} suppressHydrationWarning>
      <body className="min-h-full flex flex-col bg-background text-foreground transition-colors duration-300">
        <I18nProvider>
          <QueryProvider>
            <AuthProvider>
              <ThemeProvider
                attribute="class"
                defaultTheme="light"
                enableSystem
                disableTransitionOnChange
              >
                <AppShell>{children}</AppShell>
                <Toaster />
              </ThemeProvider>
            </AuthProvider>
          </QueryProvider>
        </I18nProvider>
      </body>
    </html>
  );
}
